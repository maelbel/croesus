import { CASH_ACCOUNT_TYPES, type Account, type AccountType, type Transaction, type TransactionQuery } from '../api/types'

/** Accounts with a transaction ledger: checking and regulated savings. Investments keep their
 * valuations (see the cash flow plan's second principle). */
export function isCashAccount(type: AccountType): boolean {
  return CASH_ACCOUNT_TYPES.includes(type)
}

export function cashAccounts(accounts: Account[]): Account[] {
  return accounts.filter((account) => isCashAccount(account.type)).sort((a, b) => a.name.localeCompare(b.name))
}

/** Cash accounts with checking ones first: that's where bills and salaries usually land, so the
 * first one is the account Upcoming and Pulse project by default. */
export function checkingFirst(accounts: Account[]): Account[] {
  return [...accounts].sort((a, b) => Number(b.type === 'checking') - Number(a.type === 'checking'))
}

/** The query string for GET /cashflow/transactions, leaving out empty filters. */
export function transactionQueryString(query: TransactionQuery): string {
  const params = new URLSearchParams()
  if (query.account_id !== undefined) params.set('account_id', String(query.account_id))
  if (query.date_from) params.set('date_from', query.date_from)
  if (query.date_to) params.set('date_to', query.date_to)
  const search = query.search?.trim()
  if (search) params.set('search', search)
  if (query.category_id !== undefined) params.set('category_id', String(query.category_id))
  if (query.uncategorized) params.set('uncategorized', 'true')
  if (query.payee_id !== undefined) params.set('payee_id', String(query.payee_id))
  if (query.limit !== undefined) params.set('limit', String(query.limit))
  const text = params.toString()
  return text ? `?${text}` : ''
}

/** A transfer shows up twice (out of one account, into another): when both sides are listed,
 * keep only the money-out side, which then stands for the whole transfer. */
export function collapseTransfers(transactions: Transaction[]): Transaction[] {
  const listed = new Set(transactions.map((t) => t.id))
  return transactions.filter(
    (t) => t.transfer_with == null || Number(t.amount) < 0 || !listed.has(t.transfer_with),
  )
}

// --- The Transactions tab: one month at a time ------------------------------------------------

/** Moves between your own accounts (a transfer, or a contribution to an investment account):
 * never income or spending. */
export function isOwnMove(transaction: Partial<Pick<Transaction, 'transfer_with' | 'contribution_to'>>): boolean {
  return transaction.transfer_with != null || transaction.contribution_to != null
}

export const TRANSACTION_FILTERS = ['all', 'uncategorized', 'transfers', 'repayments'] as const
export type TransactionFilter = (typeof TRANSACTION_FILTERS)[number]

const FILTER_TESTS: Record<TransactionFilter, (transaction: Transaction) => boolean> = {
  all: () => true,
  // As the API's uncategorized search: a move between your own accounts needs no category.
  uncategorized: (transaction) => transaction.category_id === null && !isOwnMove(transaction),
  transfers: isOwnMove,
  repayments: (transaction) => transaction.repayment_of != null,
}

export function matchesFilter(transaction: Transaction, filter: TransactionFilter): boolean {
  return FILTER_TESTS[filter](transaction)
}

/** How many of `transactions` each filter keeps: what the list then shows under it. */
export function filterCounts(transactions: Transaction[]): Record<TransactionFilter, number> {
  return Object.fromEntries(
    TRANSACTION_FILTERS.map((filter) => [filter, transactions.filter(FILTER_TESTS[filter]).length]),
  ) as Record<TransactionFilter, number>
}

const cents = (amount: string) => Math.round(Number(amount) * 100)

export interface MonthTotals {
  income: number
  /** Positive. Bills and loan repayments count; moves between your own accounts don't. */
  spending: number
  kept: number
  /** Share of the income kept, 0-1 (negative when spending more than earning); null without income. */
  savingsRate: number | null
  /** Money sent to your own accounts (transfers out, contributions): not counted as spending. */
  moved: number
}

/** A month's totals, counted as the dashboard counts them (see the backend's services/stats.py).
 * Summed in cents, so they match a hand calculation. */
export function monthTotals(
  transactions: (Pick<Transaction, 'amount'> & Partial<Pick<Transaction, 'transfer_with' | 'contribution_to'>>)[],
): MonthTotals {
  let income = 0
  let spending = 0
  let moved = 0
  for (const transaction of transactions) {
    const amount = cents(transaction.amount)
    if (isOwnMove(transaction)) {
      // A transfer between two listed accounts shows on both: only its money-out side is "moved".
      if (amount < 0) moved -= amount
    } else if (amount > 0) income += amount
    else spending -= amount
  }
  const kept = income - spending
  return {
    income: income / 100,
    spending: spending / 100,
    kept: kept / 100,
    savingsRate: income > 0 ? kept / income : null,
    moved: moved / 100,
  }
}

// Case and accents don't matter: "supermarche" finds "Supermarché".
const fold = (text: string) => text.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase()

/** Whether a transaction matches what's typed in the search box: its payee, clean or bank label,
 * note, or amount ("18.90", "18,90", "-18.9" and "€18" all find -€18.90). */
export function matchesSearch(transaction: Transaction, query: string, payeeName?: string): boolean {
  const typed = query.trim()
  if (!typed) return true
  const text = fold(typed)
  const fields = [payeeName, transaction.label_clean, transaction.label, transaction.note]
  if (fields.some((field) => field && fold(field).includes(text))) return true
  const number = typed.replace(/[\s€$£+\-−]/g, '').replace(',', '.')
  return /^\d+(\.\d*)?$/.test(number) && Math.abs(Number(transaction.amount)).toFixed(2).startsWith(number)
}

export interface DayGroup {
  day: string // YYYY-MM-DD
  /** The day's money in and out, moves between your own accounts left out. */
  total: number
  transactions: Transaction[]
}

/** Newest-first transactions grouped by day, keeping their order. */
export function groupByDay(transactions: Transaction[]): DayGroup[] {
  const groups: { day: string; cents: number; transactions: Transaction[] }[] = []
  for (const transaction of transactions) {
    let group = groups.at(-1)
    if (group?.day !== transaction.date) {
      group = { day: transaction.date, cents: 0, transactions: [] }
      groups.push(group)
    }
    group.transactions.push(transaction)
    if (!isOwnMove(transaction)) group.cents += cents(transaction.amount)
  }
  return groups.map(({ day, cents: total, transactions: items }) => ({ day, total: total / 100, transactions: items }))
}

/** The first day of the month `count` months after `month` (before, when negative). */
export function addMonths(month: string, count: number): string {
  const index = Number(month.slice(0, 4)) * 12 + Number(month.slice(5, 7)) - 1 + count
  return `${Math.floor(index / 12)}-${String((index % 12) + 1).padStart(2, '0')}-01`
}

/** A month's first and last day, for the API's date_from and date_to (both included). */
export function monthRange(month: string): { date_from: string; date_to: string } {
  const last = new Date(`${addMonths(month, 1)}T00:00:00Z`)
  last.setUTCDate(0)
  return { date_from: month, date_to: last.toISOString().slice(0, 10) }
}

/** The envelopes these categories fill (see envelopeForCategory), each once, in order. */
export function envelopesForCategories<E extends { id: number; category_ids: number[] }>(
  categoryIds: (number | null)[],
  parentOf: (categoryId: number) => number | null,
  envelopes: E[],
): E[] {
  const found = categoryIds.map((id) => envelopeForCategory(id, parentOf, envelopes)).filter((e): e is E => e !== undefined)
  return found.filter((envelope, index) => found.findIndex((other) => other.id === envelope.id) === index)
}

/** The envelope a category fills: one linked to it or to its parent (an envelope filled by a
 * category is filled by its subcategories too). */
export function envelopeForCategory<E extends { category_ids: number[] }>(
  categoryId: number | null,
  parentOf: (categoryId: number) => number | null,
  envelopes: E[],
): E | undefined {
  if (categoryId === null) return undefined
  const parent = parentOf(categoryId)
  return (
    envelopes.find((envelope) => envelope.category_ids.includes(categoryId)) ??
    (parent !== null ? envelopes.find((envelope) => envelope.category_ids.includes(parent)) : undefined)
  )
}

export function isTransactionFilter(value: unknown): value is TransactionFilter {
  return (TRANSACTION_FILTERS as readonly unknown[]).includes(value)
}
