import { defineStore } from 'pinia'
import { ref } from 'vue'
import { api } from '../api/client'
import type { DerivedHoldingsApplied, DerivedHoldingsPreview } from '../api/types'
import { useAccountsStore } from './accounts'
import { useAssetsStore } from './assets'
import { useNetWorthStore } from './networth'
import { usePulseStore } from './pulse'
import { useValuationsStore } from './valuations'

// Holdings computed from an account's operations ledger (#188): the review of what they'd be,
// turning it on (which applies that review) and off (which keeps the holdings as they are).
export const useDerivedHoldingsStore = defineStore('derivedHoldings', () => {
  const preview = ref<DerivedHoldingsPreview | null>(null)
  const loading = ref(false)
  const busy = ref(false)

  const base = (account: number) => `/accounts/${account}/derived-holdings`

  /** The account's holdings changed: so did its value, net worth and Pulse. */
  async function refreshHoldings() {
    await Promise.all([
      useAssetsStore().fetchAll(),
      useValuationsStore().fetchAll(),
      useNetWorthStore().fetchAll(),
      usePulseStore().refresh(),
    ])
  }

  /** What the account's operations give, against its holdings. Saves nothing. */
  async function fetchPreview(account: number) {
    preview.value = null
    loading.value = true
    try {
      preview.value = await api.get<DerivedHoldingsPreview>(base(account))
    } finally {
      loading.value = false
    }
  }

  /** Turn it on: the holdings become what the review showed. */
  async function enable(account: number): Promise<DerivedHoldingsApplied> {
    busy.value = true
    try {
      const result = await api.post<DerivedHoldingsApplied>(base(account), {})
      await Promise.all([useAccountsStore().fetchAll(), refreshHoldings()])
      preview.value = null
      return result
    } finally {
      busy.value = false
    }
  }

  /** Turn it off: the holdings stay, and can be edited by hand again. */
  async function disable(account: number) {
    busy.value = true
    try {
      await api.delete(base(account))
      await useAccountsStore().fetchAll()
    } finally {
      busy.value = false
    }
  }

  return { preview, loading, busy, fetchPreview, enable, disable, refreshHoldings }
})
