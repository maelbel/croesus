import { defineStore } from 'pinia'
import { ref } from 'vue'
import { api } from '../api/client'
import type { CashflowSettings, Pulse } from '../api/types'

// Pulse: what needs attention across the apps. The server computes it from the data on every
// read, so an item goes away by reloading once its cause is fixed; stores that change the data
// behind it call refresh().
export const usePulseStore = defineStore('pulse', () => {
  const pulse = ref<Pulse | null>(null)
  const settings = ref<CashflowSettings | null>(null)
  const loading = ref(false)

  async function fetch() {
    loading.value = true
    try {
      pulse.value = await api.get<Pulse>('/pulse')
    } finally {
      loading.value = false
    }
  }

  /** Reload if it's been loaded; nothing is fetched otherwise. */
  async function refresh() {
    if (pulse.value !== null) await fetch()
  }

  async function fetchSettings() {
    settings.value = await api.get<CashflowSettings>('/cashflow/settings')
  }

  async function saveLowBalanceBuffer(amount: string) {
    settings.value = await api.put<CashflowSettings>('/cashflow/settings', { low_balance_buffer: amount })
    await refresh()
  }

  return { pulse, settings, loading, fetch, refresh, fetchSettings, saveLowBalanceBuffer }
})
