import { defineStore } from 'pinia'
import { ref } from 'vue'
import { api } from '../api/client'
import type { BudgetSettings, LeftToSpend } from '../api/types'

// "Left to spend" and the budget setting it uses. Spending, bills and envelopes all move it, so
// stores that change those call refresh().
export const useBudgetStore = defineStore('budget', () => {
  const leftToSpend = ref<LeftToSpend | null>(null)
  const settings = ref<BudgetSettings | null>(null)

  async function fetchLeftToSpend() {
    leftToSpend.value = await api.get<LeftToSpend>('/budget/left-to-spend')
  }

  async function fetchSettings() {
    settings.value = await api.get<BudgetSettings>('/budget/settings')
  }

  /** Reload "left to spend" if it's been loaded; nothing is fetched otherwise. */
  async function refresh() {
    if (leftToSpend.value !== null) await fetchLeftToSpend()
  }

  /** Set (or clear, with null) the monthly budget for spending outside the envelopes. */
  async function saveEverythingElse(amount: string | null) {
    settings.value = await api.put<BudgetSettings>('/budget/settings', { everything_else_monthly: amount })
    await refresh()
  }

  return { leftToSpend, settings, fetchLeftToSpend, fetchSettings, refresh, saveEverythingElse }
})
