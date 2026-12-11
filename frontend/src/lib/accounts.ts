import type { Account, AccountContributions, AccountType, Asset, LiabilityType, Reconciliation } from '../api/types'
import type { MonthTotals } from './cashflow'

// The Accounts page, as the Wealth › Accounts artboard draws it: the accounts grouped by kind, each
// with a tag, and the selected one's details beside them. Pure helpers, so the rules are testable.

export const ACCOUNT_GROUPS = ['cash', 'savings', 'investments', 'property', 'other'] as const
export type AccountGroup = (typeof ACCOUNT_GROUPS)[number]

const TYPE_GROUP: Record<AccountType, AccountGroup> = {
  checking: 'cash',
  regulated_savings: 'savings',
  pea: 'investments',
  life_insurance: 'investments',
  per: 'investments',
  brokerage: 'investments',
  crypto: 'investments',
  real_estate: 'property',
  scpi: 'property',
  other: 'other',
}

export function accountGroup(type: AccountType): AccountGroup {
  return TYPE_GROUP[type]
}

/** The accounts by group, in the artboard's order, each group sorted by name; empty groups left out. */
export function groupAccounts<A extends Pick<Account, 'type' | 'name'>>(accounts: A[]): { group: AccountGroup; accounts: A[] }[] {
  return ACCOUNT_GROUPS.map((group) => ({
    group,
    accounts: accounts.filter((a) => accountGroup(a.type) === group).sort((a, b) => a.name.localeCompare(b.name)),
  })).filter(({ accounts: list }) => list.length > 0)
}

/** What follows the kind on an account's sub-line: "emergency fund", its currency when it isn't the
 * reference one, else its institution. */
export function subLineExtra(
  account: Pick<Account, 'is_emergency_fund' | 'currency' | 'institution'>,
  referenceCurrency: string,
): { kind: 'emergencyFund' } | { kind: 'text'; text: string } | null {
  if (account.is_emergency_fund) return { kind: 'emergencyFund' }
  if (account.currency !== referenceCurrency) return { kind: 'text', text: account.currency }
  if (account.institution) return { kind: 'text', text: account.institution }
  return null
}

/** Where the value comes from, as the details' chip says it. */
export type ValueSource = 'ledger' | 'holdings' | 'hand'

export function valueSource(isCash: boolean, assets: Pick<Asset, 'current_price'>[]): ValueSource {
  if (isCash) return 'ledger'
  return assets.some((asset) => asset.current_price !== null) ? 'holdings' : 'hand'
}

/** Pulse's threshold (backend app/modules/wealth/pulse.py STALE_AFTER): an account valued by hand
 * whose latest value is older than this is flagged. */
export const STALE_AFTER_DAYS = 45

/** Whole days since the latest value, when it's older than STALE_AFTER_DAYS; null otherwise. */
export function staleDays(lastValuationDate: string | null, today: string): number | null {
  if (!lastValuationDate) return null
  const days = Math.round((Date.parse(`${today}T00:00:00Z`) - Date.parse(`${lastValuationDate}T00:00:00Z`)) / 86_400_000)
  return days > STALE_AFTER_DAYS ? days : null
}

/** The holdings' gain against what they cost, for those with a live price; null without any. */
export function holdingsGainRatio(assets: Pick<Asset, 'quantity' | 'unit_cost' | 'current_price'>[]): number | null {
  const priced = assets.filter((asset) => asset.current_price !== null)
  const cost = priced.reduce((sum, asset) => sum + Number(asset.quantity) * Number(asset.unit_cost), 0)
  if (!priced.length || cost <= 0) return null
  const value = priced.reduce((sum, asset) => sum + Number(asset.quantity) * Number(asset.current_price), 0)
  return value / cost - 1
}

export type TagTone = 'muted' | 'warn' | 'up' | 'down'

export type AccountTag =
  | { kind: 'ledger'; checkBalance: boolean; tone: TagTone }
  | { kind: 'converted'; value: number; tone: TagTone }
  | { kind: 'linkedLoan'; loanType: LiabilityType; tone: TagTone }
  | { kind: 'stale'; days: number; tone: TagTone }
  | { kind: 'performance'; ratio: number; tone: TagTone }

/** The tag under a row's value. A cash account says it's from the ledger (amber when the bank's
 * balance differs); an account in another currency gives its value in the reference one; one a
 * loan paid for says so ("Mortgage linked"); one valued by hand that's gone stale says for how
 * long; otherwise how it's performing (its holdings against their cost, else its value over 30
 * days). */
export function accountTag(input: {
  isCash: boolean
  balanceDiffers: boolean
  convertedValue: number | null
  linkedLoanType?: LiabilityType | null
  staleDays: number | null
  performance: number | null
}): AccountTag | null {
  if (input.isCash) return { kind: 'ledger', checkBalance: input.balanceDiffers, tone: input.balanceDiffers ? 'warn' : 'muted' }
  if (input.convertedValue !== null) return { kind: 'converted', value: input.convertedValue, tone: 'muted' }
  if (input.linkedLoanType) return { kind: 'linkedLoan', loanType: input.linkedLoanType, tone: 'muted' }
  if (input.staleDays !== null) return { kind: 'stale', days: input.staleDays, tone: 'muted' }
  if (input.performance !== null) {
    const rounded = Math.round(input.performance * 1000) / 1000
    return { kind: 'performance', ratio: input.performance, tone: rounded > 0 ? 'up' : rounded < 0 ? 'down' : 'muted' }
  }
  return null
}

export type CashFigure =
  | { key: 'spent'; value: number }
  | { key: 'moved'; value: number }
  | { key: 'received'; value: number }
  | { key: 'lowest'; value: number; date: string }
  | { key: 'kept'; value: number }

/** A cash account's three figures: spent this month; moved to your own accounts (or, when nothing
 * was, received); and the lowest balance before payday when Upcoming projects one, else what was
 * kept last month. */
export function cashFigures(input: {
  thisMonth: MonthTotals
  lastMonth: MonthTotals | null
  lowest: { balance: number; date: string } | null
}): CashFigure[] {
  const { thisMonth, lastMonth, lowest } = input
  const second: CashFigure = thisMonth.moved > 0 ? { key: 'moved', value: thisMonth.moved } : { key: 'received', value: thisMonth.income }
  const third: CashFigure = lowest ? { key: 'lowest', value: lowest.balance, date: lowest.date } : { key: 'kept', value: lastMonth?.kept ?? 0 }
  return [{ key: 'spent', value: thisMonth.spending }, second, third]
}

/** Contributions against performance: what was paid in, and what the market added on top. */
export function contributionSplit(value: number, contributed: number) {
  const marketEffect = value - contributed
  const total = Math.max(value, contributed, 0)
  return {
    contributed,
    marketEffect,
    ratio: contributed > 0 ? marketEffect / contributed : null,
    /** Bar widths, 0-1: the contributed part and the gain on top of it (a loss shows no gain). */
    contributedShare: total > 0 ? Math.min(contributed, value > 0 ? value : contributed) / total : 0,
    gainShare: total > 0 ? Math.max(marketEffect, 0) / total : 0,
  }
}

/** One contribution, as the account's details list it: a transfer from one of your accounts, or a
 * deposit or withdrawal from the broker's history. `amount` is paid in (+) or taken out (−). */
export interface ContributionItem {
  key: string
  date: string
  kind: 'transfer' | 'deposit' | 'withdrawal'
  /** The account a transfer came from. */
  fromAccountId: number | null
  amount: number
}

/** The contributions that count, newest first (see backend services/contributions.py): linked
 * transfers until the broker history starts, then its deposits and withdrawals. Also how many
 * transfers aren't counted, being the same money as the history's deposits. */
export function contributionItems(contributions: AccountContributions): { items: ContributionItem[]; skippedTransfers: number } {
  const start = contributions.ledger_start
  const counted = contributions.transactions.filter((t) => start === null || t.date < start)
  const items: ContributionItem[] = [
    ...counted.map((t) => ({ key: `t${t.id}`, date: t.date, kind: 'transfer' as const, fromAccountId: t.account_id, amount: -Number(t.amount) })),
    ...contributions.operations.map((o) => ({
      key: `o${o.id}`,
      date: o.date,
      kind: o.type === 'withdrawal' ? ('withdrawal' as const) : ('deposit' as const),
      fromAccountId: null,
      amount: Number(o.amount),
    })),
  ]
  items.sort((a, b) => (a.date < b.date ? 1 : a.date > b.date ? -1 : a.key.localeCompare(b.key)))
  return { items, skippedTransfers: contributions.transactions.length - counted.length }
}

/** A PEA's legal contribution ceiling (euros paid in, not its value). */
export const PEA_CEILING = 150_000

export function peaCeiling(contributed: number, openedAt: string | null) {
  const fiveYears = openedAt ? `${Number(openedAt.slice(0, 4)) + 5}${openedAt.slice(4, 10)}` : null
  return { contributed, ceiling: PEA_CEILING, ratio: Math.min(1, contributed / PEA_CEILING), fiveYears }
}

/** How many months of the usual spending a balance covers (one decimal); null without a usual spending. */
export function monthsCovered(balance: number, averageSpending: number | null): number | null {
  if (!averageSpending || averageSpending <= 0) return null
  return Math.round((balance / averageSpending) * 10) / 10
}

export type PriceSource = 'yahoo' | 'coingecko'

/** Whether the holding's price was fetched from the market. Only the price job sets
 * `price_updated_at`: a price without it came from a broker's positions file. */
export function hasLivePrice(asset: Pick<Asset, 'current_price' | 'price_updated_at'>): boolean {
  return asset.current_price !== null && asset.price_updated_at !== null
}

/** The holdings' line: how many, where their live prices come from (crypto from CoinGecko, the rest
 * from Yahoo Finance; see backend services/pricing.py), when they were last refreshed, and how many
 * are valued at the price their broker file gave until a live one is found. */
export function holdingsSummary(assets: Pick<Asset, 'asset_class' | 'symbol' | 'current_price' | 'price_updated_at'>[]) {
  const live = assets.filter(hasLivePrice)
  const sources = [...new Set(live.map((asset): PriceSource => (asset.asset_class === 'crypto' ? 'coingecko' : 'yahoo')))].sort()
  const refreshedAt = live.map((asset) => asset.price_updated_at).filter((at): at is string => at !== null).sort().at(-1) ?? null
  const filePriced = assets.filter((asset) => asset.current_price !== null && asset.price_updated_at === null).length
  return { count: assets.length, sources, refreshedAt, filePriced }
}

/** What a cash account's details say about its starting balance. Without a manual valuation no
 * balance is derived from the ledger, so the account would show 0 next to its transactions:
 * - `fileBalance`: the latest bank file has a balance, offered as the starting one;
 * - `ask`: there's none to offer, so the user is asked to enter one;
 * - `null`: nothing to say (a starting balance exists, no transactions yet, or not loaded). */
export type StartingBalancePrompt = 'fileBalance' | 'ask' | null

export function startingBalancePrompt(reconciliation: Reconciliation | null, hasTransactions: boolean): StartingBalancePrompt {
  if (!reconciliation) return null
  if (reconciliation.status === 'no_anchor' && reconciliation.file_balance !== null && reconciliation.file_balance_date !== null) {
    return 'fileBalance'
  }
  return !reconciliation.has_anchor && hasTransactions ? 'ask' : null
}
