import { beforeEach, describe, expect, it } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { i18n } from '../src/i18n'
import { pulseEntries } from '../src/lib/pulse'
import type { PulseItem } from '../src/api/types'

beforeEach(() => {
  setActivePinia(createPinia())
  i18n.global.locale.value = 'en'
})

const item = (kind: string, params: PulseItem['params'], level: PulseItem['level'] = 'hint'): PulseItem => ({
  id: `${kind}:1`,
  app: 'insights',
  kind,
  level,
  params,
})

const concentration = item(
  'holding_concentration',
  { name: 'Air Liquide', symbol: 'AI.PA', account_id: 4, value: '34000.00', total_assets: '100000.00', share: '34.00' },
  'warning',
)
const emergency = item('emergency_fund_large', { months: '13.00', balance: '13000.00', monthly_spending: '1000.00', accounts: 'Livret A' })
const behind = (params: PulseItem['params']) =>
  item('benchmark_behind', { yours: '4.10', theirs: '7.30', gap: '3.20', since: '2021-05-04', ...params })
const mortgage = item('mortgage_above_return', { liability_id: 7, liability_name: 'Prêt immo', rate: '3.15', yours: '0.90', since: '2019-03-12' })

describe('practice checks in Pulse', () => {
  it('words a holding over a third of your assets', () => {
    const [entry] = pulseEntries([concentration])
    expect(entry.title).toBe('Air Liquide is 34% of your assets')
    expect(entry.detail).toBe('€34,000.00 of €100,000.00 — one holding over a third of everything you own.')
    expect(entry.to).toEqual({ name: 'account', params: { id: '4' } })
  })

  it('words an emergency fund over 12 months of spending', () => {
    const [entry] = pulseEntries([emergency])
    expect(entry.title).toBe('Your emergency fund covers 13 months of spending')
    expect(entry.detail).toBe('€13,000.00 in Livret A, against €1,000.00 a month — the usual is 3 to 6.')
    expect(entry.to).toEqual({ name: 'insights' })
  })

  it('words a mortgage costing more than your investments returned', () => {
    const [entry] = pulseEntries([mortgage])
    expect(entry.title).toBe('Prêt immo costs 3.15% a year, more than your investments returned')
    expect(entry.detail).toBe('They returned 0.9% a year since March 2019, money-weighted.')
    expect(entry.action).toBe('Open loan')
    expect(entry.to).toEqual({ name: 'liability', params: { id: '7' } })
  })

  it('words investments behind an index', () => {
    const [entry] = pulseEntries([behind({ benchmark_kind: 'index', benchmark: 'MSCI World' })])
    expect(entry.title).toBe('Your investments return 4.1% a year, 3.2 points behind MSCI World')
    expect(entry.detail).toBe('MSCI World returned 7.3% a year on the same money, paid in on the same days since May 2021.')
    expect(entry.to).toEqual({ name: 'insights' })
  })

  it('words investments behind the return you expect', () => {
    const [entry] = pulseEntries([behind({ benchmark_kind: 'rate', benchmark: '' })])
    expect(entry.title).toBe('Your investments return 4.1% a year, 3.2 points behind the return you expect')
    expect(entry.detail).toBe('You expect 7.3% a year; yours is money-weighted, since May 2021.')
  })

  it('speaks French too', () => {
    i18n.global.locale.value = 'fr'
    const [entry, fund] = pulseEntries([concentration, emergency])
    // Intl puts a narrow no-break space before "%" in French.
    expect(entry.title).toMatch(/^Air Liquide représente 34\s% de vos actifs$/u)
    expect(fund.title).toBe('Votre épargne de précaution couvre 13 mois de dépenses')
    const [late] = pulseEntries([behind({ benchmark_kind: 'index', benchmark: 'CAC 40' })])
    expect(late.title).toMatch(/^Vos placements rapportent 4,1\s% par an, 3,2 points de moins que CAC 40$/u)
  })
})
