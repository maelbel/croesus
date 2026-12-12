import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { api } from '../src/api/client'
import { i18n } from '../src/i18n'
import { benchmarkRows, benchmarkTicks, formatReturn, gapPoints } from '../src/lib/benchmark'
import { useInsightsStore } from '../src/stores/insights'
import type { BenchmarkComparison } from '../src/api/types'

vi.mock('../src/api/client', () => ({
  api: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), put: vi.fn(), delete: vi.fn(), postForm: vi.fn() },
}))

const mockedApi = vi.mocked(api)

beforeEach(() => {
  setActivePinia(createPinia())
  i18n.global.locale.value = 'en'
  vi.clearAllMocks()
})

const comparison = (extra: Partial<BenchmarkComparison> = {}): BenchmarkComparison => ({
  choice: { kind: 'index', index: 'msci_world', symbol: null, rate: null },
  label: 'MSCI World',
  symbol: 'IWDA.AS',
  currency: 'EUR',
  account_id: null,
  accounts: [],
  since: '2024-03-12',
  yearly: true,
  yours: '0.056',
  benchmark_return: '0.063',
  gap: '-0.007',
  value: '61240.18',
  paid_in: '52500.00',
  opening: '0.00',
  benchmark_value: '62410.55',
  available: true,
  points: [
    { date: '2024-03-31', value: '1000.00', paid_in: '1000.00', benchmark: '1010.00' },
    { date: '2024-04-30', value: '1050.00', paid_in: '1000.00', benchmark: null },
  ],
  ...extra,
})

describe('performance vs index', () => {
  it('formats returns with one decimal, signed for a total return', () => {
    expect(formatReturn(0.056)).toBe('5.6%')
    expect(formatReturn(0.032, true)).toBe('+3.2%')
    expect(formatReturn(-0.031, true)).toBe('-3.1%')
  })

  it('reads the gap in points, ahead or behind', () => {
    expect(gapPoints(-0.007)).toEqual({ points: '0.7', ahead: false })
    expect(gapPoints(0.006)).toEqual({ points: '0.6', ahead: true })
  })

  it('turns the points into chart rows, keeping a missing benchmark missing', () => {
    expect(benchmarkRows(comparison())).toEqual([
      { date: '2024-03-31', value: 1000, paidIn: 1000, benchmark: 1010 },
      { date: '2024-04-30', value: 1050, paidIn: 1000, benchmark: null },
    ])
    expect(benchmarkRows(null)).toEqual([])
  })

  it('labels years over long spans, months over short ones', () => {
    const monthly = Array.from({ length: 40 }, (_, i) => {
      const day = new Date(2023, i, 28)
      return `${day.getFullYear()}-${String(day.getMonth() + 1).padStart(2, '0')}-28`
    })
    expect(benchmarkTicks(monthly)).toEqual(['2023', '2024', '2025', '2026'])
    expect(benchmarkTicks(['2026-01-31', '2026-02-28', '2026-03-31'])).toEqual(['Jan', 'Feb', 'Mar'])
    expect(benchmarkTicks(['2026-01-31'])).toEqual([])
  })

  it('loads the comparison, for all accounts or one', async () => {
    const store = useInsightsStore()
    mockedApi.get.mockResolvedValueOnce(comparison())
    await store.fetchBenchmark()
    expect(mockedApi.get).toHaveBeenLastCalledWith('/insights/benchmark?scope=mine')
    mockedApi.get.mockResolvedValueOnce(comparison({ account_id: 7 }))
    await store.fetchBenchmark(7)
    expect(mockedApi.get).toHaveBeenLastCalledWith('/insights/benchmark?scope=mine&account_id=7')
    expect(store.benchmark?.account_id).toBe(7)
  })

  it('saves a new choice and reloads for the same account', async () => {
    const store = useInsightsStore()
    store.benchmark = comparison({ account_id: 7 })
    mockedApi.put.mockResolvedValueOnce({})
    mockedApi.get.mockResolvedValueOnce(comparison({ account_id: 7, label: 'CAC 40' }))
    await store.chooseBenchmark({ kind: 'index', index: 'cac40' })
    expect(mockedApi.put).toHaveBeenCalledWith('/insights/benchmark', { kind: 'index', index: 'cac40' })
    expect(mockedApi.get).toHaveBeenLastCalledWith('/insights/benchmark?scope=mine&account_id=7')
    expect(store.benchmark?.label).toBe('CAC 40')
  })
})
