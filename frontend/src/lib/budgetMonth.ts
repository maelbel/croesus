import type { BudgetMonthLine } from '../api/types'

/** A month as the API's path names it (YYYY-MM), from any of its days (YYYY-MM-DD or a Date). */
export function monthKey(day: string | Date): string {
  if (typeof day === 'string') return day.slice(0, 7)
  return `${day.getFullYear()}-${String(day.getMonth() + 1).padStart(2, '0')}`
}

/** The month `count` months after (or before, when negative) a YYYY-MM month. */
export function shiftMonth(month: string, count: number): string {
  const [year, monthNumber] = month.split('-').map(Number)
  const index = year * 12 + (monthNumber - 1) + count
  return `${Math.floor(index / 12)}-${String((index % 12) + 1).padStart(2, '0')}`
}

/** A YYYY-MM month's first day (YYYY-MM-DD), for the date formatters. */
export const firstDay = (month: string) => `${month}-01`

export type LineStatus = 'unbudgeted' | 'over' | 'ahead' | 'onTrack'

/** How much of a line's budget is spent, 0-1 (more when over); spending with nothing planned
 * counts as fully over. */
export function lineUsed(line: BudgetMonthLine): number {
  const planned = Number(line.planned ?? 0)
  const spent = Number(line.spent)
  if (planned > 0) return spent / planned
  return spent > 0 ? 2 : 0
}

// Spending this far past the even pace counts as ahead of it.
const AHEAD_MARGIN = 0.15

/** Not budgeted ("everything else" without a plan: nothing to be over or under), over budget,
 * ahead of an even pace through the month, or on track. */
export function lineStatus(line: BudgetMonthLine, monthElapsed: number): LineStatus {
  if (line.planned === null) return 'unbudgeted'
  if (Number(line.left) < 0) return 'over'
  return lineUsed(line) > monthElapsed + AHEAD_MARGIN ? 'ahead' : 'onTrack'
}

/** What the "not planned yet" line says: some left to plan, more planned than there is, or
 * every euro planned. */
export function restStatus(notPlanned: string): 'rest' | 'overPlanned' | 'balanced' {
  const value = Number(notPlanned)
  if (value > 0) return 'rest'
  return value < 0 ? 'overPlanned' : 'balanced'
}
