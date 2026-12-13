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
import { importPage } from '../lib/importHub'
import { resetPageChromeOnPageChange } from '../lib/pageChrome'

const CASHFLOW_TAB_PAGES: Record<CashflowTab, RouteRecordSingleView['component']> = {
  transactions: () => import('../components/cashflow/tabs/TransactionsTab.vue'),
  budget: () => import('../components/cashflow/tabs/BudgetTab.vue'),
  upcoming: () => import('../components/cashflow/tabs/UpcomingTab.vue'),
  payees: () => import('../components/cashflow/tabs/PayeesTab.vue'),
  categories: () => import('../components/cashflow/tabs/CategoriesTab.vue'),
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
    // Import (#195): every kind of file, dropped here, then its account and kind; the history of
    // every import and the saved CSV layouts. ?account=… and ?kind=… preselect them.
    path: '/import',
    name: 'import',
    component: () => import('../pages/ImportPage.vue'),
    meta: { kicker: 'importHub.kicker', title: 'importHub.title' },
  },
  {
    // Importing a bank file, in steps (File chosen, Columns, Review, Saved). The page draws its own
    // heading, at the design's narrower 1120px. ?account=… preselects the account. Part of Cash
    // flow: hidden with it (see lib/apps.ts).
    path: '/import/bank',
    name: 'import-bank',
    component: () => import('../pages/BankImportPage.vue'),
    meta: { title: 'importFlow.fileHeading', bare: true, narrow: true },
  },
  {
    // A broker's positions file into an investment account, in the same steps. The page draws its
    // own heading, like the bank import.
    path: '/import/positions/:id',
    name: 'import-positions',
    component: () => import('../pages/PositionImportPage.vue'),
    props: true,
  },
  {
    // A broker's history file into an investment account's operations (#188), in the same steps.
    path: '/import/operations/:id',
    name: 'import-operations',
    component: () => import('../pages/OperationImportPage.vue'),
    props: true,
  },
  {
    // Valuation history from a spreadsheet (#174), into several of your own accounts, in the same
    // steps. Not tied to one account, unlike the imports above.
    path: '/import/spreadsheet',
    name: 'import-spreadsheet',
    component: () => import('../pages/SpreadsheetImportPage.vue'),
  },
  // Where imports used to start: their links still work.
  {
    path: '/accounts/:id/import-positions',
    redirect: (to) => importPage({ account: Number(to.params.id), kind: 'positions' }),
  },
  {
    path: '/accounts/:id/import-operations',
    redirect: (to) => importPage({ account: Number(to.params.id), kind: 'operations' }),
  },
  { path: '/cashflow/import', redirect: (to) => ({ name: 'import', query: { ...to.query, kind: 'bank' } }) },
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
      // The Inbox and Imports were tabs: their links still work.
      { path: 'inbox', redirect: (to) => inboxLanding(to.query) },
      { path: 'imports', redirect: { name: 'import' } },
      { path: ':unknown(.*)*', redirect: { name: cashflowRouteName('transactions') } },
    ],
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
    // An invite link (#204): reachable without a login, outside the app's shell (see App.vue).
    path: '/join',
    name: 'join',
    component: () => import('../pages/JoinPage.vue'),
    meta: { standalone: true },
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
