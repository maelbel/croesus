import { defineStore } from 'pinia'
import { createCrudStore } from '../composables/useCrudStore'
import { api } from '../api/client'
import type { Liability, LiabilityBalance, LiabilityCreate, LiabilityUpdate } from '../api/types'

export const useLiabilitiesStore = defineStore('liabilities', () => {
  const { items: liabilities, loading, fetchAll, create, update, remove } = createCrudStore<
    Liability,
    LiabilityCreate,
    LiabilityUpdate
  >('/liabilities')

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

  return { liabilities, loading, fetchAll, create, update, remove, fetchBalances, addBalance, deleteBalance }
})
