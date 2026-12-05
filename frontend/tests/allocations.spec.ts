import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { api } from '../src/api/client'
import { useCashflowStore } from '../src/stores/cashflow'
import { useLiabilitiesStore } from '../src/stores/liabilities'
import { useEnvelopesStore } from '../src/stores/envelopes'
import { useNetWorthStore } from '../src/stores/networth'
import { totals } from '../src/lib/cashflow'
import type { Transaction } from '../src/api/types'

vi.mock('../src/api/client', () => ({
  api: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), put: vi.fn(), delete: vi.fn(), postForm: vi.fn() },
}))

const mockedApi = vi.mocked(api)
const debit = { id: 7, account_id: 1, amount: '-300.00' } as Transaction

beforeEach(() => {
  vi.clearAllMocks()
  setActivePinia(createPinia())
  mockedApi.get.mockResolvedValue([])
  vi.spyOn(useEnvelopesStore(), 'fetchAll').mockResolvedValue()
})

describe('totals', () => {
  it('leaves contributions out of money in and out, but counts repayments', () => {
    expect(
      totals([
        { amount: '-300.00', contribution_to: 4 },
        { amount: '-500.00', repayment_of: 2 } as never,
        { amount: '1000.00' },
      ]),
    ).toEqual({ inflow: 1000, outflow: -500, net: 500 })
  })
})

describe('useCashflowStore allocations', () => {
  it('marks and unmarks a contribution', async () => {
    const store = useCashflowStore()

    await store.setContribution(debit, 4)
    await store.setContribution(debit, null)

    expect(mockedApi.post).toHaveBeenCalledWith('/cashflow/transactions/7/contribution', { account_id: 4 })
    expect(mockedApi.delete).toHaveBeenCalledWith('/cashflow/transactions/7/contribution')
  })

  it('a repayment also reloads liabilities and net worth (the balance changed)', async () => {
    const store = useCashflowStore()
    const fetchLiabilities = vi.spyOn(useLiabilitiesStore(), 'fetchAll').mockResolvedValue()
    const fetchNetWorth = vi.spyOn(useNetWorthStore(), 'fetchAll').mockResolvedValue()

    await store.setRepayment(debit, 2)

    expect(mockedApi.post).toHaveBeenCalledWith('/cashflow/transactions/7/repayment', { liability_id: 2 })
    expect(fetchLiabilities).toHaveBeenCalled()
    expect(fetchNetWorth).toHaveBeenCalled()
  })
})

describe('useLiabilitiesStore balances', () => {
  it('records and deletes manual balances, then reloads (net worth reloads itself)', async () => {
    useNetWorthStore() // subscribes to the liabilities store's actions
    const store = useLiabilitiesStore()

    await store.addBalance(2, '2026-03-01', '9500')
    await store.deleteBalance(2, 11)

    expect(mockedApi.post).toHaveBeenCalledWith('/liabilities/2/balances', { date: '2026-03-01', amount: '9500' })
    expect(mockedApi.delete).toHaveBeenCalledWith('/liabilities/2/balances/11')
    expect(mockedApi.get).toHaveBeenCalledWith('/liabilities')
    const netWorthRequests = mockedApi.get.mock.calls.filter(([path]) => String(path).startsWith('/dashboard/net-worth?'))
    expect(netWorthRequests).toHaveLength(2)
  })
})
