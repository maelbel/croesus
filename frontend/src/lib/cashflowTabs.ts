import type { LocationQuery, RouteLocationRaw } from 'vue-router'

// Cash flow's sections, in the design's order: each one is its own route (/cashflow/<tab>), so a
// link (from Pulse, the Dashboard, the Assistant) can open it and the back button returns to it.
// The Inbox isn't in the design: it stays, last, until the transaction detail panel (#117) takes
// over its job.
export const CASHFLOW_TABS = ['transactions', 'upcoming', 'payees', 'categories', 'imports', 'inbox'] as const
export type CashflowTab = (typeof CASHFLOW_TABS)[number]

/** Each tab's name, also the page title while it's open. */
export const CASHFLOW_TAB_LABELS: Record<CashflowTab, string> = {
  transactions: 'cashflow.tabTransactions',
  upcoming: 'upcoming.tab',
  payees: 'payees.tab',
  categories: 'categories.tab',
  imports: 'cashflow.tabImports',
  inbox: 'inbox.tab',
}

export const cashflowRouteName = (tab: CashflowTab) => `cashflow-${tab}`

export function isCashflowTab(value: unknown): value is CashflowTab {
  return (CASHFLOW_TABS as readonly unknown[]).includes(value)
}

/** A link to one tab, with its own query (e.g. the Inbox's `transaction` and `category`). */
export function cashflowTab(tab: CashflowTab, query?: Record<string, string>): RouteLocationRaw {
  return query ? { name: cashflowRouteName(tab), query } : { name: cashflowRouteName(tab) }
}

/** Where `/cashflow` itself goes: the tab an older `?tab=` link names (keeping its other
 * parameters), else Transactions. */
export function cashflowLanding(query: LocationQuery): RouteLocationRaw {
  const { tab, ...rest } = query
  return { name: cashflowRouteName(isCashflowTab(tab) ? tab : 'transactions'), query: rest }
}
