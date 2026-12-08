import type { MonthlyStats, NetWorthHistoryPoint } from '../api/types'
import { addMonths } from './cashflow'

// Where net worth is heading: deliberately simple (see the roadmap's non-goals). Each month adds
// what you save, and what you have grows at a yearly return compounded monthly.

export const HORIZONS = [5, 10, 20, 30] as const
export const MAX_YEARS = 50

/** Your average monthly saving (income less spending, transfers to your own accounts excluded)
 * over the last 6 complete months with any money in or out; null with none. */
export function averageSaving(stats: MonthlyStats | null, count = 6): number | null {
  const months = (stats?.months.slice(0, -1) ?? []).filter((m) => Number(m.income) > 0 || Number(m.spending) > 0).slice(-count)
  if (!months.length) return null
  return months.reduce((sum, m) => sum + Number(m.net), 0) / months.length
}

/** Net worth month by month from `start`: entry 0 is today, entry m the value m months on. */
export function project(start: number, saving: number, yearlyReturn: number, months: number): number[] {
  const values = [start]
  for (let m = 1; m <= months; m++) values.push(values[m - 1]! * (1 + yearlyReturn / 12) + saving)
  return values
}

/** How many months until `target` is reached (0 if it already is), or null if not within 50 years. */
export function monthsToReach(start: number, saving: number, yearlyReturn: number, target: number): number | null {
  if (start >= target) return 0
  let value = start
  for (let m = 1; m <= MAX_YEARS * 12; m++) {
    value = value * (1 + yearlyReturn / 12) + saving
    if (value >= target) return m
  }
  return null
}

export interface ProjectionRow {
  date: string
  /** Actual net worth, up to today. */
  actual: number | null
  /** The projection, from today. */
  projected: number | null
}

/** The chart's rows: the last month-end values of the history (as many years back as the horizon,
 * capped at 5), then the projection from `month` (the current month's first day). Today is in both. */
export function projectionRows(history: NetWorthHistoryPoint[], today: number, month: string, values: number[]): ProjectionRow[] {
  const backTo = addMonths(month, -Math.min(5, Math.ceil((values.length - 1) / 12)) * 12)
  const byMonth = new Map<string, number>()
  for (const point of history) {
    const pointMonth = `${point.date.slice(0, 7)}-01`
    if (pointMonth >= backTo && pointMonth < month) byMonth.set(pointMonth, point.net_worth) // the month's last value
  }
  const past = [...byMonth.entries()].sort(([a], [b]) => a.localeCompare(b)).map(([date, actual]) => ({ date, actual, projected: null }))
  return [
    ...past,
    { date: month, actual: today, projected: today },
    ...values.slice(1).map((projected, i) => ({ date: addMonths(month, i + 1), actual: null, projected })),
  ]
}
