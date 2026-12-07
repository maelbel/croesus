import type { Liability, LinkedTransactions } from '../api/types'
import { addMonths } from './cashflow'

export function paidRatio(liability: Pick<Liability, 'initial_amount' | 'remaining_amount'>) {
  const initial = Number(liability.initial_amount)
  if (initial <= 0) return 0
  return Math.min(1, Math.max(0, (initial - Number(liability.remaining_amount)) / initial))
}

const MAX_MONTHS = 600

/** What's left to pay on a loan from its own remaining balance, rate and monthly payment: the
 * standard amortization (balance += a month's interest, minus the payment), month by month. Null
 * when it can't be worked out: no payment, nothing left, or a payment that doesn't even cover the
 * interest (capped at 50 years). The last payment is only what's left of the balance. */
export function payoffSchedule(
  liability: Pick<Liability, 'remaining_amount' | 'monthly_payment' | 'interest_rate'>,
): { months: number; interest: number } | null {
  const rate = Number(liability.interest_rate ?? 0) / 100 / 12
  const payment = Number(liability.monthly_payment ?? 0)
  let balance = Number(liability.remaining_amount)
  if (payment <= 0 || balance <= 0) return null
  let months = 0
  let interest = 0
  while (balance > 0.005 && months < MAX_MONTHS) {
    const monthInterest = balance * rate
    interest += monthInterest
    balance = balance + monthInterest - Math.min(payment, balance + monthInterest)
    months++
  }
  return months < MAX_MONTHS ? { months, interest: Math.round(interest * 100) / 100 } : null
}

export function paymentsLeft(liability: Pick<Liability, 'remaining_amount' | 'monthly_payment' | 'interest_rate'>): number | null {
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
