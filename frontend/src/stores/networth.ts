import { defineStore } from 'pinia'
import { computed, ref, watch } from 'vue'
import { api } from '../api/client'
import { findReferencePoint } from '../lib/trailingWindow'
import type { NetWorth, NetWorthHistoryPoint } from '../api/types'
import { useAccountsStore } from './accounts'
import { useCurrencyStore } from './currency'
import { useFxRatesStore } from './fxRates'
import { useLiabilitiesStore } from './liabilities'
import { useScopeStore } from './scope'
import { useValuationsStore } from './valuations'

/** Net worth = latest valuation per account minus liabilities (see backend's networth.py) — so only
 * mutations on these three stores can actually change it. Envelopes/assets never factor in. */
const NET_WORTH_INPUT_STORES = [useAccountsStore, useLiabilitiesStore, useValuationsStore]
// addBalance/deleteBalance: a loan's balance history sets its remaining amount (and so net worth).
const INVALIDATING_ACTIONS = new Set(['create', 'update', 'remove', 'addBalance', 'deleteBalance'])

export const useNetWorthStore = defineStore('networth', () => {
  const current = ref<NetWorth | null>(null)
  const history = ref<NetWorthHistoryPoint[]>([])
  const loading = ref(false)

  // Self-invalidate on any successful create/update/remove from an input store, instead of
  // requiring every other store to remember to notify this one.
  for (const useInputStore of NET_WORTH_INPUT_STORES) {
    useInputStore().$onAction(({ name, after }) => {
      if (!INVALIDATING_ACTIONS.has(name)) return
      after(() => fetchAll())
    })
  }

  const currencyStore = useCurrencyStore()
  const fxRatesStore = useFxRatesStore()
  const scopeStore = useScopeStore()
  // Mine / Household (#206): the server adds up the members' shared accounts and loans.
  scopeStore.onChange(() => fetchAll())
  // referenceCurrency is a plain ref, not a Pinia action, so it needs watch() rather than the
  // $onAction self-invalidation above.
  watch(
    () => currencyStore.referenceCurrency,
    (currency) => {
      fetchAll()
      fxRatesStore.fetchRates(currency)
    },
  )

  // Only the latest request's figures are kept: flipping Mine / Household quickly mustn't leave
  // the other scope's total on screen.
  let fetchSeq = 0

  async function fetchAll() {
    const seq = ++fetchSeq
    loading.value = true
    try {
      // After a reload, not before it's known whether you're in a household (#215).
      await scopeStore.untilReady()
      if (seq !== fetchSeq) return
      const query = new URLSearchParams({ currency: currencyStore.referenceCurrency, scope: scopeStore.scope })
      const [currentResult, historyResult] = await Promise.all([
        api.get<NetWorth>(`/dashboard/net-worth?${query}`),
        api.get<NetWorthHistoryPoint[]>(`/dashboard/net-worth/history?${query}`),
      ])
      if (seq !== fetchSeq) return
      current.value = currentResult
      history.value = historyResult
    } finally {
      if (seq === fetchSeq) loading.value = false
    }
  }

  /** Change in a history field over the trailing ~30 days, or null if there isn't enough history. */
  function deltaOverDays(field: keyof NetWorthHistoryPoint, days: number): number | null {
    const reference = findReferencePoint(history.value, (p) => p.date, days)
    if (!reference) return null
    const latest = history.value[history.value.length - 1]
    return Number(latest[field]) - Number(reference[field])
  }

  const netWorthDelta30d = computed(() => deltaOverDays('net_worth', 30))
  const assetsDelta30d = computed(() => deltaOverDays('total_assets', 30))
  const liabilitiesDelta30d = computed(() => deltaOverDays('total_liabilities', 30))

  return {
    current,
    history,
    loading,
    fetchAll,
    deltaOverDays,
    netWorthDelta30d,
    assetsDelta30d,
    liabilitiesDelta30d,
  }
})
