import { defineStore } from 'pinia'
import { computed } from 'vue'
import { createCrudStore } from '../composables/useCrudStore'
import { api } from '../api/client'
import { inScope, isMine } from '../lib/sharing'
import { useScopeStore } from './scope'
import type { Liability, LiabilityBalance, LiabilityCreate, LiabilityUpdate } from '../api/types'

export const useLiabilitiesStore = defineStore('liabilities', () => {
  // Everything you can read: yours, and what the other members of your household share (#206).
  const { items: allLiabilities, loading, fetchAll, create, update, remove } = createCrudStore<
    Liability,
    LiabilityCreate,
    LiabilityUpdate
  >('/liabilities', 'scope=household')
  const scopeStore = useScopeStore()

  /** Yours only, in either scope. */
  const liabilities = computed(() => allLiabilities.value.filter(isMine))
  /** What the Mine / Household switch shows. */
  const visibleLiabilities = computed(() => inScope(allLiabilities.value, scopeStore.household))

  function find(id: number): Liability | undefined {
    return allLiabilities.value.find((l) => l.id === id)
  }

  /** The loan's balance over time, newest first (typed by hand, or derived from repayments). */
  function fetchBalances(liabilityId: number) {
    return api.get<LiabilityBalance[]>(`/liabilities/${liabilityId}/balances`)
  }

  // A balance sets the loan's remaining amount, so the list is reloaded; net worth reloads itself
  // on these two actions (see stores/networth.ts).
  async function addBalance(liabilityId: number, date: string, amount: string) {
    await api.post<LiabilityBalance>(`/liabilities/${liabilityId}/balances`, { date, amount })
    await fetchAll()
  }

  async function deleteBalance(liabilityId: number, balanceId: number) {
    await api.delete(`/liabilities/${liabilityId}/balances/${balanceId}`)
    await fetchAll()
  }

  return { allLiabilities, liabilities, visibleLiabilities, find, loading, fetchAll, create, update, remove, fetchBalances, addBalance, deleteBalance }
})
