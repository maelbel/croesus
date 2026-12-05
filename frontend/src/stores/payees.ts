import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { api } from '../api/client'
import type { Payee, PayeeDetail } from '../api/types'

// Payees are built by the server from bank labels; here they're listed, renamed and merged.
export const usePayeesStore = defineStore('payees', () => {
  const payees = ref<Payee[]>([])
  const loaded = ref(false)

  const byId = computed(() => new Map(payees.value.map((payee) => [payee.id, payee])))

  async function fetchAll() {
    payees.value = await api.get<Payee[]>('/cashflow/payees')
    loaded.value = true
  }

  function fetchDetail(id: number) {
    return api.get<PayeeDetail>(`/cashflow/payees/${id}`)
  }

  async function rename(id: number, name: string) {
    await api.patch<Payee>(`/cashflow/payees/${id}`, { name })
    await fetchAll()
  }

  /** Fold `id` into `intoId`; later imports of its label go to `intoId` too. */
  async function merge(id: number, intoId: number) {
    const kept = await api.post<Payee>(`/cashflow/payees/${id}/merge`, { into_payee_id: intoId })
    await fetchAll()
    return kept
  }

  async function remove(id: number) {
    await api.delete(`/cashflow/payees/${id}`)
    await fetchAll()
  }

  return { payees, loaded, byId, fetchAll, fetchDetail, rename, merge, remove }
})
