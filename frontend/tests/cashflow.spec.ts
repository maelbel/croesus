import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { api } from '../src/api/client'
import { useCashflowStore } from '../src/stores/cashflow'
import { useValuationsStore } from '../src/stores/valuations'
import { useNetWorthStore } from '../src/stores/networth'
import { cashAccounts, isCashAccount, monthTotals, transactionQueryString } from '../src/lib/cashflow'
import type { Account, BankImport, Transaction } from '../src/api/types'

vi.mock('../src/api/client', () => ({
  api: {
    get: vi.fn(),
    post: vi.fn(),
    patch: vi.fn(),
    delete: vi.fn(),
    postForm: vi.fn(),
  },
}))

const mockedApi = vi.mocked(api)

function account(id: number, name: string, type: Account['type']): Account {
  return {
    id,
    name,
    type,
    currency: 'EUR',
    institution: null,
    opened_at: null,
    is_emergency_fund: false,
    emergency_fund_target: null,
    notes: null,
  } as Account
}

const transaction: Transaction = {
  id: 7,
  account_id: 1,
  date: '2026-03-01',
  amount: '-42.50',
  label: 'CB CAFÉ',
  label_clean: 'CB CAFÉ',
  note: null,
  import_id: null,
  created_at: '2026-03-01T00:00:00',
}

beforeEach(() => {
  vi.clearAllMocks()
  setActivePinia(createPinia())
  mockedApi.get.mockResolvedValue([])
})

describe('cash flow helpers', () => {
  it('only checking and regulated savings accounts have a ledger', () => {
    expect(isCashAccount('checking')).toBe(true)
    expect(isCashAccount('regulated_savings')).toBe(true)
    expect(isCashAccount('pea')).toBe(false)
    expect(isCashAccount('brokerage')).toBe(false)
  })

  it('lists cash accounts by name', () => {
    const accounts = [account(1, 'Livret A', 'regulated_savings'), account(2, 'PEA', 'pea'), account(3, 'Compte joint', 'checking')]
    expect(cashAccounts(accounts).map((a) => a.name)).toEqual(['Compte joint', 'Livret A'])
  })

  it('builds the query string without empty filters', () => {
    expect(transactionQueryString({})).toBe('')
    expect(transactionQueryString({ account_id: 3, date_from: '2026-01-01', date_to: '', search: '  café ' })).toBe(
      '?account_id=3&date_from=2026-01-01&search=caf%C3%A9',
    )
  })

  it('sums money in and out', () => {
    expect(monthTotals([{ amount: '-42.50' }, { amount: '2150.00' }, { amount: '-7.50' }])).toEqual({
      income: 2150,
      spending: 50,
      kept: 2100,
      savingsRate: 2100 / 2150,
      moved: 0,
    })
  })
})

describe('useCashflowStore', () => {
  it('fetches transactions with the current filters', async () => {
    mockedApi.get.mockResolvedValueOnce([transaction])
    const store = useCashflowStore()

    await store.fetchTransactions({ account_id: 1, search: 'café' })

    expect(mockedApi.get).toHaveBeenCalledWith('/cashflow/transactions?account_id=1&search=caf%C3%A9')
    expect(store.transactions).toEqual([transaction])
    expect(store.query).toEqual({ account_id: 1, search: 'café' })
  })

  it('keeps only the response to the latest fetch', async () => {
    let resolveFirst: (value: Transaction[]) => void = () => {}
    mockedApi.get
      .mockImplementationOnce(() => new Promise((resolve) => (resolveFirst = resolve)))
      .mockResolvedValueOnce([])
    const store = useCashflowStore()

    const first = store.fetchTransactions({ search: 'a' })
    await store.fetchTransactions({ search: 'ab' })
    resolveFirst([transaction])
    await first

    expect(store.transactions).toEqual([])
  })

  it('previews and imports a file as multipart form data', async () => {
    const store = useCashflowStore()
    const file = new File(['OFXHEADER:100'], 'statement.ofx')
    mockedApi.postForm.mockResolvedValueOnce({ new_count: 2 })

    await store.previewImport(5, file)

    const [path, form] = mockedApi.postForm.mock.calls[0]
    expect(path).toBe('/cashflow/imports/preview')
    expect((form as FormData).get('account_id')).toBe('5')
    expect((form as FormData).get('file')).toBeInstanceOf(File)
  })

  it('reloads valuations, net worth and the reconciliation after any ledger change', async () => {
    const store = useCashflowStore()
    const valuations = useValuationsStore()
    const netWorth = useNetWorthStore()
    const fetchValuations = vi.spyOn(valuations, 'fetchAll').mockResolvedValue()
    const fetchNetWorth = vi.spyOn(netWorth, 'fetchAll').mockResolvedValue()
    mockedApi.postForm.mockResolvedValueOnce({ id: 1, account_id: 5, new_count: 2 })

    await store.commitImport(5, new File(['x'], 'a.ofx'))

    expect(fetchValuations).toHaveBeenCalled()
    expect(fetchNetWorth).toHaveBeenCalled()
    expect(mockedApi.get).toHaveBeenCalledWith('/cashflow/accounts/5/reconciliation')
    expect(mockedApi.get).toHaveBeenCalledWith('/cashflow/imports')
  })

  it('undoing an import deletes it and reloads', async () => {
    const store = useCashflowStore()
    vi.spyOn(useValuationsStore(), 'fetchAll').mockResolvedValue()
    vi.spyOn(useNetWorthStore(), 'fetchAll').mockResolvedValue()
    const bankImport = { id: 9, account_id: 5 } as BankImport

    await store.undoImport(bankImport)

    expect(mockedApi.delete).toHaveBeenCalledWith('/cashflow/imports/9')
    expect(mockedApi.get).toHaveBeenCalledWith('/cashflow/accounts/5/reconciliation')
  })
})
