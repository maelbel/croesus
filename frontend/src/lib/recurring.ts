import type { LeftToSpend, Recurring, Upcoming } from '../api/types'

/** A typed amount, with a comma or a dot for decimals ("12,50" or "12.50"); null when it isn't a
 * positive number (or zero, with `allowZero`). */
export function parseAmount(input: string, allowZero = false): number | null {
  const normalized = input.trim().replace(/\s/g, '').replace(',', '.')
  if (!/^\d+(\.\d+)?$/.test(normalized)) return null
  const value = Number(normalized)
  return value > 0 || (allowZero && value === 0) ? value : null
}

export type Affordability =
  | { status: 'unknown' }
  | { status: 'yes'; remaining: number; perDay: number }
  | { status: 'no'; shortBy: number }

/** Whether a purchase fits in what's left to spend, and what it leaves per day until payday. */
export function affordability(amount: number, left: LeftToSpend): Affordability {
  if (left.left === null) return { status: 'unknown' }
  const remaining = Number(left.left) - amount
  if (remaining < 0) return { status: 'no', shortBy: -remaining }
  return { status: 'yes', remaining, perDay: remaining / left.days_until_payday }
}

export interface Pace {
  /** Share of the budget spent, 0-1 (more when over budget). */
  used: number
  /** Share of the month gone, 0-1. */
  elapsed: number
  ahead: boolean
}

/** Spending against an even pace through the month; null when nothing is budgeted. */
export function pace(left: LeftToSpend): Pace | null {
  if (left.budget_used === null) return null
  const used = Number(left.budget_used)
  const elapsed = Number(left.month_elapsed)
  return { used, elapsed, ahead: used > elapsed }
}

/** Suggestions waiting for the user, on one account or all. */
export function suggestionsFor(items: Recurring[], accountId?: number): Recurring[] {
  return items.filter((r) => r.status === 'suggested' && (accountId === undefined || r.account_id === accountId))
}

/** The projected balance's lowest point dips below zero. */
export function goesNegative(upcoming: Upcoming): boolean {
  return upcoming.lowest !== null && Number(upcoming.lowest.balance) < 0
}

/** Whether the projected low point dips below the low-balance buffer — the line Pulse warns at.
 * Without the setting loaded yet, zero stands in. */
export function belowBuffer(upcoming: Upcoming, buffer: string | null | undefined): boolean {
  return upcoming.lowest !== null && Number(upcoming.lowest.balance) < Number(buffer ?? 0)
}

/** The locale key and values describing when a recurring payment is due, e.g. "every month on
 * the 5th". `weekday` and `month` names come from the caller's locale. */
export function scheduleParams(
  recurring: Pick<Recurring, 'interval' | 'anchor_day' | 'anchor_month'>,
  names: { weekday: (index: number) => string; month: (index: number) => string },
): { key: string; params: Record<string, string | number> } {
  if (recurring.interval === 'weekly') return { key: 'recurring.everyWeek', params: { weekday: names.weekday(recurring.anchor_day) } }
  if (recurring.interval === 'monthly') return { key: 'recurring.everyMonth', params: { day: recurring.anchor_day } }
  return {
    key: 'recurring.everyYear',
    params: { day: recurring.anchor_day, month: names.month((recurring.anchor_month ?? 1) - 1) },
  }
}

/** A recurring payment's rhythm, short, as the Payees artboard writes it: "Monthly · 12th",
 * "Weekly · Monday", "Yearly · 3 Mar" (French: "Mensuel · le 12"). */
export function rhythmParams(
  recurring: Pick<Recurring, 'interval' | 'anchor_day' | 'anchor_month'>,
  names: { weekday: (index: number) => string; month: (index: number) => string; ordinal: (day: number) => string },
): { key: string; params: Record<string, string | number> } {
  if (recurring.interval === 'weekly') return { key: 'recurring.rhythm.weekly', params: { weekday: names.weekday(recurring.anchor_day) } }
  if (recurring.interval === 'monthly') return { key: 'recurring.rhythm.monthly', params: { day: names.ordinal(recurring.anchor_day) } }
  return {
    key: 'recurring.rhythm.yearly',
    params: { day: recurring.anchor_day, month: names.month((recurring.anchor_month ?? 1) - 1) },
  }
}

const ORDINAL_EN: Record<string, string> = { one: 'st', two: 'nd', few: 'rd', other: 'th' }

/** A day of the month as an ordinal: "12th" in English, "12" (after "le") in French. */
export function ordinalDay(day: number, locale: string): string {
  if (!locale.startsWith('en')) return String(day)
  return `${day}${ORDINAL_EN[new Intl.PluralRules('en', { type: 'ordinal' }).select(day)]}`
}
