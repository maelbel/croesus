import { defineStore } from 'pinia'
import { ref } from 'vue'
import { api } from '../api/client'
import type { MonthlyStats, SpendingByCategory } from '../api/types'

/** Months of history the dashboard and Pulse show: six complete ones plus the running one. */
export const STATS_MONTHS = 7

// Monthly income and spending, and a month's spending per category, for Pulse and the dashboard
// widgets. Ledger changes call refresh().
export const useCashflowStatsStore = defineStore('cashflowStats', () => {
  const monthly = ref<MonthlyStats | null>(null)
  /** Keyed by the month's first day (YYYY-MM-01). */
  const byCategory = ref<Record<string, SpendingByCategory>>({})

  async function fetchMonthly() {
    monthly.value = await api.get<MonthlyStats>(`/cashflow/stats/monthly?months=${STATS_MONTHS}`)
  }

  async function fetchByCategory(month: string) {
    const result = await api.get<SpendingByCategory>(`/cashflow/stats/categories?month=${month}`)
    byCategory.value = { ...byCategory.value, [result.month]: result }
    return result
  }

  /** Load the monthly figures once; later reads use refresh(). */
  async function ensureMonthly() {
    if (monthly.value === null) await fetchMonthly()
  }

  /** Reload whatever has been loaded already. */
  async function refresh() {
    await Promise.all([
      ...(monthly.value !== null ? [fetchMonthly()] : []),
      ...Object.keys(byCategory.value).map(fetchByCategory),
    ])
  }

  return { monthly, byCategory, fetchMonthly, fetchByCategory, ensureMonthly, refresh }
})
