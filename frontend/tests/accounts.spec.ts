import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { effectScope, nextTick, ref } from 'vue'
import { api } from '../src/api/client'
import { useAccountActivity } from '../src/composables/useAccountActivity'
import {
  accountTag,
  cashFigures,
  contributionItems,
  contributionSplit,
  groupAccounts,
  holdingsGainRatio,
  hasLivePrice,
  holdingsSummary,
  monthsCovered,
  peaCeiling,
  staleDays,
  startingBalancePrompt,
  subLineExtra,
  valueSource,
} from '../src/lib/accounts'
import { formatTime } from '../src/lib/format'
import en from '../src/locales/en'
import fr from '../src/locales/fr'
import type { Account, AccountContributions, Asset, Reconciliation } from '../src/api/types'

// Wealth › Accounts (#140): the list's groups and tags, the details' figures and summaries.

vi.mock('../src/api/client', () => ({
  api: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), put: vi.fn(), delete: vi.fn(), postForm: vi.fn() },
}))
const mockedApi = vi.mocked(api)

beforeEach(() => {
  vi.clearAllMocks()
  setActivePinia(createPinia())
})

const account = (id: number, type: Account['type'], name: string) => ({ id, type, name })

function asset(patch: Partial<Asset> = {}): Asset {
  return {
    id: 1,
    account_id: 1,
    name: 'MSCI World',
    symbol: 'CW8.PA',
    asset_class: 'etf',
    quantity: '10',
    unit_cost: '100',
    current_price: '110',
    price_updated_at: '2026-12-07T15:00:00',
    created_at: '2026-01-01T00:00:00',
    updated_at: '2026-12-07T15:00:00',
    ...patch,
  } as Asset
}

const totals = (patch: Partial<{ income: number; spending: number; kept: number; moved: number }> = {}) => ({
  income: 0,
  spending: 0,
  kept: 0,
  moved: 0,
  savingsRate: null,
  ...patch,
})

describe('the list', () => {
  it('groups accounts by kind in the artboard order, each sorted by name, empty groups left out', () => {
    const groups = groupAccounts([
      account(1, 'pea', 'PEA'),
      account(2, 'checking', 'Compte locatif'),
      account(3, 'checking', 'Compte courant'),
      account(4, 'scpi', 'SCPI'),
      account(5, 'crypto', 'Crypto'),
    ])
    expect(groups.map((g) => [g.group, g.accounts.map((a) => a.name)])).toEqual([
      ['cash', ['Compte courant', 'Compte locatif']],
      ['investments', ['Crypto', 'PEA']],
      ['property', ['SCPI']],
    ])
  })

  it('adds the emergency fund, a foreign currency or the institution to the sub-line', () => {
    const base = { is_emergency_fund: false, currency: 'EUR', institution: null } as const
    expect(subLineExtra({ ...base, is_emergency_fund: true, institution: 'BNP' }, 'EUR')).toEqual({ kind: 'emergencyFund' })
    expect(subLineExtra({ ...base, currency: 'USD', institution: 'IBKR' }, 'EUR')).toEqual({ kind: 'text', text: 'USD' })
    expect(subLineExtra({ ...base, institution: 'Boursorama' }, 'EUR')).toEqual({ kind: 'text', text: 'Boursorama' })
    expect(subLineExtra(base, 'EUR')).toBeNull()
  })

  it('tags a cash account with the ledger, amber when the bank disagrees', () => {
    const input = { isCash: true, balanceDiffers: false, convertedValue: 5, staleDays: 90, performance: 0.1 }
    expect(accountTag(input)).toEqual({ kind: 'ledger', checkBalance: false, tone: 'muted' })
    expect(accountTag({ ...input, balanceDiffers: true })).toEqual({ kind: 'ledger', checkBalance: true, tone: 'warn' })
  })

  it('then a foreign value in the reference currency, staleness, and performance', () => {
    const input = { isCash: false, balanceDiffers: false, convertedValue: null, staleDays: null, performance: null }
    expect(accountTag({ ...input, convertedValue: 1005, staleDays: 64 })).toEqual({ kind: 'converted', value: 1005, tone: 'muted' })
    expect(accountTag({ ...input, staleDays: 64, performance: 0.1 })).toEqual({ kind: 'stale', days: 64, tone: 'muted' })
    expect(accountTag({ ...input, performance: 0.121 })?.tone).toBe('up')
    expect(accountTag({ ...input, performance: -0.003 })?.tone).toBe('down')
    expect(accountTag({ ...input, performance: 0.0001 })?.tone).toBe('muted')
    expect(accountTag(input)).toBeNull()
  })

  it('measures holdings against what they cost, priced ones only', () => {
    expect(holdingsGainRatio([asset(), asset({ current_price: null, unit_cost: '999' })])).toBeCloseTo(0.1)
    expect(holdingsGainRatio([asset({ current_price: null })])).toBeNull()
  })
})

describe('where a value comes from and when it goes stale', () => {
  it('reads the ledger, the holdings or a value typed by hand', () => {
    expect(valueSource(true, [asset()])).toBe('ledger')
    expect(valueSource(false, [asset()])).toBe('holdings')
    expect(valueSource(false, [asset({ current_price: null })])).toBe('hand')
  })

  it('flags a value older than 45 days, as Pulse does', () => {
    expect(staleDays('2026-08-31', '2026-11-03')).toBe(64)
    expect(staleDays('2026-10-01', '2026-11-03')).toBeNull()
    expect(staleDays(null, '2026-11-03')).toBeNull()
  })
})

describe('a cash account', () => {
  it('shows spent, moved and the lowest balance before payday', () => {
    const figures = cashFigures({
      thisMonth: totals({ spending: 412.85, moved: 200 }),
      lastMonth: totals({ kept: -257.8 }),
      lowest: { balance: 212.4, date: '2026-11-27' },
    })
    expect(figures).toEqual([
      { key: 'spent', value: 412.85 },
      { key: 'moved', value: 200 },
      { key: 'lowest', value: 212.4, date: '2026-11-27' },
    ])
  })

  it('shows what came in when nothing was moved, and last month without a projection', () => {
    const figures = cashFigures({ thisMonth: totals({ income: 920 }), lastMonth: totals({ kept: -257.8 }), lowest: null })
    expect(figures.slice(1)).toEqual([
      { key: 'received', value: 920 },
      { key: 'kept', value: -257.8 },
    ])
  })

  it("loads the latest, this month's and last month's transactions, and the projection", async () => {
    mockedApi.get.mockImplementation(async (url: string) => {
      if (url.startsWith('/cashflow/upcoming')) return { lowest: { date: '2026-12-20', balance: '212.40' } }
      if (url.includes('limit=4')) return [{ id: 9, amount: '-6.40' }]
      return [{ amount: '-10.00' }, { amount: '25.00' }]
    })
    const scope = effectScope()
    const id = ref<number | null>(3)
    const activity = scope.run(() => useAccountActivity(id))!
    await vi.waitFor(() => expect(activity.upcoming.value).not.toBeNull())

    const urls = mockedApi.get.mock.calls.map(([url]) => url as string)
    expect(urls.every((url) => url.includes('account_id=3'))).toBe(true)
    expect(urls.filter((url) => url.includes('date_from'))).toHaveLength(2)
    expect(activity.latest.value).toHaveLength(1)
    expect(activity.thisMonth.value).toMatchObject({ income: 25, spending: 10 })

    id.value = null
    await nextTick()
    expect(activity.latest.value).toEqual([])
    scope.stop()
  })
})

describe('an investment account', () => {
  it('splits its value into what was paid in and what the market added', () => {
    const split = contributionSplit(31845, 28400)
    expect(split.marketEffect).toBe(3445)
    expect(split.ratio).toBeCloseTo(0.1213)
    expect(split.contributedShare).toBeCloseTo(0.892)
    expect(split.gainShare).toBeCloseTo(0.108)
    const loss = contributionSplit(900, 1000)
    expect([loss.contributedShare, loss.gainShare]).toEqual([0.9, 0])
  })

  it("measures a PEA's contributions against its €150,000 ceiling, with its 5-year date", () => {
    expect(peaCeiling(28400, '2022-03-12')).toEqual({ contributed: 28400, ceiling: 150000, ratio: 28400 / 150000, fiveYears: '2027-03-12' })
    expect(peaCeiling(200000, null)).toMatchObject({ ratio: 1, fiveYears: null })
  })

  it('names where the prices come from and when they were refreshed', () => {
    const summary = holdingsSummary([
      asset({ price_updated_at: '2026-12-07T14:00:00' }),
      asset({ asset_class: 'crypto', symbol: 'BTC', price_updated_at: '2026-12-07T15:00:00' }),
      asset({ symbol: null, current_price: null, price_updated_at: null }),
    ])
    expect(summary).toEqual({ count: 3, sources: ['coingecko', 'yahoo'], refreshedAt: '2026-12-07T15:00:00', filePriced: 0 })
    expect(holdingsSummary([asset({ symbol: null, current_price: null })]).sources).toEqual([])
  })

  it("tells a broker file's price from a live one", () => {
    const fromFile = asset({ price_updated_at: null })
    expect(hasLivePrice(fromFile)).toBe(false)
    expect(hasLivePrice(asset())).toBe(true)
    expect(holdingsSummary([fromFile, asset({ symbol: null, isin: 'IE00B4L5Y983', price_updated_at: null })])).toEqual({
      count: 2,
      sources: [],
      refreshedAt: null,
      filePriced: 2,
    })
    expect(holdingsSummary([fromFile, asset()])).toMatchObject({ sources: ['yahoo'], filePriced: 1 })
  })

  it('reads a naive API timestamp as UTC', () => {
    expect(formatTime('2026-12-07T15:00:00')).toBe(formatTime('2026-12-07T15:00:00Z'))
  })
})

describe('contributionItems', () => {
  const transfer = (id: number, date: string, amount: string, accountId = 7) =>
    ({ id, date, amount, account_id: accountId }) as AccountContributions['transactions'][number]
  const movement = (id: number, date: string, type: 'deposit' | 'withdrawal', amount: string) =>
    ({ id, date, type, amount }) as AccountContributions['operations'][number]
  const contributions = (patch: Partial<AccountContributions>): AccountContributions => ({
    transactions: [], total: '0', origins: {}, operations: [], ledger_start: null, deposited: '0', ...patch,
  })

  it('lists every linked transfer when the account has no broker history', () => {
    const { items, skippedTransfers } = contributionItems(contributions({ transactions: [transfer(1, '2026-02-01', '-500.00'), transfer(2, '2026-01-01', '-300.00')] }))
    expect(items.map((i) => [i.kind, i.date, i.amount, i.fromAccountId])).toEqual([
      ['transfer', '2026-02-01', 500, 7],
      ['transfer', '2026-01-01', 300, 7],
    ])
    expect(skippedTransfers).toBe(0)
  })

  it("counts the history's deposits and withdrawals instead of transfers from its start", () => {
    const { items, skippedTransfers } = contributionItems(
      contributions({
        ledger_start: '2026-01-10',
        transactions: [transfer(1, '2026-02-01', '-500.00'), transfer(2, '2025-06-01', '-1000.00')],
        operations: [movement(9, '2026-03-01', 'withdrawal', '-200.00'), movement(8, '2026-02-01', 'deposit', '500.00')],
      }),
    )
    expect(items.map((i) => [i.kind, i.date, i.amount])).toEqual([
      ['withdrawal', '2026-03-01', -200],
      ['deposit', '2026-02-01', 500],
      ['transfer', '2025-06-01', 1000],
    ])
    expect(skippedTransfers).toBe(1)
  })
})

describe('an emergency fund', () => {
  it('says how many months of the usual spending it covers', () => {
    expect(monthsCovered(8591.55, 1867.73)).toBe(4.6)
    expect(monthsCovered(8591.55, null)).toBeNull()
  })
})

describe('locales', () => {
  it('has every Accounts text in EN and FR', () => {
    expect(Object.keys(fr.accounts).sort()).toEqual(Object.keys(en.accounts).sort())
    expect(Object.keys(fr.accountDetail).sort()).toEqual(Object.keys(en.accountDetail).sort())
  })
})

describe('startingBalancePrompt', () => {
  const reconciliation = (overrides: Partial<Reconciliation>): Reconciliation => ({
    status: 'no_file_balance',
    file_balance: null,
    file_balance_date: null,
    ledger_balance: null,
    difference: null,
    import_id: null,
    has_anchor: false,
    ...overrides,
  })

  it('asks for a starting balance when transactions were imported from a file without one', () => {
    expect(startingBalancePrompt(reconciliation({}), true)).toBe('ask')
  })

  it("offers the bank file's balance when it has one", () => {
    const withBalance = reconciliation({ status: 'no_anchor', file_balance: '100.00', file_balance_date: '2026-03-05' })
    expect(startingBalancePrompt(withBalance, true)).toBe('fileBalance')
  })

  it('says nothing once the account has a starting balance', () => {
    expect(startingBalancePrompt(reconciliation({ has_anchor: true }), true)).toBeNull()
    expect(startingBalancePrompt(reconciliation({ status: 'matched', has_anchor: true }), true)).toBeNull()
  })

  it('says nothing without transactions or before the check has loaded', () => {
    expect(startingBalancePrompt(reconciliation({}), false)).toBeNull()
    expect(startingBalancePrompt(null, true)).toBeNull()
  })
})
