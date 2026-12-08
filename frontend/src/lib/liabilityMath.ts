import type { Liability, LinkedTransactions } from '../api/types'
import { addMonths } from './cashflow'

export function paidRatio(liability: Pick<Liability, 'initial_amount' | 'remaining_amount'>) {
  const initial = Number(liability.initial_amount)
  if (initial <= 0) return 0
  return Math.min(1, Math.max(0, (initial - Number(liability.remaining_amount)) / initial))
}

const MAX_MONTHS = 600

type PayoffLoan = Pick<Liability, 'remaining_amount' | 'monthly_payment' | 'interest_rate'>

const cents = (value: number) => Math.round(value * 100) / 100

/** What's left to pay on a loan from its own remaining balance, rate and monthly payment (plus
 * `extra` a month): the standard amortization, as a lender's table does it — each month the
 * interest on the balance, rounded to the cent, is added, then the payment taken off. Null when
 * it can't be worked out: no payment, nothing left, or a payment that doesn't even cover the
 * interest (capped at 50 years). The last payment is only what's left of the balance. */
export function payoffSchedule(liability: PayoffLoan, extra = 0): { months: number; interest: number } | null {
  const rate = Number(liability.interest_rate ?? 0) / 100 / 12
  const payment = Number(liability.monthly_payment ?? 0) + extra
  let balance = Number(liability.remaining_amount)
  if (Number(liability.monthly_payment ?? 0) <= 0 || balance <= 0) return null
  let months = 0
  let interest = 0
  while (balance > 0 && months < MAX_MONTHS) {
    const monthInterest = cents(balance * rate)
    interest += monthInterest
    balance = cents(balance + monthInterest - Math.min(payment, balance + monthInterest))
    months++
  }
  return months < MAX_MONTHS ? { months, interest: cents(interest) } : null
}

export type PayoffScenario =
  | { kind: 'unknown' } // no monthly payment or rate to work from
  | { kind: 'never'; interest: number; needed: number } // the payment (with the extra) is below a month's interest
  | {
      kind: 'ends'
      debtFree: string
      monthsEarlier: number
      interestSaved: number
      interestLeft: number
      monthly: number
      neverBefore: boolean // today's payment alone never ends it
    }

/** "What if I paid `extra` more a month": the new debt-free month (from `month`, the current
 * month's first day), how much earlier, the interest saved and left, and the new monthly total. */
export function payoffScenario(
  liability: PayoffLoan & Pick<Liability, 'end_date'>,
  extra: number,
  month: string,
): PayoffScenario {
  const payment = Number(liability.monthly_payment ?? 0)
  if (payment <= 0 || liability.interest_rate === null || Number(liability.remaining_amount) <= 0) return { kind: 'unknown' }
  const base = payoffSchedule(liability)
  const more = payoffSchedule(liability, extra)
  if (!more) {
    const interest = cents((Number(liability.remaining_amount) * Number(liability.interest_rate)) / 100 / 12)
    return { kind: 'never', interest, needed: cents(Math.max(0, interest - payment) + 0.01) }
  }
  return {
    kind: 'ends',
    debtFree: addMonths(month, more.months - 1),
    monthsEarlier: base ? base.months - more.months : 0,
    interestSaved: base ? cents(base.interest - more.interest) : 0,
    interestLeft: more.interest,
    monthly: cents(payment + extra),
    neverBefore: base === null,
  }
}

/** The shortcut amounts for "what if I paid more", scaled to the loan's monthly payment. */
export function quickPicks(liability: Pick<Liability, 'monthly_payment'>): number[] {
  return Number(liability.monthly_payment ?? 0) >= 800 ? [100, 200, 500, 1000] : [50, 100, 200, 500]
}

export function paymentsLeft(liability: PayoffLoan): number | null {
  return payoffSchedule(liability)?.months ?? null
}

/** The month the loan is paid off (its first day): the last of the payments left from `month`
 * (the current month's first day), else the loan's own end date; null when neither is known. */
export function debtFreeMonth(
  liability: Pick<Liability, 'remaining_amount' | 'monthly_payment' | 'interest_rate' | 'end_date'>,
  month: string,
): string | null {
  const schedule = payoffSchedule(liability)
  if (schedule) return addMonths(month, schedule.months - 1)
  return liability.end_date ? `${liability.end_date.slice(0, 7)}-01` : null
}

/** The account the repayments come from: the one most of them come from. */
export function repaymentAccount(repayments: Pick<LinkedTransactions, 'transactions'>): number | null {
  const counts = new Map<number, number>()
  for (const transaction of repayments.transactions) counts.set(transaction.account_id, (counts.get(transaction.account_id) ?? 0) + 1)
  let best: number | null = null
  for (const [id, count] of counts) if (best === null || count > (counts.get(best) ?? 0)) best = id
  return best
}

/** The next repayment expected: a month after the latest one (repayments are newest first). */
export function nextRepayment(repayments: Pick<LinkedTransactions, 'transactions'>): string | null {
  const latest = repayments.transactions[0]?.date
  if (!latest) return null
  const day = new Date(`${latest}T00:00:00Z`)
  const wanted = day.getUTCDate()
  day.setUTCDate(1)
  day.setUTCMonth(day.getUTCMonth() + 1)
  const lastDay = new Date(Date.UTC(day.getUTCFullYear(), day.getUTCMonth() + 1, 0)).getUTCDate()
  day.setUTCDate(Math.min(wanted, lastDay))
  return day.toISOString().slice(0, 10)
}
