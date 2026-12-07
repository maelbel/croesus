import { describe, expect, it } from 'vitest'
import { accountTag } from '../src/lib/accounts'
import { debtFreeMonth, nextRepayment, paidRatio, paymentsLeft, payoffSchedule, repaymentAccount } from '../src/lib/liabilityMath'
import en from '../src/locales/en'
import fr from '../src/locales/fr'
import type { Transaction } from '../src/api/types'

// Wealth › Liabilities (#141): the loan figures and the repayments' summary.

const loan = (patch: Partial<{ remaining_amount: string; monthly_payment: string | null; interest_rate: string | null; end_date: string | null }> = {}) => ({
  remaining_amount: '1000',
  monthly_payment: '100',
  interest_rate: null,
  end_date: null,
  ...patch,
})

const repayment = (id: number, date: string, accountId = 1) => ({ id, date, account_id: accountId }) as Transaction

describe('the payoff', () => {
  it('pays a loan without interest in balance / payment months, the last one partial', () => {
    expect(payoffSchedule(loan())).toEqual({ months: 10, interest: 0 })
    expect(payoffSchedule(loan({ remaining_amount: '1050' }))).toEqual({ months: 11, interest: 0 })
  })

  it('adds a month of interest before each payment', () => {
    // 1% a month on 1000, paying 510: 1010 - 510 = 500, then 505 paid in full.
    expect(payoffSchedule(loan({ monthly_payment: '510', interest_rate: '12' }))).toEqual({ months: 2, interest: 15 })
  })

  it("can't be worked out without a payment, with nothing left, or a payment under the interest", () => {
    expect(payoffSchedule(loan({ monthly_payment: null }))).toBeNull()
    expect(payoffSchedule(loan({ remaining_amount: '0' }))).toBeNull()
    expect(payoffSchedule(loan({ monthly_payment: '5', interest_rate: '12' }))).toBeNull()
    expect(paymentsLeft(loan())).toBe(10)
  })

  it('is debt-free in the month of the last payment, else on the end date', () => {
    expect(debtFreeMonth(loan(), '2026-12-01')).toBe('2027-09-01')
    expect(debtFreeMonth(loan({ monthly_payment: null, end_date: '2029-02-10' }), '2026-12-01')).toBe('2029-02-01')
    expect(debtFreeMonth(loan({ monthly_payment: null }), '2026-12-01')).toBeNull()
  })

  it('measures how much is paid off', () => {
    expect(paidRatio({ initial_amount: '9000', remaining_amount: '5787.80' })).toBeCloseTo(0.357)
    expect(paidRatio({ initial_amount: '0', remaining_amount: '0' })).toBe(0)
  })
})

describe('the repayments', () => {
  it('come from the account most of them come from', () => {
    expect(repaymentAccount({ transactions: [repayment(1, '2026-10-10', 2), repayment(2, '2026-09-10', 3), repayment(3, '2026-08-10', 2)] })).toBe(2)
    expect(repaymentAccount({ transactions: [] })).toBeNull()
  })

  it('expect the next one a month after the latest, on a short month its last day', () => {
    expect(nextRepayment({ transactions: [repayment(1, '2026-10-10'), repayment(2, '2026-09-10')] })).toBe('2026-11-10')
    expect(nextRepayment({ transactions: [repayment(1, '2027-01-31')] })).toBe('2027-02-28')
    expect(nextRepayment({ transactions: [repayment(1, '2026-12-05')] })).toBe('2027-01-05')
    expect(nextRepayment({ transactions: [] })).toBeNull()
  })
})

describe('an account a loan paid for', () => {
  it('is tagged with the loan, after a foreign value and before staleness', () => {
    const input = { isCash: false, balanceDiffers: false, convertedValue: null, staleDays: 64, performance: 0.1 }
    expect(accountTag({ ...input, linkedLoanType: 'mortgage' })).toEqual({ kind: 'linkedLoan', loanType: 'mortgage', tone: 'muted' })
    expect(accountTag({ ...input, linkedLoanType: 'mortgage', convertedValue: 5 })?.kind).toBe('converted')
    expect(accountTag({ ...input, linkedLoanType: null })?.kind).toBe('stale')
  })
})

describe('locales', () => {
  it('has every Liabilities text in EN and FR', () => {
    for (const section of ['liabilities', 'liabilityDetail', 'loan', 'accounts'] as const) {
      expect(Object.keys(fr[section]).sort()).toEqual(Object.keys(en[section]).sort())
    }
  })
})
