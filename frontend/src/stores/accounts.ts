import { defineStore } from 'pinia'
import { computed } from 'vue'
import { createCrudStore } from '../composables/useCrudStore'
import { inScope, isMine } from '../lib/sharing'
import { useScopeStore } from './scope'
import type { Account, AccountCreate, AccountUpdate } from '../api/types'

export const useAccountsStore = defineStore('accounts', () => {
  // Everything you can read: yours, and what the other members of your household share (#206).
  const { items: allAccounts, loading, fetchAll, create, update, remove } = createCrudStore<
    Account,
    AccountCreate,
    AccountUpdate
  >('/accounts', 'scope=household')
  const scopeStore = useScopeStore()

  /** Yours only, in either scope: what pickers and forms offer, since only your own accounts can
   * be written to. */
  const accounts = computed(() => allAccounts.value.filter(isMine))
  /** What the Mine / Household switch shows. */
  const visibleAccounts = computed(() => inScope(allAccounts.value, scopeStore.household))

  /** Any account you can read, yours or shared with you, as a link to it opens in either scope. */
  function find(id: number): Account | undefined {
    return allAccounts.value.find((a) => a.id === id)
  }

  return { allAccounts, accounts, visibleAccounts, find, loading, fetchAll, create, update, remove }
})
