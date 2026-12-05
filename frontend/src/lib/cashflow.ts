import { CASH_ACCOUNT_TYPES, type Account, type AccountType, type TransactionQuery } from '../api/types'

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
  const text = params.toString()
  return text ? `?${text}` : ''
}

/** Money in and out over a list of transactions, as numbers (amounts arrive as strings). */
export function totals(transactions: { amount: string }[]): { inflow: number; outflow: number; net: number } {
  let inflow = 0
  let outflow = 0
  for (const transaction of transactions) {
    const amount = Number(transaction.amount)
    if (amount >= 0) inflow += amount
    else outflow += amount
  }
  return { inflow, outflow, net: inflow + outflow }
}
