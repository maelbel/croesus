import { CASH_ACCOUNT_TYPES, type Account, type AccountType, type Transaction, type TransactionQuery } from '../api/types'

/** Accounts with a transaction ledger: checking and regulated savings. Investments keep their
 * valuations (see the cash flow plan's second principle). */
export function isCashAccount(type: AccountType): boolean {
  return CASH_ACCOUNT_TYPES.includes(type)
}

export function cashAccounts(accounts: Account[]): Account[] {
  return accounts.filter((account) => isCashAccount(account.type)).sort((a, b) => a.name.localeCompare(b.name))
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
  const text = params.toString()
  return text ? `?${text}` : ''
}

/** Money in and out over a list of transactions, as numbers (amounts arrive as strings).
 * Transfers and contributions are neither income nor spending, so they're left out. */
export function totals(
  transactions: { amount: string; transfer_with?: number | null; contribution_to?: number | null }[],
): {
  inflow: number
  outflow: number
  net: number
} {
  let inflow = 0
  let outflow = 0
  for (const transaction of transactions) {
    // Transfers and contributions move money between your own accounts: never income or spending.
    if (transaction.transfer_with != null || transaction.contribution_to != null) continue
    const amount = Number(transaction.amount)
    if (amount >= 0) inflow += amount
    else outflow += amount
  }
  return { inflow, outflow, net: inflow + outflow }
}

/** A transfer shows up twice (out of one account, into another): when both sides are listed,
 * keep only the money-out side, which then stands for the whole transfer. */
export function collapseTransfers(transactions: Transaction[]): Transaction[] {
  const listed = new Set(transactions.map((t) => t.id))
  return transactions.filter(
    (t) => t.transfer_with == null || Number(t.amount) < 0 || !listed.has(t.transfer_with),
  )
}
