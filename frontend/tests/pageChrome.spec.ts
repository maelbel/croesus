import { beforeEach, describe, expect, it } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import type { Component } from 'vue'
import { resetPageChromeOnPageChange } from '../src/lib/pageChrome'
import { usePageActionStore } from '../src/stores/pageActions'
import { usePageTitleStore } from '../src/stores/pageTitle'

// Stand-ins for lazy-loaded pages: like the real routes, /accounts and /accounts/:id each have
// their own loader, both resolving to the same page.
const AccountsPage: Component = { name: 'AccountsPage', render: () => null }
const PulsePage: Component = { name: 'PulsePage', render: () => null }

function testRouter() {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', name: 'pulse', component: () => Promise.resolve(PulsePage) },
      { path: '/accounts', name: 'accounts', component: () => Promise.resolve(AccountsPage) },
      { path: '/accounts/:id', name: 'account', component: () => Promise.resolve(AccountsPage), props: true },
    ],
  })
  resetPageChromeOnPageChange(router)
  return router
}

// What a page's setup does through usePageAction/usePageTitle.
function setAccountsChrome() {
  usePageActionStore().setPrimaryAction('Add account', () => undefined)
  usePageActionStore().setSecondaryAction('Secondary', () => undefined)
  usePageTitleStore().setTitle('kicker', 'Accounts', null)
}

describe('page chrome reset on navigation', () => {
  beforeEach(() => setActivePinia(createPinia()))

  it('keeps the action and title when a newly created account is selected (/accounts → /accounts/:id)', async () => {
    const router = testRouter()
    await router.push('/accounts')
    setAccountsChrome()

    await router.replace({ name: 'account', params: { id: '42' } })

    expect(usePageActionStore().label).toBe('Add account')
    expect(usePageActionStore().secondaryLabel).toBe('Secondary')
    expect(usePageTitleStore()).toMatchObject({ title: 'Accounts' })
  })

  it('keeps them when another account is selected (/accounts/1 → /accounts/2)', async () => {
    const router = testRouter()
    await router.push('/accounts/1')
    setAccountsChrome()

    await router.replace('/accounts/2')

    expect(usePageActionStore().label).toBe('Add account')
  })

  it('clears them when the page changes', async () => {
    const router = testRouter()
    await router.push('/accounts/1')
    setAccountsChrome()

    await router.push('/')

    expect(usePageActionStore().label).toBeNull()
    expect(usePageActionStore().secondaryLabel).toBeNull()
    expect(usePageTitleStore()).toMatchObject({ title: null })
  })
})
