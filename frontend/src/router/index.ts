import { createRouter, createWebHistory, type RouteRecordRaw, type RouteRecordSingleView } from 'vue-router'
import { useAppsStore } from '../stores/apps'
import {
  CASHFLOW_TAB_LABELS,
  CASHFLOW_TABS,
  cashflowLanding,
  cashflowRouteName,
  inboxLanding,
  type CashflowTab,
} from '../lib/cashflowTabs'
import { resetPageChromeOnPageChange } from '../lib/pageChrome'

const CASHFLOW_TAB_PAGES: Record<CashflowTab, RouteRecordSingleView['component']> = {
  transactions: () => import('../components/cashflow/tabs/TransactionsTab.vue'),
  budget: () => import('../components/cashflow/tabs/BudgetTab.vue'),
  upcoming: () => import('../components/cashflow/tabs/UpcomingTab.vue'),
  payees: () => import('../components/cashflow/tabs/PayeesTab.vue'),
  categories: () => import('../components/cashflow/tabs/CategoriesTab.vue'),
  imports: () => import('../components/cashflow/tabs/ImportsTab.vue'),
}

export const routes: RouteRecordRaw[] = [
  {
    path: '/',
    name: 'pulse',
    component: () => import('../pages/PulsePage.vue'),
    meta: { kicker: 'router.pulse.kicker', title: 'router.pulse.title' },
  },
  {
    path: '/dashboard',
    name: 'dashboard',
    component: () => import('../pages/DashboardPage.vue'),
    meta: { kicker: 'router.dashboard.kicker', title: 'router.dashboard.title' },
  },
  {
    path: '/accounts',
    name: 'accounts',
    component: () => import('../pages/AccountsPage.vue'),
    meta: { kicker: 'router.accounts.kicker', title: 'router.accounts.title' },
  },
  {
    // One account: the same page, with that account's details beside the list (links from Pulse,
    // the Dashboard and the Assistant land here).
    path: '/accounts/:id',
    name: 'account',
    component: () => import('../pages/AccountsPage.vue'),
    props: true,
    meta: { kicker: 'router.accounts.kicker', title: 'router.accounts.title' },
  },
  {
    // An investment account's "Import positions": a broker's positions file, in steps. The page
    // draws its own heading, like the bank import.
    path: '/accounts/:id/import-positions',
    name: 'account-import-positions',
    component: () => import('../pages/PositionImportPage.vue'),
    props: true,
  },
  {
    // An investment account's "Import operations": a broker's history file, in steps (#188).
    path: '/accounts/:id/import-operations',
    name: 'account-import-operations',
    component: () => import('../pages/OperationImportPage.vue'),
    props: true,
  },
  {
    // Each section is its own route; /cashflow (and an older ?tab= link) lands on one of them.
    path: '/cashflow',
    component: () => import('../pages/CashflowPage.vue'),
    redirect: (to) => cashflowLanding(to.query),
    children: [
      ...CASHFLOW_TABS.map((tab) => ({
        path: tab,
        name: cashflowRouteName(tab),
        component: CASHFLOW_TAB_PAGES[tab],
        // Transactions keeps the app's name for Cash flow; the other sections are titled with their own.
        meta: {
          kicker: 'router.cashflow.kicker',
          title: tab === 'transactions' ? 'router.cashflow.title' : CASHFLOW_TAB_LABELS[tab],
        },
      })),
      // The Inbox was a tab: its links still work.
      { path: 'inbox', redirect: (to) => inboxLanding(to.query) },
      { path: ':unknown(.*)*', redirect: { name: cashflowRouteName('transactions') } },
    ],
  },
  {
    // Importing a bank file, in steps (File chosen, Columns, Review, Saved). The page draws its own
    // heading, at the design's narrower 1120px. ?account=… preselects the account.
    path: '/cashflow/import',
    name: 'import',
    component: () => import('../pages/ImportPage.vue'),
    meta: { title: 'importFlow.fileHeading', bare: true, narrow: true },
  },
  {
    // A payee's own page is now its details in the Payees tab: links to it keep working.
    path: '/cashflow/payees/:id',
    name: 'payee',
    redirect: (to) => ({ name: cashflowRouteName('payees'), query: { payee: String(to.params.id) } }),
  },
  {
    path: '/liabilities',
    name: 'liabilities',
    component: () => import('../pages/LiabilitiesPage.vue'),
    meta: { kicker: 'router.liabilities.kicker', title: 'router.liabilities.title' },
  },
  {
    // One loan: the same page, with that loan's details beside the list.
    path: '/liabilities/:id',
    name: 'liability',
    component: () => import('../pages/LiabilitiesPage.vue'),
    props: true,
    meta: { kicker: 'router.liabilities.kicker', title: 'router.liabilities.title' },
  },
  {
    path: '/envelopes',
    name: 'envelopes',
    component: () => import('../pages/EnvelopesPage.vue'),
    meta: { kicker: 'router.envelopes.kicker', title: 'router.envelopes.title' },
  },
  {
    // One envelope: the same page, with that envelope's details beside the list.
    path: '/envelopes/:id',
    name: 'envelope',
    component: () => import('../pages/EnvelopesPage.vue'),
    props: true,
    meta: { kicker: 'router.envelopes.kicker', title: 'router.envelopes.title' },
  },
  {
    path: '/insights',
    name: 'insights',
    component: () => import('../pages/InsightsPage.vue'),
    meta: { kicker: 'router.insights.kicker', title: 'router.insights.title' },
  },
  {
    path: '/assistant',
    name: 'assistant',
    component: () => import('../pages/AssistantPage.vue'),
    // The page carries its own heading, in its left column (as designed): no shell header.
    meta: { title: 'router.assistant.title', bare: true },
  },
  {
    path: '/settings',
    name: 'settings',
    component: () => import('../pages/SettingsPage.vue'),
    // Every other page uses the app's full-width shell (see App.vue), but settings' own
    // content is a fixed nav + form column that was never designed to stretch — centering it
    // in a capped-width column reads as intentional instead of leaving it stranded at the
    // left edge of a much wider shell.
    meta: { kicker: 'router.settings.kicker', title: 'router.settings.title', narrow: true },
  },
]

const router = createRouter({ history: createWebHistory(), routes })

router.beforeEach((to) => {
  // A hidden app's pages aren't reachable, even by URL — its data is kept for when it's back on.
  // (Apps load after the first navigation; App.vue redirects then if needed.)
  if (useAppsStore().isPathHidden(to.path)) return { name: 'pulse' }
})
resetPageChromeOnPageChange(router)

export default router
