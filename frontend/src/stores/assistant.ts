import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { api } from '../api/client'
import type {
  AssistantActivity,
  AssistantCategorySuggestion,
  AssistantConversation,
  AssistantConversationDetail,
  AssistantMessage,
  AssistantPayeeSuggestion,
  AssistantProposalKind,
  AssistantRecap,
  AssistantSettings,
  AssistantSettingsUpdate,
} from '../api/types'
import { useAppsStore } from './apps'

export const ASSISTANT_APP_ID = 'assistant'

export interface ConnectionTestResult {
  ok: boolean
  error: string | null
  /** How long the provider took to answer, measured here. */
  elapsedMs: number
}

// The optional Assistant: its settings, conversations, the proposals it makes for other apps, and
// its activity. While the app is off, the server refuses every call, so nothing here is loaded.
export const useAssistantStore = defineStore('assistant', () => {
  const appsStore = useAppsStore()

  const settings = ref<AssistantSettings | null>(null)
  const conversations = ref<AssistantConversation[]>([])
  const current = ref<AssistantConversationDetail | null>(null)
  const activity = ref<AssistantActivity[]>([])
  const confirmedThisMonth = ref<number | null>(null)
  /** Keyed by transaction id. */
  const categorySuggestions = ref<Record<number, AssistantCategorySuggestion>>({})
  const payeeSuggestions = ref<AssistantPayeeSuggestion[]>([])

  const enabled = computed(() => appsStore.apps.some((app) => app.id === ASSISTANT_APP_ID && app.enabled))
  /** On, with a provider saved: it can answer. */
  const ready = computed(() => enabled.value && settings.value?.configured === true)
  const suggestsCategories = computed(
    () => ready.value && !!settings.value?.reads.transactions && !!settings.value?.extras.category_suggestions,
  )
  const cleansPayees = computed(
    () => ready.value && !!settings.value?.reads.transactions && !!settings.value?.extras.payee_cleanup,
  )

  async function fetchSettings() {
    settings.value = await api.get<AssistantSettings>('/assistant/settings')
  }

  /** Load the settings once, if the app is on. */
  async function ensureSettings() {
    if (enabled.value && settings.value === null) await fetchSettings()
  }

  async function saveSettings(update: AssistantSettingsUpdate) {
    settings.value = await api.put<AssistantSettings>('/assistant/settings', update)
  }

  /** Save some switches, keeping the provider as it is. */
  async function saveSwitches(change: { reads?: AssistantSettings['reads']; extras?: AssistantSettings['extras'] }) {
    const current = settings.value
    if (current === null) return
    await saveSettings({
      provider: current.provider,
      model: current.model,
      base_url: current.base_url,
      api_key: null,
      reads: change.reads ?? current.reads,
      extras: change.extras ?? current.extras,
      // Already acknowledged when this provider was saved.
      acknowledged_outbound: current.is_cloud,
    })
  }

  async function testConnection(update: AssistantSettingsUpdate): Promise<ConnectionTestResult> {
    const started = performance.now()
    const result = await api.post<{ ok: boolean; error: string | null }>('/assistant/settings/test', update)
    return { ...result, elapsedMs: performance.now() - started }
  }

  async function fetchConversations() {
    conversations.value = await api.get<AssistantConversation[]>('/assistant/conversations')
  }

  async function open(id: number) {
    current.value = await api.get<AssistantConversationDetail>(`/assistant/conversations/${id}`)
  }

  function startNew() {
    current.value = null
  }

  /** Ask in the open conversation, or start one with this question. */
  async function ask(message: string) {
    if (current.value === null) {
      current.value = await api.post<AssistantConversationDetail>('/assistant/conversations', { message })
    } else {
      const id = current.value.id
      await api.post<AssistantMessage>(`/assistant/conversations/${id}/messages`, { message })
      await open(id)
    }
    await fetchConversations()
  }

  async function remove(id: number) {
    await api.delete(`/assistant/conversations/${id}`)
    if (current.value?.id === id) current.value = null
    await fetchConversations()
  }

  async function fetchActivity() {
    const [entries, summary] = await Promise.all([
      api.get<AssistantActivity[]>('/assistant/activity?limit=100'),
      api.get<{ proposals_confirmed_this_month: number }>('/assistant/activity/summary'),
    ])
    activity.value = entries
    confirmedThisMonth.value = summary.proposals_confirmed_this_month
  }

  async function fetchConfirmedThisMonth() {
    const summary = await api.get<{ proposals_confirmed_this_month: number }>('/assistant/activity/summary')
    confirmedThisMonth.value = summary.proposals_confirmed_this_month
  }

  /** Report proposals the user accepted, for the activity log. Never blocks what they did. */
  async function confirmed(kind: AssistantProposalKind, count = 1) {
    try {
      await api.post('/assistant/proposals/confirmed', { kind, count })
      if (confirmedThisMonth.value !== null) confirmedThisMonth.value += count
    } catch {
      // The count is informational: a failure here must not undo or block the user's change.
    }
  }

  /** Ask for categories for these transactions, or the newest uncategorized ones. */
  async function suggestCategories(transactionIds?: number[]) {
    const suggestions = await api.post<AssistantCategorySuggestion[]>('/assistant/suggestions/categories', {
      transaction_ids: transactionIds ?? null,
    })
    categorySuggestions.value = {
      ...categorySuggestions.value,
      ...Object.fromEntries(suggestions.map((s) => [s.transaction_id, s])),
    }
    return suggestions
  }

  /** A proposal opened from an answer ("Review in Cash flow"), unless one is there already. */
  function proposeCategory(transactionId: number, categoryId: number) {
    if (categorySuggestions.value[transactionId]) return
    categorySuggestions.value = {
      ...categorySuggestions.value,
      [transactionId]: { transaction_id: transactionId, category_id: categoryId, rule_contains: null },
    }
  }

  function forgetCategorySuggestion(transactionId: number) {
    const rest = { ...categorySuggestions.value }
    delete rest[transactionId]
    categorySuggestions.value = rest
  }

  async function suggestPayeeNames() {
    payeeSuggestions.value = await api.post<AssistantPayeeSuggestion[]>('/assistant/suggestions/payees', {})
    return payeeSuggestions.value
  }

  function forgetPayeeSuggestion(payeeId: number) {
    payeeSuggestions.value = payeeSuggestions.value.filter((s) => s.payee_id !== payeeId)
  }

  /** After an import: ask for what the user switched on, quietly (a provider down mustn't spoil the import). */
  async function afterImport() {
    await ensureSettings().catch(() => undefined)
    await Promise.allSettled([
      ...(suggestsCategories.value ? [suggestCategories()] : []),
      ...(cleansPayees.value ? [suggestPayeeNames()] : []),
    ])
  }

  async function fetchRecap(month: string): Promise<AssistantRecap | null> {
    try {
      return await api.get<AssistantRecap>(`/assistant/recap?month=${month}`)
    } catch (error) {
      if ((error as { status?: number }).status === 404) return null
      throw error
    }
  }

  async function writeRecap(month: string, language: string) {
    return api.post<AssistantRecap>('/assistant/recap', { month, language })
  }

  return {
    settings,
    conversations,
    current,
    activity,
    confirmedThisMonth,
    categorySuggestions,
    payeeSuggestions,
    enabled,
    ready,
    suggestsCategories,
    cleansPayees,
    fetchSettings,
    ensureSettings,
    saveSettings,
    saveSwitches,
    testConnection,
    fetchConversations,
    open,
    startNew,
    ask,
    remove,
    fetchActivity,
    fetchConfirmedThisMonth,
    confirmed,
    suggestCategories,
    proposeCategory,
    forgetCategorySuggestion,
    suggestPayeeNames,
    forgetPayeeSuggestion,
    afterImport,
    fetchRecap,
    writeRecap,
  }
})
