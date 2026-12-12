import type { LocationQuery, RouteLocationRaw } from 'vue-router'

// Cash flow's sections, in the design's order: each one is its own route (/cashflow/<tab>), so a
// link (from Pulse, the Dashboard, the Assistant) can open it and the back button returns to it.
export const CASHFLOW_TABS = ['transactions', 'budget', 'upcoming', 'payees', 'categories'] as const
export type CashflowTab = (typeof CASHFLOW_TABS)[number]

/** Each tab's name, also the page title while it's open. */
export const CASHFLOW_TAB_LABELS: Record<CashflowTab, string> = {
  transactions: 'cashflow.tabTransactions',
  budget: 'budget.tab',
  upcoming: 'upcoming.tab',
  payees: 'payees.tab',
  categories: 'categories.tab',
}

export const cashflowRouteName = (tab: CashflowTab) => `cashflow-${tab}`

export function isCashflowTab(value: unknown): value is CashflowTab {
  return (CASHFLOW_TABS as readonly unknown[]).includes(value)
}

/** A link to one tab, with its own query (e.g. Transactions' `filter`, or `transaction` and `category`). */
export function cashflowTab(tab: CashflowTab, query?: Record<string, string>): RouteLocationRaw {
  return query ? { name: cashflowRouteName(tab), query } : { name: cashflowRouteName(tab) }
}

/** Where `/cashflow` itself goes: the tab an older `?tab=` link names (keeping its other
 * parameters), else Transactions. The Inbox was a tab once: its links open Transactions'
 * Uncategorized filter. Imports was one too: its links open the Import page. */
export function cashflowLanding(query: LocationQuery): RouteLocationRaw {
  const { tab, ...rest } = query
  if (tab === 'inbox') return inboxLanding(rest)
  if (tab === 'imports') return { name: 'import', query: rest }
  return { name: cashflowRouteName(isCashflowTab(tab) ? tab : 'transactions'), query: rest }
}

/** Where an Inbox link goes now: Transactions, on the transaction it names, or else filtered to
 * what's uncategorized. */
export function inboxLanding(query: LocationQuery): RouteLocationRaw {
  return {
    name: cashflowRouteName('transactions'),
    query: query.transaction ? query : { ...query, filter: 'uncategorized' },
  }
}
