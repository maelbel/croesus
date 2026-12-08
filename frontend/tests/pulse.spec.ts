import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { api } from '../src/api/client'
import { i18n } from '../src/i18n'
import { pulseEntries } from '../src/lib/pulse'
import {
  averageSavingsRate,
  currentAndLastMonth,
  dueWithin,
  lastCompleteMonth,
  localToday,
  monthsCovered,
} from '../src/lib/cashflowStats'
import { sourceAppId } from '../src/lib/apps'
import { checkingFirst } from '../src/lib/cashflow'
import { belowBuffer } from '../src/lib/recurring'
import { formatDesignDay, formatShortWeekday } from '../src/lib/format'
import { usePageTitleStore } from '../src/stores/pageTitle'
import { usePageActionStore } from '../src/stores/pageActions'
import { availableSources, statTileData } from '../src/lib/widgetSources'
import { usePulseStore } from '../src/stores/pulse'
import { useCashflowStatsStore } from '../src/stores/cashflowStats'
import { useRecurringStore } from '../src/stores/recurring'
import type { Account, MonthlyStats, PulseItem, Recurring, Upcoming } from '../src/api/types'

vi.mock('../src/api/client', () => ({
  api: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), put: vi.fn(), delete: vi.fn(), postForm: vi.fn() },
}))

const mockedApi = vi.mocked(api)

beforeEach(() => {
  setActivePinia(createPinia())
  i18n.global.locale.value = 'en'
  vi.clearAllMocks()
})

const item = (kind: string, params: PulseItem['params'], level: PulseItem['level'] = 'hint', app = 'cashflow'): PulseItem => ({
  id: `${kind}:1`,
  app,
  kind,
  level,
  params,
})

describe('pulseEntries', () => {
  it('words a low balance and links to the upcoming tab', () => {
    const [entry] = pulseEntries([
      item(
        'low_balance',
        { account_id: 3, account_name: 'Compte courant', currency: 'EUR', balance: '-80.00', date: '2026-11-05', buffer: '300.00' },
        'alert',
      ),
    ])
    expect(entry.level).toBe('alert')
    expect(entry.title).toContain('Compte courant is projected to go below zero')
    expect(entry.title).toContain('-€80.00')
    expect(entry.detail).toContain('€300.00')
    expect(entry.to).toEqual({ name: 'cashflow-upcoming' })
  })

  it('uses plurals for counts', () => {
    const [one, many] = pulseEntries([item('uncategorized', { count: 1 }), item('uncategorized', { count: 14 })])
    expect(one.title).toBe('1 transaction waiting for a category')
    expect(many.title).toBe('14 transactions waiting for a category')
    expect(many.to).toEqual({ name: 'cashflow-transactions', query: { filter: 'uncategorized' } })
  })

  it('links envelopes and accounts to their own page', () => {
    const [envelope, account] = pulseEntries([
      item('envelope_overspent', { envelope_id: 7, envelope_name: 'Restaurants', spent: '192.10', target: '150.00', over: '42.10', currency: 'EUR' }, 'warning', 'envelopes'),
      item('stale_valuation', { account_id: 2, account_name: 'Livret A', account_type: 'regulated_savings', last_date: '2026-09-01', days: 64 }, 'hint', 'accounts'),
    ])
    expect(envelope.title).toBe('Restaurants is €42.10 over its €150.00 budget')
    expect(envelope.to).toEqual({ name: 'envelope', params: { id: '7' } })
    expect(account.title).toBe('Livret A has had no valuation for 64 days')
    expect(account.to).toEqual({ name: 'account', params: { id: '2' } })
  })

  it('leaves out kinds this build does not know, keeping the order', () => {
    const entries = pulseEntries([
      item('recurring_suggestions', { count: 2 }),
      item('something_new', {}),
      item('unpriced_holdings', { account_id: 1, account_name: 'PEA', account_type: 'pea', count: 1 }, 'warning', 'accounts'),
    ])
    expect(entries.map((e) => e.id)).toEqual(['recurring_suggestions:1', 'unpriced_holdings:1'])
  })

  it('speaks French too', () => {
    i18n.global.locale.value = 'fr'
    const [entry] = pulseEntries([item('uncategorized', { count: 3 })])
    expect(entry.title).toBe('3 transactions à catégoriser')
  })
})

const STATS: MonthlyStats = {
  currency: 'EUR',
  months: [
    { month: '2026-09-01', income: '0.00', spending: '0.00', net: '0.00', savings_rate: null },
    { month: '2026-10-01', income: '2450.00', spending: '1880.35', net: '569.65', savings_rate: '0.2325' },
    { month: '2026-11-01', income: '0.00', spending: '40.00', net: '-40.00', savings_rate: null },
  ],
  average_income: '2450.00',
  average_spending: '1880.35',
}

const recurring = (id: number, next_date: string, extra: Partial<Recurring> = {}): Recurring =>
  ({ id, account_id: 1, payee_id: id, payee_name: `P${id}`, kind: 'expense', status: 'confirmed', interval: 'monthly', amount: '10.00', next_date, ...extra }) as Recurring

describe('cash flow figures', () => {
  it('splits the running month from the last complete one', () => {
    expect(currentAndLastMonth(STATS)).toEqual({ current: STATS.months[2], last: STATS.months[1] })
    expect(currentAndLastMonth(null)).toEqual({ current: null, last: null })
  })

  it('averages the savings rate over months with income', () => {
    expect(averageSavingsRate(STATS)).toBeCloseTo(0.2325)
    expect(averageSavingsRate({ ...STATS, months: STATS.months.slice(0, 1) })).toBeNull()
  })

  it('expresses a balance in months of usual spending', () => {
    expect(monthsCovered(8591.55, '1880.35')).toBeCloseTo(4.57, 2)
    expect(monthsCovered(1000, null)).toBeNull()
    expect(monthsCovered(1000, '0.00')).toBeNull()
  })

  it('lists confirmed payments due in the window, soonest first', () => {
    const items = [
      recurring(1, '2026-11-18'), // the last day included
      recurring(2, '2026-11-05'),
      recurring(3, '2026-11-06', { status: 'suggested' }),
      recurring(4, '2026-11-30'),
      recurring(5, '2026-11-03'),
    ]
    expect(dueWithin(items, '2026-11-04', 14).map((r) => r.id)).toEqual([2, 1])
  })

  it('finds the last complete month', () => {
    expect(lastCompleteMonth('2026-11-04')).toBe('2026-10-01')
    expect(lastCompleteMonth('2027-01-31')).toBe('2026-12-01')
    expect(localToday(new Date(2026, 0, 5, 23, 30))).toBe('2026-01-05')
  })
})

describe('cash flow widget sources', () => {
  it('belong to Cash flow, so hiding it hides them', () => {
    for (const source of ['savings_rate', 'emergency_fund_months', 'upcoming_bills', 'income_vs_spending', 'spending_by_category']) {
      expect(sourceAppId(source)).toBe('cashflow')
    }
  })

  it('are offered in the add-widget picker', () => {
    expect(availableSources('statTile').map((o) => o.value)).toEqual(expect.arrayContaining(['savings_rate', 'emergency_fund_months']))
    expect(availableSources('list').map((o) => o.value)).toContain('upcoming_bills')
    expect(availableSources('incomeVsSpending').map((o) => o.value)).toEqual(['income_vs_spending'])
    expect(availableSources('spendingByCategory').map((o) => o.value)).toEqual(['spending_by_category'])
  })

  it('shows last month’s savings rate as a share', () => {
    useCashflowStatsStore().monthly = STATS
    expect(statTileData('savings_rate')).toMatchObject({ formatted: '23%', note: 'October · 23% on average' })
  })

  it('needs spending history for the emergency fund in months', () => {
    expect(statTileData('emergency_fund_months')?.formatted).toBe('—')
  })
})

describe('stores', () => {
  it('refreshes Pulse only once it has been loaded', async () => {
    const store = usePulseStore()
    await store.refresh()
    expect(mockedApi.get).not.toHaveBeenCalled()

    mockedApi.get.mockResolvedValue({ today: '2026-11-04', items: [] })
    await store.fetch()
    await store.refresh()
    expect(mockedApi.get).toHaveBeenCalledTimes(2)
    expect(mockedApi.get).toHaveBeenCalledWith('/pulse')
  })

  it('saves the low-balance buffer, then reloads Pulse', async () => {
    const store = usePulseStore()
    mockedApi.get.mockResolvedValue({ today: '2026-11-04', items: [] })
    await store.fetch()
    mockedApi.put.mockResolvedValue({ low_balance_buffer: '200.00' })

    await store.saveLowBalanceBuffer('200.00')

    expect(mockedApi.put).toHaveBeenCalledWith('/cashflow/settings', { low_balance_buffer: '200.00' })
    expect(store.settings).toEqual({ low_balance_buffer: '200.00' })
    expect(mockedApi.get).toHaveBeenCalledTimes(2)
  })

  it('a recurring change reloads Pulse', async () => {
    const pulse = usePulseStore()
    mockedApi.get.mockResolvedValue({ today: '2026-11-04', items: [] })
    await pulse.fetch()
    mockedApi.post.mockResolvedValue({})

    await useRecurringStore().confirm(1)

    expect(mockedApi.get).toHaveBeenLastCalledWith('/pulse')
  })

  it('refreshes only the stats already loaded', async () => {
    const store = useCashflowStatsStore()
    mockedApi.get.mockResolvedValue({ currency: 'EUR', month: '2026-10-01', total: '0', categories: [] })
    await store.fetchByCategory('2026-10-01')
    await store.refresh()
    expect(mockedApi.get.mock.calls.map(([path]) => path)).toEqual([
      '/cashflow/stats/categories?month=2026-10-01',
      '/cashflow/stats/categories?month=2026-10-01',
    ])
  })
})

describe('Pulse header', () => {
  it('writes the date as the design does, day before month', () => {
    expect(formatDesignDay('2026-11-02')).toBe('Monday 2 November')
    expect(formatDesignDay('2026-11-27', { short: true })).toBe('27 Nov')
    expect(formatShortWeekday('2026-11-04')).toBe('Wed')
    i18n.global.locale.value = 'fr'
    expect(formatDesignDay('2026-11-02')).toBe('lundi 2 novembre')
  })

  it('words the summary with a full stop', () => {
    expect(i18n.global.t('pulse.summary', { count: 6 }, 6)).toBe('6 things across your apps, most urgent first.')
    expect(i18n.global.t('pulse.summary', { count: 1 }, 1)).toBe('1 thing across your apps.')
  })

  it('keeps a subtitle under the title until the next page clears it', () => {
    const store = usePageTitleStore()
    store.setTitle('Monday 3 November', 'Pulse', '6 things across your apps, most urgent first.')
    expect(store.subtitle).toBe('6 things across your apps, most urgent first.')
    store.setTitle('Assets', 'Accounts')
    expect(store.subtitle).toBeNull()
    store.setTitle('a', 'b', 'c')
    store.clearTitle()
    expect(store.subtitle).toBeNull()
  })

  it('gives the primary action an optional icon', () => {
    const store = usePageActionStore()
    store.setPrimaryAction('Import statement', () => {}, 'i-lucide-download')
    expect(store.icon).toBe('i-lucide-download')
    store.clearPrimaryAction()
    expect(store.icon).toBeNull()
    store.setPrimaryAction('Add account', () => {})
    expect(store.icon).toBeNull()
  })
})

describe('projected low', () => {
  it('projects the checking account first, as Upcoming does', () => {
    const account = (id: number, type: string) => ({ id, type }) as Account
    expect(checkingFirst([account(1, 'savings'), account(2, 'checking'), account(3, 'cash')]).map((a) => a.id)).toEqual([2, 1, 3])
    expect(checkingFirst([])).toEqual([])
  })

  it('turns red only below the low-balance buffer', () => {
    const at = (balance: string) => ({ lowest: { date: '2026-11-27', balance } }) as Upcoming
    expect(belowBuffer(at('212.40'), '300.00')).toBe(true)
    expect(belowBuffer(at('5057.71'), '300.00')).toBe(false)
    expect(belowBuffer(at('-1.00'), null)).toBe(true)
    expect(belowBuffer(at('10.00'), null)).toBe(false)
    expect(belowBuffer({ lowest: null } as Upcoming, '300.00')).toBe(false)
  })
})
