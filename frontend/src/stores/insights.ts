import { defineStore } from 'pinia'
import { ref } from 'vue'
import { api } from '../api/client'
import type { Insights } from '../api/types'

// Insights' own figures (GET /insights): contributions vs performance and the tax-wrapper
// ceilings. The rest of the page reuses the stores of the apps that own the figures.
export const useInsightsStore = defineStore('insights', () => {
  const insights = ref<Insights | null>(null)
  const loading = ref(false)

  async function fetch() {
    loading.value = true
    try {
      insights.value = await api.get<Insights>('/insights')
    } finally {
      loading.value = false
    }
  }

  return { insights, loading, fetch }
})
