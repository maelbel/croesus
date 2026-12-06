import type { MonthlyStats, MonthStats, Recurring } from '../api/types'

/** The running month and the last complete one, from GET /cashflow/stats/monthly. */
export function currentAndLastMonth(stats: MonthlyStats | null): { current: MonthStats | null; last: MonthStats | null } {
  const months = stats?.months ?? []
  return { current: months.at(-1) ?? null, last: months.at(-2) ?? null }
}

/** How many months of usual spending a balance covers; null without spending history. */
export function monthsCovered(balance: number, averageSpending: string | null): number | null {
  const spending = Number(averageSpending)
  return averageSpending !== null && spending > 0 ? balance / spending : null
}

/** Average savings rate over the complete months that had income; null when none did. */
export function averageSavingsRate(stats: MonthlyStats | null): number | null {
  const rates = (stats?.months.slice(0, -1) ?? []).flatMap((m) => (m.savings_rate === null ? [] : [Number(m.savings_rate)]))
  return rates.length ? rates.reduce((sum, rate) => sum + rate, 0) / rates.length : null
}

function addDays(day: string, days: number): string {
  const date = new Date(`${day}T00:00:00Z`)
  date.setUTCDate(date.getUTCDate() + days)
  return date.toISOString().slice(0, 10)
}

/** Confirmed bills and income due from `today` to `days` later, soonest first. */
export function dueWithin(items: Recurring[], today: string, days: number): Recurring[] {
  const until = addDays(today, days)
  return items
    .filter((item) => item.status === 'confirmed' && item.next_date >= today && item.next_date <= until)
    .sort((a, b) => a.next_date.localeCompare(b.next_date) || a.payee_name.localeCompare(b.payee_name))
}

/** Today as YYYY-MM-DD in the browser's own timezone. */
export function localToday(now: Date = new Date()): string {
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`
}

/** The first day (YYYY-MM-01) of the month before the one `today` is in. */
export function lastCompleteMonth(today: string = localToday()): string {
  const [year, month] = today.split('-').map(Number)
  return month === 1 ? `${year - 1}-12-01` : `${year}-${String(month - 1).padStart(2, '0')}-01`
}
