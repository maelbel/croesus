import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { api } from '../src/api/client'
import { i18n } from '../src/i18n'
import { ceilingTone, investmentBars, savingsRateBars } from '../src/lib/insights'
import { pulseEntries } from '../src/lib/pulse'
import { useInsightsStore } from '../src/stores/insights'
import type { InvestmentInsight, MonthlyStats, PulseItem } from '../src/api/types'

vi.mock('../src/api/client', () => ({
  api: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), put: vi.fn(), delete: vi.fn(), postForm: vi.fn() },
}))

beforeEach(() => {
  setActivePinia(createPinia())
  i18n.global.locale.value = 'en'
  vi.clearAllMocks()
})

const investment = (name: string, value: string | null, paid_in: string | null): InvestmentInsight => ({
  account_id: name.length,
  account_name: name,
  account_type: 'pea',
  currency: 'EUR',
  value,
  paid_in,
  market: value !== null && paid_in !== null ? String(Number(value) - Number(paid_in)) : null,
})

describe('contributions vs performance bars', () => {
  it('splits each bar into paid in and market, against the biggest account', () => {
    const [pea, brokerage] = investmentBars([investment('PEA', '28540.20', '21500'), investment('CTO', '8389.23', '9000')])
    expect(pea.max).toBe(28540.2)
    expect(pea.segments[0]!.value).toBe(21500)
    expect(pea.segments[1]!.value).toBeCloseTo(7040.2, 6)
    expect(pea.segments[1]!.color).toBe('primary')
    expect(pea.down).toBe(false)
    // Down: the grey part stops at the value, the red part is the loss.
    expect(brokerage.segments[0]!.value).toBe(8389.23)
    expect(brokerage.segments[1]!.color).toBe('rust')
    expect(brokerage.down).toBe(true)
    expect(brokerage.market).toBeCloseTo(-610.77)
  })

  it('shows an account without contributions as its value alone', () => {
    const [bar] = investmentBars([investment('Crypto', '5000', null)])
    expect(bar.market).toBeNull()
    expect(bar.segments[0]!.value).toBe(5000)
    expect(bar.max).toBe(5000)
    expect(bar.segments[1]!.value).toBe(0)
  })
})

describe('savings rate bars', () => {
  const month = (m: string, rate: string | null) => ({ month: m, income: '0', spending: '0', net: '0', savings_rate: rate })
  const stats = {
    currency: 'EUR',
    months: [
      month('2026-04-01', '0.10'),
      month('2026-05-01', '0.289'),
      month('2026-06-01', '0.141'),
      month('2026-07-01', null),
      month('2026-08-01', '0.20'),
      month('2026-09-01', '0.259'),
      month('2026-10-01', '0.233'),
      month('2026-11-01', '0.01'), // the running month: left out
    ],
    average_income: null,
    average_spending: null,
  } as MonthlyStats

  it('keeps the last six complete months, the latest highlighted', () => {
    const bars = savingsRateBars(stats)
    expect(bars.map((b) => b.month)).toEqual(['2026-05-01', '2026-06-01', '2026-07-01', '2026-08-01', '2026-09-01', '2026-10-01'])
    expect(bars.map((b) => b.latest)).toEqual([false, false, false, false, false, true])
    expect(bars[0].height).toBe('90px')
    expect(bars[2]).toMatchObject({ rate: null, height: '4px' })
  })

  it('is empty without stats', () => {
    expect(savingsRateBars(null)).toEqual([])
  })
})

describe('ceilings', () => {
  it('flags a wrapper from 95% of its ceiling', () => {
    expect(ceilingTone({ ratio: '0.97' })).toBe('near')
    expect(ceilingTone({ ratio: '0.95' })).toBe('near')
    expect(ceilingTone({ ratio: '0.36' })).toBe('ok')
  })

  it('words the Pulse items and links them to Insights', () => {
    const item = (kind: string, params: PulseItem['params']): PulseItem => ({ id: `${kind}:1`, app: 'insights', kind, level: 'warning', params })
    const params = { account_id: 4, account_name: 'LDDS', account_type: 'regulated_savings', used: '11640.00', ceiling: '12000', left: '360.00', currency: 'EUR' }
    const [near, reached] = pulseEntries([item('ceiling_near', params), item('ceiling_reached', { ...params, used: '12000', left: '0' })])
    expect(near.title).toBe('LDDS is €360.00 from its ceiling')
    expect(near.detail).toBe('€11,640.00 deposited of €12,000.00. Interest can still be credited past it.')
    expect(near.to).toEqual({ name: 'insights' })
    expect(reached.title).toBe('LDDS has reached its €12,000.00 ceiling')
  })
})

describe('insights store', () => {
  it('loads GET /insights', async () => {
    vi.mocked(api.get).mockResolvedValue({ investments: { accounts: [] }, ceilings: [] })
    const store = useInsightsStore()
    await store.fetch()
    expect(api.get).toHaveBeenCalledWith('/insights?scope=mine')
    expect(store.insights?.ceilings).toEqual([])
  })
})
