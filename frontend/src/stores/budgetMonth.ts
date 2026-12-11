import { defineStore } from 'pinia'
import { ref } from 'vue'
import { api } from '../api/client'
import type { BudgetMonth, PlannedLine } from '../api/types'
import { useBudgetStore } from './budget'
import { useEnvelopesStore } from './envelopes'

// One month's budget, as Cash flow's Budget tab shows it. Planning the current month moves "left
// to spend" and the envelopes' targets, so changes reload those.
export const useBudgetMonthStore = defineStore('budgetMonth', () => {
  const plan = ref<BudgetMonth | null>(null)
  /** The month shown, YYYY-MM. */
  const month = ref<string | null>(null)

  const path = (suffix = '') => `/budget/months/${month.value}${suffix}`

  async function load(value: string): Promise<void> {
    month.value = value
    const result = await api.get<BudgetMonth>(path())
    if (month.value === value) plan.value = result // a later switch wins
  }

  async function afterChange(result: BudgetMonth): Promise<void> {
    plan.value = result
    if (result.timing !== 'current') return
    const envelopes = useEnvelopesStore()
    await Promise.all([useBudgetStore().refresh(), envelopes.envelopes.length ? envelopes.fetchAll() : null])
  }

  async function planLines(lines: PlannedLine[]): Promise<void> {
    await afterChange(await api.put<BudgetMonth>(path('/lines'), { lines }))
  }

  async function copyPrevious(): Promise<void> {
    await afterChange(await api.post<BudgetMonth>(path('/copy-previous'), {}))
  }

  async function useLastSpending(): Promise<void> {
    await afterChange(await api.post<BudgetMonth>(path('/use-last-spending'), {}))
  }

  async function restToEverythingElse(): Promise<void> {
    await afterChange(await api.post<BudgetMonth>(path('/rest-to-everything-else'), {}))
  }

  return { plan, month, load, planLines, copyPrevious, useLastSpending, restToEverythingElse }
})
