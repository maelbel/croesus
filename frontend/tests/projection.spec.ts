import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { api } from '../src/api/client'
import { averageSaving, monthsToReach, project, projectionRows } from '../src/lib/projection'
import { useInsightsStore } from '../src/stores/insights'
import type { Insights, MonthlyStats } from '../src/api/types'

vi.mock('../src/api/client', () => ({
  api: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), put: vi.fn(), delete: vi.fn(), postForm: vi.fn() },
}))

beforeEach(() => {
  setActivePinia(createPinia())
  vi.clearAllMocks()
})

const month = (m: string, income: string, spending: string) => ({
  month: m,
  income,
  spending,
  net: String(Number(income) - Number(spending)),
  savings_rate: null,
})

describe('where net worth is heading', () => {
  it('adds the saving each month, in a straight line at 0%', () => {
    expect(project(1000, 100, 0, 3)).toEqual([1000, 1100, 1200, 1300])
  })

  it('compounds the return monthly', () => {
    // 12% a year is 1% a month: 1000 → 1010 + 100 = 1110 → 1121.10 + 100 = 1221.10.
    const values = project(1000, 100, 0.12, 2)
    expect(values[1]).toBeCloseTo(1110, 10)
    expect(values[2]).toBeCloseTo(1221.1, 10)
  })

  it('finds the month a target is reached, or none within 50 years', () => {
    expect(monthsToReach(1000, 100, 0, 1300)).toBe(3)
    expect(monthsToReach(1000, 100, 0, 1250)).toBe(3)
    expect(monthsToReach(5000, 100, 0, 1000)).toBe(0)
    expect(monthsToReach(1000, 10, 0, 1_000_000)).toBeNull()
  })

  it('averages the saving over the last 6 complete months with money in or out', () => {
    const stats: MonthlyStats = {
      currency: 'EUR',
      average_income: null,
      average_spending: null,
      months: [
        month('2026-04-01', '0', '0'), // before the ledger: left out
        month('2026-05-01', '3000', '2500'),
        month('2026-06-01', '3000', '2000'),
        month('2026-07-01', '3000', '3200'),
        month('2026-08-01', '0', '0'),
        month('2026-12-01', '500', '100'), // the running month: left out
      ],
    }
    expect(averageSaving(stats)).toBeCloseTo((500 + 1000 - 200) / 3, 10)
    expect(averageSaving(null)).toBeNull()
  })

  it('draws the history up to today, then the projection', () => {
    const history = [
      { date: '2026-10-10', total_assets: 0, total_liabilities: 0, net_worth: 900 },
      { date: '2026-10-31', total_assets: 0, total_liabilities: 0, net_worth: 950 },
      { date: '2026-11-30', total_assets: 0, total_liabilities: 0, net_worth: 980 },
      { date: '2026-12-05', total_assets: 0, total_liabilities: 0, net_worth: 990 },
    ]
    const rows = projectionRows(history, 1000, '2026-12-01', [1000, 1100, 1200])
    expect(rows).toEqual([
      { date: '2026-10-01', actual: 950, projected: null }, // the month's last value
      { date: '2026-11-01', actual: 980, projected: null },
      { date: '2026-12-01', actual: 1000, projected: 1000 }, // today, in both
      { date: '2027-01-01', actual: null, projected: 1100 },
      { date: '2027-02-01', actual: null, projected: 1200 },
    ])
  })

  it('saves the choices and keeps the rest of Insights', async () => {
    const store = useInsightsStore()
    store.insights = { investments: {}, ceilings: [], wrappers: {}, projection: {} } as unknown as Insights
    const saved = { target: '250000.00', saving: null, rate: null, default_rate: '0.03' }
    vi.mocked(api.put).mockResolvedValueOnce(saved)
    await store.saveProjection({ target: '250000.00' })
    expect(api.put).toHaveBeenCalledWith('/insights/projection', { target: '250000.00' })
    expect(store.insights?.projection).toEqual(saved)
    expect(store.insights?.ceilings).toEqual([])
  })
})
