import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { api } from '../src/api/client'
import { useRecurringStore } from '../src/stores/recurring'
import { useBudgetStore } from '../src/stores/budget'
import { useCashflowStore } from '../src/stores/cashflow'
import { useEnvelopesStore } from '../src/stores/envelopes'
import { useValuationsStore } from '../src/stores/valuations'
import { useNetWorthStore } from '../src/stores/networth'
import {
  affordability,
  goesNegative,
  ordinalDay,
  pace,
  parseAmount,
  rhythmParams,
  scheduleParams,
  suggestionsFor,
} from '../src/lib/recurring'
import type { LeftToSpend, Recurring, Upcoming } from '../src/api/types'

vi.mock('../src/api/client', () => ({
  api: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), put: vi.fn(), delete: vi.fn(), postForm: vi.fn() },
}))

const mockedApi = vi.mocked(api)

// The backend's hand-calculated case: 395.02 left (cash is the lower side), 24 days to payday,
// 90 spent of a 700 budget four days into a 30-day month.
const LEFT: LeftToSpend = {
  today: '2026-11-04',
  currency: 'EUR',
  payday: '2026-11-28',
  payday_is_income: true,
  days_until_payday: 24,
  budget_total: '700.00',
  spent: '90.00',
  budget_left: '610.00',
  balance: '1190.01',
  bills_before_payday: '794.99',
  cash_left: '395.02',
  left: '395.02',
  limited_by: 'cash',
  per_day: '16.46',
  budget_used: '0.1286',
  month_elapsed: '0.1333',
  lines: [],
}

function recurring(id: number, status: Recurring['status'], accountId = 1): Recurring {
  return {
    id,
    account_id: accountId,
    payee_id: id,
    payee_name: `P${id}`,
    kind: 'expense',
    savings: false,
    status,
    interval: 'monthly',
    anchor_day: 5,
    anchor_month: null,
    amount: '10.00',
    monthly_amount: '10.00',
    yearly_amount: '120.00',
    next_date: '2026-11-05',
    last_paid: '2026-10-05',
    payment_dates: ['2026-08-05', '2026-09-05', '2026-10-05'],
    last_price_change: null,
  }
}

beforeEach(() => {
  vi.clearAllMocks()
  setActivePinia(createPinia())
  mockedApi.get.mockResolvedValue([])
})

describe('parseAmount', () => {
  it.each([
    ['120', 120],
    ['12,50', 12.5],
    [' 1 200.5 ', 1200.5],
    ['0', null],
    ['-5', null],
    ['12abc', null],
    ['', null],
  ])('reads %j as %j', (input, expected) => {
    expect(parseAmount(input)).toBe(expected)
  })

  it('accepts zero when asked to', () => {
    expect(parseAmount('0', true)).toBe(0)
  })
})

describe('affordability', () => {
  it('says what a purchase that fits leaves per day until payday', () => {
    const result = affordability(120, LEFT)
    expect(result.status).toBe('yes')
    if (result.status !== 'yes') return
    expect(result.remaining).toBeCloseTo(275.02)
    expect(result.perDay).toBeCloseTo(275.02 / 24)
  })

  it('says by how much a purchase is too much', () => {
    const result = affordability(400, LEFT)
    expect(result).toEqual({ status: 'no', shortBy: expect.closeTo(4.98) })
  })

  it("can't tell without a figure to compare with", () => {
    expect(affordability(10, { ...LEFT, left: null })).toEqual({ status: 'unknown' })
  })
})

describe('pace', () => {
  it('is on track when spending is behind the share of the month gone', () => {
    expect(pace(LEFT)).toEqual({ used: 0.1286, elapsed: 0.1333, ahead: false })
  })

  it('is ahead when more of the budget is spent than the month gone', () => {
    expect(pace({ ...LEFT, budget_used: '0.44', month_elapsed: '0.10' })?.ahead).toBe(true)
  })

  it('has nothing to show without a budget', () => {
    expect(pace({ ...LEFT, budget_used: null })).toBeNull()
  })
})

describe('helpers', () => {
  it('lists the suggestions of one account, or all', () => {
    const items = [recurring(1, 'suggested'), recurring(2, 'confirmed'), recurring(3, 'suggested', 2)]
    expect(suggestionsFor(items, 1).map((r) => r.id)).toEqual([1])
    expect(suggestionsFor(items).map((r) => r.id)).toEqual([1, 3])
  })

  it('flags a projection that dips below zero', () => {
    const upcoming = { lowest: { date: '2026-11-27', balance: '-12.40' } } as Upcoming
    expect(goesNegative(upcoming)).toBe(true)
    expect(goesNegative({ ...upcoming, lowest: { date: '2026-11-27', balance: '212.40' } })).toBe(false)
    expect(goesNegative({ ...upcoming, lowest: null })).toBe(false)
  })

  it('describes each kind of schedule', () => {
    const names = { weekday: (i: number) => ['Mon', 'Tue', 'Wed', 'Thu', 'Fri'][i]!, month: (i: number) => `M${i + 1}` }
    expect(scheduleParams({ interval: 'weekly', anchor_day: 4, anchor_month: null }, names)).toEqual({
      key: 'recurring.everyWeek',
      params: { weekday: 'Fri' },
    })
    expect(scheduleParams({ interval: 'monthly', anchor_day: 31, anchor_month: null }, names)).toEqual({
      key: 'recurring.everyMonth',
      params: { day: 31 },
    })
    expect(scheduleParams({ interval: 'yearly', anchor_day: 16, anchor_month: 3 }, names)).toEqual({
      key: 'recurring.everyYear',
      params: { day: 16, month: 'M3' },
    })
  })
})

describe('useRecurringStore', () => {
  it('loads the list and the subscriptions together', async () => {
    const store = useRecurringStore()
    const subscriptions = { items: [], monthly_total: '0', yearly_total: '0' }
    mockedApi.get.mockImplementation(async (path: string) =>
      path === '/cashflow/recurring/subscriptions' ? subscriptions : [recurring(1, 'suggested')],
    )

    await store.fetchAll()

    expect(store.items.map((r) => r.id)).toEqual([1])
    expect(store.subscriptions).toEqual(subscriptions)
    expect(store.loaded).toBe(true)
  })

  it('confirms, then reloads what it had loaded and left to spend', async () => {
    const store = useRecurringStore()
    const budget = useBudgetStore()
    await store.fetchAll()
    await store.fetchUpcoming(3)
    budget.leftToSpend = LEFT
    mockedApi.get.mockClear()

    await store.confirm(7)

    expect(mockedApi.post).toHaveBeenCalledWith('/cashflow/recurring/7/confirm', {})
    const reloaded = mockedApi.get.mock.calls.map(([path]) => path)
    expect(reloaded).toEqual(
      expect.arrayContaining([
        '/cashflow/recurring',
        '/cashflow/recurring/subscriptions',
        '/cashflow/upcoming?account_id=3',
        '/budget/left-to-spend',
      ]),
    )
  })

  it('dismisses, and fetches nothing that was never loaded', async () => {
    const store = useRecurringStore()

    await store.dismiss(4)

    expect(mockedApi.post).toHaveBeenCalledWith('/cashflow/recurring/4/dismiss', {})
    expect(mockedApi.get).not.toHaveBeenCalled()
  })

  it('returns the new suggestions found by detection', async () => {
    const store = useRecurringStore()
    mockedApi.post.mockResolvedValue([recurring(9, 'suggested')])

    const found = await store.detect()

    expect(mockedApi.post).toHaveBeenCalledWith('/cashflow/recurring/detect', {})
    expect(found.map((r) => r.id)).toEqual([9])
  })

  it('keeps each account’s upcoming view', async () => {
    const store = useRecurringStore()
    mockedApi.get.mockResolvedValue({ account_id: 2, payments: [] })

    await store.fetchUpcoming(2)

    expect(mockedApi.get).toHaveBeenCalledWith('/cashflow/upcoming?account_id=2')
    expect(store.upcoming[2]).toEqual({ account_id: 2, payments: [] })
  })
})

describe('useBudgetStore', () => {
  it('saves the "everything else" budget, then reloads left to spend if shown', async () => {
    const store = useBudgetStore()
    store.leftToSpend = LEFT
    mockedApi.put.mockResolvedValue({ everything_else_monthly: '400.00' })
    mockedApi.get.mockResolvedValue({ ...LEFT, left: '300.00' })

    await store.saveEverythingElse('400.00')

    expect(mockedApi.put).toHaveBeenCalledWith('/budget/settings', { everything_else_monthly: '400.00' })
    expect(store.settings).toEqual({ everything_else_monthly: '400.00' })
    expect(store.leftToSpend?.left).toBe('300.00')
  })

  it('clears it with null', async () => {
    const store = useBudgetStore()
    mockedApi.put.mockResolvedValue({ everything_else_monthly: null })

    await store.saveEverythingElse(null)

    expect(mockedApi.put).toHaveBeenCalledWith('/budget/settings', { everything_else_monthly: null })
    expect(mockedApi.get).not.toHaveBeenCalled()
  })
})

describe('ledger changes', () => {
  it('reload recurring payments and left to spend once they have been loaded', async () => {
    vi.spyOn(useEnvelopesStore(), 'fetchAll').mockResolvedValue()
    vi.spyOn(useValuationsStore(), 'fetchAll').mockResolvedValue()
    vi.spyOn(useNetWorthStore(), 'fetchAll').mockResolvedValue()
    const recurringRefresh = vi.spyOn(useRecurringStore(), 'refresh').mockResolvedValue()
    const budgetRefresh = vi.spyOn(useBudgetStore(), 'refresh').mockResolvedValue()

    await useCashflowStore().refreshAfterLedgerChange()

    expect(recurringRefresh).toHaveBeenCalled()
    expect(budgetRefresh).toHaveBeenCalled()
  })
})

describe('rhythm', () => {
  const names = {
    weekday: (index: number) => ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'][index],
    month: (index: number) => ['Jan', 'Feb', 'Mar'][index] ?? '?',
    ordinal: (day: number) => ordinalDay(day, 'en-US'),
  }

  it('words a rhythm as the Payees artboard does', () => {
    expect(rhythmParams({ interval: 'monthly', anchor_day: 12, anchor_month: null }, names)).toEqual({
      key: 'recurring.rhythm.monthly',
      params: { day: '12th' },
    })
    expect(rhythmParams({ interval: 'weekly', anchor_day: 4, anchor_month: null }, names).params).toEqual({ weekday: 'Friday' })
    expect(rhythmParams({ interval: 'yearly', anchor_day: 3, anchor_month: 3 }, names).params).toEqual({ day: 3, month: 'Mar' })
  })

  it('gives English ordinals, and plain days elsewhere', () => {
    expect([1, 2, 3, 4, 11, 12, 13, 21, 22, 23, 28].map((day) => ordinalDay(day, 'en-US'))).toEqual([
      '1st', '2nd', '3rd', '4th', '11th', '12th', '13th', '21st', '22nd', '23rd', '28th',
    ])
    expect(ordinalDay(12, 'fr-FR')).toBe('12')
  })
})
