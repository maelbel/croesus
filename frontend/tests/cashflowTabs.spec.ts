import { beforeEach, describe, expect, it } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter, type RouteRecordRaw } from 'vue-router'
import { defineComponent } from 'vue'
import { CASHFLOW_TABS, cashflowLanding, cashflowTab } from '../src/lib/cashflowTabs'
import { routes } from '../src/router'

// The app's own route table, with every page swapped for an empty one so navigating doesn't load it.
const Empty = defineComponent({ render: () => null })
const stub = (records: RouteRecordRaw[]): RouteRecordRaw[] =>
  records.map((record) => ({
    ...record,
    ...('component' in record && record.component ? { component: Empty } : {}),
    ...(record.children ? { children: stub(record.children) } : {}),
  }) as RouteRecordRaw)

function testRouter() {
  return createRouter({ history: createMemoryHistory(), routes: stub(routes) })
}

beforeEach(() => setActivePinia(createPinia()))

describe('Cash flow tabs', () => {
  it('open each /cashflow/<tab> on that tab, titled with its name', async () => {
    const router = testRouter()
    for (const tab of CASHFLOW_TABS) {
      await router.push(`/cashflow/${tab}`)
      expect(router.currentRoute.value.name).toBe(`cashflow-${tab}`)
    }
    expect(router.currentRoute.value.meta.title).toBe('cashflow.tabImports')
    await router.push('/cashflow/transactions')
    expect(router.currentRoute.value.meta).toMatchObject({ kicker: 'router.cashflow.kicker', title: 'router.cashflow.title' })
  })

  it('land /cashflow on Transactions, and an unknown tab too', async () => {
    const router = testRouter()
    await router.push('/cashflow')
    expect(router.currentRoute.value.fullPath).toBe('/cashflow/transactions')
    await router.push('/cashflow/nope')
    expect(router.currentRoute.value.fullPath).toBe('/cashflow/transactions')
  })

  it('send an older ?tab= link to its tab, keeping the rest of its query', async () => {
    const router = testRouter()
    await router.push('/cashflow?tab=upcoming&account=2')
    expect(router.currentRoute.value.name).toBe('cashflow-upcoming')
    expect(router.currentRoute.value.query).toEqual({ account: '2' })
    expect(cashflowLanding({ tab: 'bogus' })).toEqual({ name: 'cashflow-transactions', query: {} })
  })

  it('open an Inbox link (it was a tab) on Transactions: its transaction, or what is uncategorized', async () => {
    const router = testRouter()
    for (const old of ['/cashflow/inbox?transaction=7&category=3', '/cashflow?tab=inbox&transaction=7&category=3']) {
      await router.push(old)
      expect(router.currentRoute.value.name).toBe('cashflow-transactions')
      expect(router.currentRoute.value.query).toEqual({ transaction: '7', category: '3' })
    }
    for (const old of ['/cashflow/inbox', '/cashflow?tab=inbox']) {
      await router.push('/cashflow/upcoming')
      await router.push(old)
      expect(router.currentRoute.value.fullPath).toBe('/cashflow/transactions?filter=uncategorized')
    }
  })

  it('leave a payee’s own page where it was', async () => {
    const router = testRouter()
    await router.push('/cashflow/payees/12')
    expect(router.currentRoute.value.name).toBe('payee')
    expect(router.currentRoute.value.params.id).toBe('12')
  })

  it('link to a tab by name, with its own query', () => {
    expect(cashflowTab('upcoming')).toEqual({ name: 'cashflow-upcoming' })
    expect(cashflowTab('transactions', { transaction: '7' })).toEqual({ name: 'cashflow-transactions', query: { transaction: '7' } })
  })
})
