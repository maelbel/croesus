import type { RouteLocationRaw } from 'vue-router'
import type { Currency, PulseItem } from '../api/types'
import { i18n } from '../i18n'
import { formatCurrency, formatDate, formatMonth, formatMonthYear, formatRate, formatShare } from './format'
import { formatReturn, gapPoints } from './benchmark'
import { cashflowTab } from './cashflowTabs'

/** A Pulse item as the feed shows it: worded in the user's language, with a link to the page
 * where it's resolved. */
export interface PulseEntry {
  id: string
  level: PulseItem['level']
  app: string
  title: string
  detail: string
  action: string
  to: RouteLocationRaw
}

type Params = PulseItem['params']

const t = (key: string, values: Record<string, unknown> = {}) => i18n.global.t(key, values)
const tc = (key: string, count: number, values: Record<string, unknown> = {}) =>
  i18n.global.t(key, { count, ...values }, count)

function money(params: Params, key: string): string {
  return formatCurrency(String(params[key] ?? 0), (params.currency as Currency | null) ?? undefined)
}

function date(params: Params, key: string): string {
  return formatDate(String(params[key]))
}

const account = (params: Params): RouteLocationRaw => ({ name: 'account', params: { id: String(params.account_id) } })
const envelope = (params: Params): RouteLocationRaw => ({ name: 'envelope', params: { id: String(params.envelope_id) } })
const liability = (params: Params): RouteLocationRaw => ({ name: 'liability', params: { id: String(params.liability_id) } })

type Describe = (params: Params) => Omit<PulseEntry, 'id' | 'level' | 'app'>

const KINDS: Record<string, Describe> = {
  low_balance: (p) => ({
    title: t(Number(p.balance) < 0 ? 'pulse.lowBalance.belowZero' : 'pulse.lowBalance.belowBuffer', {
      account: p.account_name,
      amount: money(p, 'balance'),
      date: date(p, 'date'),
    }),
    detail: t('pulse.lowBalance.detail', { buffer: money(p, 'buffer') }),
    action: t('pulse.action.seeUpcoming'),
    to: cashflowTab('upcoming'),
  }),
  balance_mismatch: (p) => ({
    title: t('pulse.balanceMismatch.title', { account: p.account_name, amount: money(p, 'difference') }),
    detail: t('pulse.balanceMismatch.detail', {
      date: date(p, 'date'),
      bank: money(p, 'file_balance'),
      ledger: money(p, 'ledger_balance'),
    }),
    action: t('pulse.action.openAccount'),
    to: account(p),
  }),
  uncategorized: (p) => ({
    title: tc('pulse.uncategorized.title', Number(p.count)),
    detail: t('pulse.uncategorized.detail'),
    action: t('pulse.action.categorize'),
    to: cashflowTab('transactions', { filter: 'uncategorized' }),
  }),
  recurring_suggestions: (p) => ({
    title: tc('pulse.recurringSuggestions.title', Number(p.count)),
    detail: t('pulse.recurringSuggestions.detail'),
    action: t('pulse.action.review'),
    to: cashflowTab('upcoming'),
  }),
  price_increase: (p) => ({
    title: t('pulse.priceIncrease.title', {
      payee: p.payee_name,
      previous: money(p, 'previous_amount'),
      amount: money(p, 'amount'),
    }),
    detail: t('pulse.priceIncrease.detail', { date: date(p, 'date'), yearly: money(p, 'yearly_difference') }),
    action: t('pulse.action.subscriptions'),
    to: cashflowTab('upcoming'),
  }),
  envelope_overspent: (p) => ({
    title: t('pulse.envelopeOverspent.title', { envelope: p.envelope_name, amount: money(p, 'over'), target: money(p, 'target') }),
    detail: t('pulse.envelopeSpent', { spent: money(p, 'spent'), target: money(p, 'target') }),
    action: t('pulse.action.openEnvelope'),
    to: envelope(p),
  }),
  envelope_nearly_spent: (p) => ({
    title: t('pulse.envelopeNearlySpent.title', { envelope: p.envelope_name, amount: money(p, 'left') }),
    detail: t('pulse.envelopeSpent', { spent: money(p, 'spent'), target: money(p, 'target') }),
    action: t('pulse.action.openEnvelope'),
    to: envelope(p),
  }),
  stale_valuation: (p) => ({
    title: tc('pulse.staleValuation.title', Number(p.days), { account: p.account_name }),
    detail: t('pulse.staleValuation.detail', { date: date(p, 'last_date') }),
    action: t('pulse.action.addValuation'),
    to: account(p),
  }),
  monthly_recap: (p) => ({
    title: t(Number(p.ready) ? 'pulse.monthlyRecap.ready' : 'pulse.monthlyRecap.write', { month: formatMonth(String(p.month)) }),
    detail: t('pulse.monthlyRecap.detail'),
    action: t(Number(p.ready) ? 'pulse.action.readRecap' : 'pulse.action.writeRecap'),
    to: { name: 'assistant', query: { recap: String(p.month) } },
  }),
  ceiling_near: (p) => ({
    title: t('pulse.ceiling.near', { account: p.account_name, left: money(p, 'left') }),
    detail: t('pulse.ceiling.detail', { used: money(p, 'used'), ceiling: money(p, 'ceiling') }),
    action: t('pulse.action.seeInsights'),
    to: { name: 'insights' },
  }),
  ceiling_reached: (p) => ({
    title: t('pulse.ceiling.reached', { account: p.account_name, ceiling: money(p, 'ceiling') }),
    detail: t('pulse.ceiling.detail', { used: money(p, 'used'), ceiling: money(p, 'ceiling') }),
    action: t('pulse.action.seeInsights'),
    to: { name: 'insights' },
  }),
  holding_concentration: (p) => ({
    title: t('pulse.concentration.title', { name: p.name, share: formatShare(Number(p.share) / 100) }),
    detail: t('pulse.concentration.detail', { value: money(p, 'value'), total: money(p, 'total_assets') }),
    action: t('pulse.action.openAccount'),
    to: account(p),
  }),
  emergency_fund_large: (p) => ({
    title: tc('pulse.emergencyFundLarge.title', Math.round(Number(p.months))),
    detail: t('pulse.emergencyFundLarge.detail', { balance: money(p, 'balance'), accounts: p.accounts, spending: money(p, 'monthly_spending') }),
    action: t('pulse.action.seeInsights'),
    to: { name: 'insights' },
  }),
  mortgage_above_return: (p) => ({
    title: t('pulse.mortgageAboveReturn.title', { loan: p.liability_name, rate: formatRate(Number(p.rate)) }),
    detail: t('pulse.mortgageAboveReturn.detail', { yours: formatReturn(Number(p.yours) / 100), since: formatMonthYear(`${String(p.since).slice(0, 7)}-01`) }),
    action: t('pulse.action.openLoan'),
    to: liability(p),
  }),
  benchmark_behind: (p) => {
    const rate = p.benchmark_kind === 'rate'
    const benchmark = rate ? t('pulse.benchmarkBehind.expected') : String(p.benchmark)
    const since = formatMonthYear(`${String(p.since).slice(0, 7)}-01`)
    return {
      title: t('pulse.benchmarkBehind.title', { yours: formatReturn(Number(p.yours) / 100), gap: gapPoints(Number(p.gap) / 100).points, benchmark }),
      detail: t(rate ? 'pulse.benchmarkBehind.detailRate' : 'pulse.benchmarkBehind.detail', { benchmark, theirs: formatReturn(Number(p.theirs) / 100), since }),
      action: t('pulse.action.seeInsights'),
      to: { name: 'insights' },
    }
  },
  wrapper_unused: (p) => ({
    title: t(p.status === 'empty' ? 'pulse.wrapperUnused.empty' : 'pulse.wrapperUnused.missing', { wrapper: t(`insights.wrappers.name.${p.wrapper}`) }),
    detail: t(`pulse.wrapperUnused.detail.${p.wrapper === 'lep' ? 'lep' : 'other'}`, { ceiling: money(p, 'ceiling') }),
    action: t('pulse.action.seeInsights'),
    to: { name: 'insights' },
  }),
  unpriced_holdings: (p) => ({
    title: tc('pulse.unpricedHoldings.title', Number(p.count), { account: p.account_name }),
    detail: t('pulse.unpricedHoldings.detail'),
    action: t('pulse.action.openAccount'),
    to: account(p),
  }),
}

/** The feed's entries, in the server's order. An item of a kind this build doesn't know (a newer
 * server) is left out rather than shown half-worded. */
export function pulseEntries(items: PulseItem[]): PulseEntry[] {
  return items.flatMap((item) => {
    const describe = KINDS[item.kind]
    return describe ? [{ id: item.id, level: item.level, app: item.app, ...describe(item.params) }] : []
  })
}

export const PULSE_LEVEL_STYLE: Record<PulseItem['level'], { icon: string; color: string }> = {
  alert: { icon: 'i-lucide-triangle-alert', color: 'text-rust' },
  warning: { icon: 'i-lucide-circle-alert', color: 'text-warning' },
  hint: { icon: 'i-lucide-lightbulb', color: 'text-subtle' },
}
