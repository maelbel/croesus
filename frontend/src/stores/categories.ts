import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { api } from '../api/client'
import type { Category, Rule, RuleCreate, RuleTestResult, RuleUpdate } from '../api/types'
import { useEnvelopesStore } from './envelopes'

// Cash flow categories and the rules that set them. Deleting a category or applying rules changes
// transactions and linked envelopes on the server, so callers reload those afterwards (see
// useCashflowStore.refreshAfterCategorizing).
export const useCategoriesStore = defineStore('categories', () => {
  const categories = ref<Category[]>([])
  const rules = ref<Rule[]>([])
  const loaded = ref(false)

  const byId = computed(() => new Map(categories.value.map((category) => [category.id, category])))

  async function fetchCategories() {
    categories.value = await api.get<Category[]>('/cashflow/categories')
    loaded.value = true
  }

  async function fetchRules() {
    rules.value = await api.get<Rule[]>('/cashflow/rules')
  }

  async function createCategory(name: string, parentId: number | null) {
    const created = await api.post<Category>('/cashflow/categories', { name, parent_id: parentId })
    await fetchCategories()
    return created
  }

  async function renameCategory(id: number, name: string) {
    await api.patch<Category>(`/cashflow/categories/${id}`, { name })
    await fetchCategories()
  }

  async function deleteCategory(id: number) {
    await api.delete(`/cashflow/categories/${id}`)
    await Promise.all([fetchCategories(), fetchRules(), useEnvelopesStore().fetchAll()])
  }

  async function createRule(payload: RuleCreate) {
    const created = await api.post<Rule>('/cashflow/rules', payload)
    rules.value = [...rules.value, created]
    return created
  }

  async function updateRule(id: number, payload: RuleUpdate) {
    const updated = await api.patch<Rule>(`/cashflow/rules/${id}`, payload)
    rules.value = rules.value.map((rule) => (rule.id === id ? updated : rule))
    return updated
  }

  async function deleteRule(id: number) {
    await api.delete(`/cashflow/rules/${id}`)
    rules.value = rules.value.filter((rule) => rule.id !== id)
  }

  /** Move a rule one place up (-1) or down (+1); the first matching rule wins. */
  async function moveRule(id: number, offset: -1 | 1) {
    const ids = rules.value.map((rule) => rule.id)
    const from = ids.indexOf(id)
    const to = from + offset
    if (from < 0 || to < 0 || to >= ids.length) return
    ;[ids[from], ids[to]] = [ids[to], ids[from]]
    rules.value = await api.put<Rule[]>('/cashflow/rules/order', { rule_ids: ids })
  }

  function testLabel(label: string, amount?: string | null, accountId?: number | null) {
    return api.post<RuleTestResult>('/cashflow/rules/test', {
      label,
      amount: amount || null,
      account_id: accountId ?? null,
    })
  }

  /** How many past transactions `rule` would sort if it were created now (added last) and the
   * rules applied, leaving out the transaction it's made from. Nothing is saved. */
  async function previewRule(rule: RuleCreate, excludeTransactionId?: number) {
    const result = await api.post<{ changed: number }>('/cashflow/rules/preview', {
      ...rule,
      exclude_transaction_id: excludeTransactionId ?? null,
    })
    return result.changed
  }

  /** Apply the rules to every past transaction (manual categories are never changed). */
  async function applyRules() {
    return (await api.post<{ changed: number }>('/cashflow/rules/apply', {})).changed
  }

  return {
    categories,
    rules,
    loaded,
    byId,
    fetchCategories,
    fetchRules,
    createCategory,
    renameCategory,
    deleteCategory,
    createRule,
    updateRule,
    deleteRule,
    moveRule,
    testLabel,
    previewRule,
    applyRules,
  }
})
