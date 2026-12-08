import { describe, expect, it } from 'vitest'
import { accountTag } from '../src/lib/accounts'
import { debtFreeMonth, nextRepayment, paidRatio, paymentsLeft, payoffScenario, payoffSchedule, quickPicks, repaymentAccount } from '../src/lib/liabilityMath'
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

describe('what if I paid more', () => {
  // A standard amortization table: 10,000 borrowed at 5% over 36 months is 299.71 a month; with
  // each month's interest rounded to the cent, the 36th payment is 299.69 and the interest 789.54.
  const standard = { remaining_amount: '10000', monthly_payment: '299.71', interest_rate: '5', end_date: null }

  it('matches a standard amortization table to the cent', () => {
    expect(payoffSchedule(standard)).toEqual({ months: 36, interest: 789.54 })
    // 35 full payments and a last one of 299.69: everything borrowed plus the interest.
    expect(35 * 299.71 + 299.69).toBeCloseTo(10000 + 789.54, 2)
  })

  it('pays it off earlier and saves interest with more each month', () => {
    const scenario = payoffScenario(standard, 100, '2027-01-01')
    // 399.71 a month: 27 payments and 582.70 of interest, 9 months and 206.84 less.
    expect(scenario).toEqual({
      kind: 'ends',
      debtFree: '2029-03-01',
      monthsEarlier: 9,
      interestSaved: 206.84,
      interestLeft: 582.7,
      monthly: 399.71,
      neverBefore: false,
    })
  })

  it('changes nothing with nothing more', () => {
    const scenario = payoffScenario(standard, 0, '2027-01-01')
    expect(scenario).toMatchObject({ kind: 'ends', debtFree: '2029-12-01', monthsEarlier: 0, interestSaved: 0, interestLeft: 789.54 })
  })

  it('says when a payment never covers the interest, and from what extra it does', () => {
    // 1% a month on 10,000 is 100 of interest; 80 a month never ends it.
    const below = { remaining_amount: '10000', monthly_payment: '80', interest_rate: '12', end_date: null }
    expect(payoffScenario(below, 0, '2027-01-01')).toEqual({ kind: 'never', interest: 100, needed: 20.01 })
    expect(payoffScenario(below, 300, '2027-01-01')).toMatchObject({ kind: 'ends', neverBefore: true })
  })

  it('only moves the date forward on a 0% loan', () => {
    const free = { remaining_amount: '1000', monthly_payment: '100', interest_rate: '0', end_date: null }
    expect(payoffScenario(free, 100, '2027-01-01')).toMatchObject({ kind: 'ends', monthsEarlier: 5, interestSaved: 0, interestLeft: 0 })
  })

  it('needs a payment and a rate', () => {
    expect(payoffScenario({ ...standard, monthly_payment: null }, 100, '2027-01-01')).toEqual({ kind: 'unknown' })
    expect(payoffScenario({ ...standard, interest_rate: null }, 100, '2027-01-01')).toEqual({ kind: 'unknown' })
  })

  it('offers shortcuts scaled to the payment', () => {
    expect(quickPicks({ monthly_payment: '214.30' })).toEqual([50, 100, 200, 500])
    expect(quickPicks({ monthly_payment: '1177.80' })).toEqual([100, 200, 500, 1000])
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
