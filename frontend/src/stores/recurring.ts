import { defineStore } from 'pinia'
import { ref } from 'vue'
import { api } from '../api/client'
import type { Recurring, RecurringUpdate, Subscriptions, Upcoming } from '../api/types'
import { useBudgetStore } from './budget'
import { usePulseStore } from './pulse'

// Recurring payments: suggested by the server from the ledger, confirmed or dismissed here. Only
// confirmed ones count in upcoming bills and "left to spend", so each change reloads those.
export const useRecurringStore = defineStore('recurring', () => {
  const items = ref<Recurring[]>([])
  const subscriptions = ref<Subscriptions | null>(null)
  const upcoming = ref<Record<number, Upcoming>>({})
  const loaded = ref(false)

  async function fetchAll() {
    const [list, subs] = await Promise.all([
      api.get<Recurring[]>('/cashflow/recurring'),
      api.get<Subscriptions>('/cashflow/recurring/subscriptions'),
    ])
    items.value = list
    subscriptions.value = subs
    loaded.value = true
  }

  async function fetchUpcoming(accountId: number) {
    const result = await api.get<Upcoming>(`/cashflow/upcoming?account_id=${accountId}`)
    upcoming.value = { ...upcoming.value, [accountId]: result }
    return result
  }

  /** Reload whatever has been loaded already; nothing is fetched for a view never opened. */
  async function refresh() {
    if (!loaded.value) return
    await Promise.all([fetchAll(), ...Object.keys(upcoming.value).map((id) => fetchUpcoming(Number(id)))])
  }

  async function afterChange() {
    await Promise.all([refresh(), useBudgetStore().refresh(), usePulseStore().refresh()])
  }

  /** Look through the ledger again; returns the new suggestions. */
  async function detect() {
    const found = await api.post<Recurring[]>('/cashflow/recurring/detect', {})
    await afterChange()
    return found
  }

  async function confirm(id: number) {
    await api.post<Recurring>(`/cashflow/recurring/${id}/confirm`, {})
    await afterChange()
  }

  /** Not recurring: never suggested again. */
  async function dismiss(id: number) {
    await api.post<Recurring>(`/cashflow/recurring/${id}/dismiss`, {})
    await afterChange()
  }

  async function update(id: number, payload: RecurringUpdate) {
    await api.patch<Recurring>(`/cashflow/recurring/${id}`, payload)
    await afterChange()
  }

  async function remove(id: number) {
    await api.delete(`/cashflow/recurring/${id}`)
    await afterChange()
  }

  return {
    items,
    subscriptions,
    upcoming,
    loaded,
    fetchAll,
    fetchUpcoming,
    refresh,
    detect,
    confirm,
    dismiss,
    update,
    remove,
  }
})
