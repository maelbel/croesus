import type { CeilingInsight, InvestmentInsight, MonthlyStats } from '../api/types'

/** How close a wrapper is to its ceiling before Insights and Pulse flag it (as the server does). */
export const NEAR_CEILING = 0.95

/** One investment account's bar, as the design draws it: what was paid in (grey) then what the
 * market added (green) or took away (red), both against the biggest account so bars compare.
 * When the market took money away, the grey part stops at the value and the red part is the loss. */
export function investmentBars(accounts: InvestmentInsight[]) {
  const top = Math.max(1, ...accounts.flatMap((a) => [Number(a.value ?? 0), Number(a.paid_in ?? 0)]))
  return accounts.map((account) => {
    const value = Number(account.value ?? 0)
    const paid = account.paid_in === null ? null : Number(account.paid_in)
    const market = paid === null ? null : value - paid
    return {
      account,
      market,
      paidWidth: `${((paid === null ? value : Math.min(paid, value)) / top) * 100}%`,
      marketWidth: `${(market === null ? 0 : Math.abs(market) / top) * 100}%`,
      down: market !== null && market < 0,
    }
  })
}

/** The last six complete months' savings rates (the running month would always look low), as bar
 * heights against the best of them; a month with no income has no rate and a flat bar. */
export function savingsRateBars(stats: MonthlyStats | null, count = 6) {
  const months = (stats?.months.slice(0, -1) ?? []).slice(-count)
  const top = Math.max(0.05, ...months.map((m) => Number(m.savings_rate ?? 0)))
  return months.map((m, i) => {
    const rate = m.savings_rate === null ? null : Number(m.savings_rate)
    return {
      month: m.month,
      rate,
      height: `${Math.max(4, ((rate === null ? 0 : Math.max(0, rate)) / top) * 90)}px`,
      latest: i === months.length - 1,
    }
  })
}

export function ceilingTone(ceiling: Pick<CeilingInsight, 'ratio'>): 'near' | 'ok' {
  return Number(ceiling.ratio) >= NEAR_CEILING ? 'near' : 'ok'
}
