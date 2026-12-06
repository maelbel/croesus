import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { api } from '../src/api/client'
import { usePayeesStore } from '../src/stores/payees'
import { useCashflowStore } from '../src/stores/cashflow'
import { useEnvelopesStore } from '../src/stores/envelopes'
import { collapseTransfers, monthTotals, transactionQueryString } from '../src/lib/cashflow'
import type { Transaction } from '../src/api/types'

vi.mock('../src/api/client', () => ({
  api: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), put: vi.fn(), delete: vi.fn(), postForm: vi.fn() },
}))

const mockedApi = vi.mocked(api)

function tx(id: number, accountId: number, amount: string, transferWith: number | null = null, date = '2026-03-10'): Transaction {
  return {
    id,
    account_id: accountId,
    date,
    amount,
    label: `T${id}`,
    label_clean: `T${id}`,
    note: null,
    import_id: null,
    category_id: null,
    category_source: null,
    payee_id: null,
    transfer_with: transferWith,
    created_at: '',
  }
}

beforeEach(() => {
  vi.clearAllMocks()
  setActivePinia(createPinia())
  vi.spyOn(useEnvelopesStore(), 'fetchAll').mockResolvedValue()
})

describe('transfers in lists and totals', () => {
  const listed = [tx(1, 1, '-500.00', 2), tx(2, 2, '500.00', 1), tx(3, 1, '-42.00'), tx(4, 2, '100.00', 9)]

  it('shows a transfer once, on its money-out side, when both sides are listed', () => {
    expect(collapseTransfers(listed).map((t) => t.id)).toEqual([1, 3, 4])
  })

  it('leaves transfers out of money in and out, counting each once as moved', () => {
    expect(monthTotals(listed)).toEqual({ income: 0, spending: 42, kept: -42, savingsRate: null, moved: 500 })
  })

  it('filters by payee', () => {
    expect(transactionQueryString({ payee_id: 7 })).toBe('?payee_id=7')
  })
})

describe('usePayeesStore', () => {
  it('merges then reloads the list', async () => {
    const store = usePayeesStore()
    mockedApi.post.mockResolvedValue({ id: 2 })
    mockedApi.get.mockResolvedValue([{ id: 2, name: 'CARREFOUR', transaction_count: 3, total: '-60', last_date: null }])

    await store.merge(5, 2)

    expect(mockedApi.post).toHaveBeenCalledWith('/cashflow/payees/5/merge', { into_payee_id: 2 })
    expect(store.byId.get(2)?.name).toBe('CARREFOUR')
  })

  it('renames through the API', async () => {
    const store = usePayeesStore()
    mockedApi.get.mockResolvedValue([])

    await store.rename(3, 'Carrefour')

    expect(mockedApi.patch).toHaveBeenCalledWith('/cashflow/payees/3', { name: 'Carrefour' })
  })
})

describe('useCashflowStore transfers', () => {
  it('pairs and unpairs, then reloads', async () => {
    const store = useCashflowStore()
    mockedApi.get.mockResolvedValue([])

    await store.pairTransfer(tx(1, 1, '-80.00'), tx(2, 2, '80.00'))
    await store.unpairTransfer(tx(1, 1, '-80.00', 2))

    expect(mockedApi.post).toHaveBeenCalledWith('/cashflow/transactions/1/transfer', { with_transaction_id: 2 })
    expect(mockedApi.delete).toHaveBeenCalledWith('/cashflow/transactions/1/transfer')
  })

  it('offers unpaired opposite amounts on other accounts, closest date first', async () => {
    const store = useCashflowStore()
    mockedApi.get.mockResolvedValue([
      tx(10, 2, '80.00', null, '2026-03-20'),
      tx(11, 2, '80.00', null, '2026-03-11'),
      tx(12, 1, '80.00', null, '2026-03-10'), // same account
      tx(13, 3, '80.00', 99, '2026-03-10'), // already a transfer
      tx(14, 3, '-80.00', null, '2026-03-10'), // same sign
    ])

    const candidates = await store.transferCandidates(tx(1, 1, '-80.00', null, '2026-03-10'))

    expect(candidates.map((t) => t.id)).toEqual([11, 10])
  })
})
