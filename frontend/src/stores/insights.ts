import { defineStore } from 'pinia'
import { ref } from 'vue'
import { api } from '../api/client'
import type { BenchmarkChoice, BenchmarkComparison, Insights, ProjectionChoices, ProjectionInsight, WrapperKey, WrappersInsight } from '../api/types'

// Insights' own figures (GET /insights): contributions vs performance and the tax-wrapper
// ceilings; and performance vs index (GET /insights/benchmark). The rest of the page reuses the stores of the apps that own the figures.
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

  // Performance vs index, overall or for one account (GET /insights/benchmark).
  const benchmark = ref<BenchmarkComparison | null>(null)
  const benchmarkLoading = ref(false)

  async function fetchBenchmark(accountId: number | null = null) {
    benchmarkLoading.value = true
    try {
      benchmark.value = await api.get<BenchmarkComparison>(`/insights/benchmark${accountId === null ? '' : `?account_id=${accountId}`}`)
    } finally {
      benchmarkLoading.value = false
    }
  }

  /** Saves what to compare with, then reloads the comparison for the same account. */
  async function chooseBenchmark(choice: Partial<BenchmarkChoice> & Pick<BenchmarkChoice, 'kind'>) {
    await api.put<BenchmarkChoice>('/insights/benchmark', choice)
    await fetchBenchmark(benchmark.value?.account_id ?? null)
  }

  /** Whether you're eligible for a LEP, and the wrappers marked "Not for me" (each sent only when given). */
  async function saveWrappers(choices: { lep_eligible?: boolean; hidden?: WrapperKey[] }) {
    const wrappers = await api.put<WrappersInsight>('/insights/wrappers', choices)
    if (insights.value) insights.value = { ...insights.value, wrappers }
  }

  /** The projection's target, saving and return: a field left out is kept, one sent as null goes
   * back to its default. */
  async function saveProjection(choices: Partial<ProjectionChoices>) {
    const projection = await api.put<ProjectionInsight>('/insights/projection', choices)
    if (insights.value) insights.value = { ...insights.value, projection }
  }

  return { insights, loading, fetch, saveWrappers, saveProjection, benchmark, benchmarkLoading, fetchBenchmark, chooseBenchmark }
})
