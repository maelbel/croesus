import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { api } from '../api/client'
import type {
  Category,
  CategoryTotals,
  Rule,
  RuleCreate,
  RuleMatches,
  RuleTestResult,
  RuleUpdate,
  Transaction,
} from '../api/types'
import { transactionQueryString } from '../lib/cashflow'
import { sampleLabels } from '../lib/rules'
import { useEnvelopesStore } from './envelopes'

// The rule tester's sample labels are picked among this many recent transactions.
const SAMPLE_POOL = 50

// Cash flow categories and the rules that set them. Deleting a category or applying rules changes
// transactions and linked envelopes on the server, so callers reload those afterwards (see
// useCashflowStore.refreshAfterCategorizing).
export const useCategoriesStore = defineStore('categories', () => {
  const categories = ref<Category[]>([])
  const rules = ref<Rule[]>([])
  const loaded = ref(false)
  /** "N matched" per rule id: the transactions each rule is the first match for. */
  const matches = ref(new Map<number, number>())

  const byId = computed(() => new Map(categories.value.map((category) => [category.id, category])))

  async function fetchCategories() {
    categories.value = await api.get<Category[]>('/cashflow/categories')
    loaded.value = true
  }

  async function fetchRules() {
    rules.value = await api.get<Rule[]>('/cashflow/rules')
  }

  async function fetchMatches() {
    const lines = await api.get<RuleMatches[]>('/cashflow/rules/matches')
    matches.value = new Map(lines.map((line) => [line.rule_id, line.matched]))
  }

  /** Each category's net total over the month (any day of it), subcategories on their own. */
  async function fetchTotals(month: string) {
    const result = await api.get<CategoryTotals>(`/cashflow/stats/category-totals?month=${month}`)
    return new Map(result.categories.map((line) => [line.category_id, Number(line.total)]))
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
    await Promise.all([fetchCategories(), fetchRules(), fetchMatches(), useEnvelopesStore().fetchAll()])
  }

  async function createRule(payload: RuleCreate) {
    const created = await api.post<Rule>('/cashflow/rules', payload)
    rules.value = [...rules.value, created]
    await fetchMatches()
    return created
  }

  async function updateRule(id: number, payload: RuleUpdate) {
    const updated = await api.patch<Rule>(`/cashflow/rules/${id}`, payload)
    rules.value = rules.value.map((rule) => (rule.id === id ? updated : rule))
    await fetchMatches()
    return updated
  }

  async function deleteRule(id: number) {
    await api.delete(`/cashflow/rules/${id}`)
    rules.value = rules.value.filter((rule) => rule.id !== id)
    await fetchMatches()
  }

  /** Move a rule one place up (-1) or down (+1); the first matching rule wins. */
  async function moveRule(id: number, offset: -1 | 1) {
    const ids = rules.value.map((rule) => rule.id)
    const from = ids.indexOf(id)
    const to = from + offset
    if (from < 0 || to < 0 || to >= ids.length) return
    ;[ids[from], ids[to]] = [ids[to], ids[from]]
    rules.value = await api.put<Rule[]>('/cashflow/rules/order', { rule_ids: ids })
    await fetchMatches()
  }

  /** A few recent bank labels to try in the rule tester, uncategorized ones first. */
  async function fetchSampleLabels() {
    return sampleLabels(await api.get<Transaction[]>(`/cashflow/transactions${transactionQueryString({ limit: SAMPLE_POOL })}`))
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
    const { changed } = await api.post<{ changed: number }>('/cashflow/rules/apply', {})
    await fetchMatches()
    return changed
  }

  return {
    categories,
    rules,
    loaded,
    matches,
    byId,
    fetchCategories,
    fetchRules,
    fetchMatches,
    fetchTotals,
    createCategory,
    renameCategory,
    deleteCategory,
    createRule,
    updateRule,
    deleteRule,
    moveRule,
    fetchSampleLabels,
    testLabel,
    previewRule,
    applyRules,
  }
})
