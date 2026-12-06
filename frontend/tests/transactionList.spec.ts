import { describe, expect, it } from 'vitest'
import type { Transaction } from '../src/api/types'
import {
  TRANSACTION_FILTERS,
  addMonths,
  collapseTransfers,
  filterCounts,
  groupByDay,
  matchesFilter,
  matchesSearch,
  monthRange,
  monthTotals,
} from '../src/lib/cashflow'

const tx = (id: number, date: string, amount: string, extra: Partial<Transaction> = {}): Transaction => ({
  id,
  account_id: 1,
  date,
  amount,
  label: `CB LABEL ${id}`,
  label_clean: `Label ${id}`,
  note: null,
  import_id: null,
  category_id: 5,
  category_source: null,
  payee_id: null,
  transfer_with: null,
  contribution_to: null,
  repayment_of: null,
  recurring_of: null,
  splits: [],
  created_at: `${date}T00:00:00`,
  ...extra,
})

// An October, newest first, as the API lists it: both sides of a transfer between two listed
// accounts, a contribution, a loan repayment, a refund and two uncategorized card payments.
const october: Transaction[] = [
  tx(1, '2026-10-31', '-18.90', { category_id: null, label: 'CB BURGER LAB 30/10', label_clean: 'Burger Lab' }),
  tx(2, '2026-10-31', '-6.40', { category_id: null, label: 'CB BOULANGERIE MARTIN', label_clean: 'Boulangerie Martin' }),
  tx(3, '2026-10-28', '2450.00', { label: 'VIR SALAIRE ACME', label_clean: 'Salaire' }),
  tx(4, '2026-10-28', '-200.00', { transfer_with: 5, label: 'VIR SEPA VERS LIVRET A' }),
  tx(5, '2026-10-28', '200.00', { account_id: 2, transfer_with: 4, label: 'VIR SEPA DE COMPTE COURANT' }),
  tx(6, '2026-10-15', '-150.00', { contribution_to: 9, label: 'VIR PEA' }),
  tx(7, '2026-10-10', '-214.30', { repayment_of: 3, label: 'PRLV CREDIT AUTO' }),
  tx(8, '2026-10-05', '25.00', { label: 'REMBOURSEMENT AMAZON', note: 'Câble renvoyé' }),
  tx(9, '2026-10-02', '-1180.00', { label: 'PRLV LOYER' }),
]

describe('monthTotals', () => {
  it('matches a hand count of the month', () => {
    // Income: 2450 + 25 = 2475. Spending: 18.90 + 6.40 + 214.30 + 1180 = 1419.60.
    // Kept: 2475 − 1419.60 = 1055.40. Moved: the transfer's −200 once, and the −150 contribution.
    const totals = monthTotals(october)
    expect(totals).toMatchObject({ income: 2475, spending: 1419.6, kept: 1055.4, moved: 350 })
    expect(totals.savingsRate).toBeCloseTo(1055.4 / 2475, 10)
  })

  it('has no savings rate without income', () => {
    expect(monthTotals([tx(1, '2026-10-01', '-10.00')]).savingsRate).toBeNull()
  })
})

describe('filter chips', () => {
  const rows = collapseTransfers(october)

  it('count exactly the rows each filter then shows', () => {
    const counts = filterCounts(rows)
    for (const filter of TRANSACTION_FILTERS) {
      expect(counts[filter]).toBe(rows.filter((transaction) => matchesFilter(transaction, filter)).length)
    }
    expect(counts).toEqual({ all: 8, uncategorized: 2, transfers: 2, repayments: 1 })
  })

  it('never list a move between your own accounts as uncategorized', () => {
    const transfer = tx(10, '2026-10-01', '-50.00', { category_id: null, transfer_with: 11 })
    expect(matchesFilter(transfer, 'uncategorized')).toBe(false)
    expect(matchesFilter(transfer, 'transfers')).toBe(true)
  })
})

describe('matchesSearch', () => {
  const burger = october[0]

  it('finds the payee, either label or the note, ignoring case and accents', () => {
    expect(matchesSearch(burger, 'burger lab')).toBe(true)
    expect(matchesSearch(burger, '30/10')).toBe(true)
    expect(matchesSearch(burger, 'ramen', 'Ramen Kodo')).toBe(true)
    expect(matchesSearch(october[7], 'cable')).toBe(true)
    expect(matchesSearch(burger, 'pizza')).toBe(false)
    expect(matchesSearch(burger, '  ')).toBe(true)
  })

  it('finds an amount however it is typed', () => {
    for (const typed of ['18.90', '18,90', '-18.9', '€18', '18']) expect(matchesSearch(burger, typed)).toBe(true)
    expect(matchesSearch(burger, '19')).toBe(false)
    expect(matchesSearch(october[8], '1180')).toBe(true)
  })
})

describe('groupByDay', () => {
  it('keeps the order and totals each day without own-account moves', () => {
    const groups = groupByDay(collapseTransfers(october))
    expect(groups.map((group) => group.day)).toEqual(['2026-10-31', '2026-10-28', '2026-10-15', '2026-10-10', '2026-10-05', '2026-10-02'])
    expect(groups[0]).toMatchObject({ total: -25.3 })
    expect(groups[0].transactions.map((t) => t.id)).toEqual([1, 2])
    // The salary, not the transfer to the Livret A.
    expect(groups[1]).toMatchObject({ total: 2450 })
    expect(groups[2]).toMatchObject({ total: 0 })
    expect(groups[3]).toMatchObject({ total: -214.3 })
  })
})

describe('months', () => {
  it('step across years and give their first and last day', () => {
    expect(addMonths('2026-12-01', 1)).toBe('2027-01-01')
    expect(addMonths('2026-01-01', -1)).toBe('2025-12-01')
    expect(monthRange('2026-02-01')).toEqual({ date_from: '2026-02-01', date_to: '2026-02-28' })
    expect(monthRange('2028-02-01')).toEqual({ date_from: '2028-02-01', date_to: '2028-02-29' })
    expect(monthRange('2026-12-01')).toEqual({ date_from: '2026-12-01', date_to: '2026-12-31' })
  })
})
