<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute } from 'vue-router'
import { useToast } from '@nuxt/ui/composables'
import type { Account, Transaction } from '../../api/types'
import { useCashflowStore } from '../../stores/cashflow'
import { useCategoriesStore } from '../../stores/categories'
import { useAssistantStore } from '../../stores/assistant'
import { categoryPath } from '../../lib/categories'
import { errorMessage } from '../../lib/errors'
import { deltaColorClass, formatCurrency, formatDate } from '../../lib/format'
import { nextIndex, suggestRuleText } from '../../lib/inbox'
import CategoryPicker from './CategoryPicker.vue'

// The uncategorized inbox, built to be cleared from the keyboard:
//   ↓ / j, ↑ / k  move   ·   Enter / c  pick a category   ·   x  select for a bulk choice
// "Remember" turns a choice into a rule (label contains …) and applies it, so similar
// transactions leave the inbox at once.
// With the Assistant on, a proposed category shows on the transaction ("Make it a rule?"), from
// "Suggest categories", the suggestions asked for after an import, or an answer's "Review in
// Cash flow" link (?transaction=…&category=…). Accepting one is the user's own choice, as usual.
const props = defineProps<{ accounts: Account[] }>()

const { t, te } = useI18n()
const toast = useToast()
const route = useRoute()
const cashflowStore = useCashflowStore()
const categoriesStore = useCategoriesStore()
const assistant = useAssistantStore()

const items = ref<Transaction[]>([])
const loading = ref(true)
const active = ref(0)
const selected = ref<Set<number>>(new Set())
const picking = ref(false)
const remember = ref(false)
const ruleText = ref('')
const saving = ref(false)
const root = ref<HTMLElement | null>(null)

const accountsById = computed(() => new Map(props.accounts.map((account) => [account.id, account])))
const current = computed(() => items.value[active.value])

async function load() {
  loading.value = true
  try {
    items.value = await cashflowStore.fetchUncategorized()
    active.value = nextIndex(active.value, items.value.length)
    selected.value = new Set([...selected.value].filter((id) => items.value.some((tx) => tx.id === id)))
    ruleText.value = current.value ? suggestRuleText(current.value.label_clean) : ''
  } finally {
    loading.value = false
  }
}

/** The transaction an answer's proposal points at (?transaction=…&category=…), once. */
function openProposal() {
  const transactionId = Number(route.query.transaction)
  const categoryId = Number(route.query.category)
  if (!transactionId) return
  const index = items.value.findIndex((tx) => tx.id === transactionId)
  if (index < 0) return
  active.value = index
  if (categoryId) assistant.proposeCategory(transactionId, categoryId)
  nextTick(() => root.value?.querySelector('[data-active="true"]')?.scrollIntoView({ block: 'nearest' }))
}

onMounted(async () => {
  await Promise.all([load(), assistant.ensureSettings().catch(() => undefined)])
  openProposal()
  root.value?.focus()
})

const suggestion = computed(() => (current.value ? assistant.categorySuggestions[current.value.id] ?? null : null))
const suggestionCategory = computed(() => {
  const category = suggestion.value ? categoriesStore.byId.get(suggestion.value.category_id) : undefined
  return category ? categoryPath(category, categoriesStore.byId, t, te) : null
})
const suggestionRule = computed(() =>
  suggestion.value && current.value ? (suggestion.value.rule_contains ?? suggestRuleText(current.value.label_clean)) : '',
)
const suggesting = ref(false)

async function suggest() {
  suggesting.value = true
  try {
    const found = await assistant.suggestCategories(items.value.slice(0, 30).map((tx) => tx.id))
    if (!found.length) toast.add({ title: t('inbox.noSuggestions'), color: 'neutral' })
  } catch (error) {
    toast.add({ title: t('inbox.suggestFailed'), description: errorMessage(error), color: 'rust' })
  } finally {
    suggesting.value = false
  }
}

/** Accept the proposed category, for this transaction only or as a rule too. */
async function acceptSuggestion(asRule: boolean) {
  const proposal = suggestion.value
  if (!proposal) return
  selected.value = new Set()
  remember.value = asRule
  ruleText.value = suggestionRule.value
  await assign(proposal.category_id)
  remember.value = false
  assistant.forgetCategorySuggestion(proposal.transaction_id)
  assistant.confirmed('category')
  if (asRule) assistant.confirmed('rule')
}

function move(offset: number) {
  if (!items.value.length) return
  active.value = Math.min(items.value.length - 1, Math.max(0, active.value + offset))
  ruleText.value = suggestRuleText(current.value!.label_clean)
  nextTick(() => root.value?.querySelector('[data-active="true"]')?.scrollIntoView({ block: 'nearest' }))
}

function toggleSelected(id: number) {
  const next = new Set(selected.value)
  if (next.has(id)) next.delete(id)
  else next.add(id)
  selected.value = next
}

async function assign(categoryId: number | null) {
  picking.value = false
  if (categoryId === null) return
  const ids = selected.value.size ? [...selected.value] : current.value ? [current.value.id] : []
  if (!ids.length) return
  saving.value = true
  try {
    await cashflowStore.categorize(ids, categoryId)
    if (remember.value && ruleText.value.trim()) {
      await categoriesStore.createRule({
        label_operator: 'contains',
        label_value: ruleText.value.trim(),
        category_id: categoryId,
        payee_id: null,
        contribution_account_id: null,
        repayment_liability_id: null,
        amount_min: null,
        amount_max: null,
        account_id: null,
        enabled: true,
      })
      const changed = await categoriesStore.applyRules()
      await cashflowStore.refreshAfterCategorizing()
      if (changed) toast.add({ title: t('inbox.ruleApplied', { count: changed }, changed), color: 'primary' })
    }
    selected.value = new Set()
    await load()
  } catch (error) {
    toast.add({ title: t('inbox.saveFailed'), description: errorMessage(error), color: 'rust' })
  } finally {
    saving.value = false
    nextTick(() => root.value?.focus())
  }
}

function onKeydown(event: KeyboardEvent) {
  if (picking.value || (event.target as HTMLElement).closest('input, textarea, [role="combobox"]')) return
  const key = event.key
  if (key === 'ArrowDown' || key === 'j') move(1)
  else if (key === 'ArrowUp' || key === 'k') move(-1)
  else if ((key === 'Enter' || key === 'c') && current.value) picking.value = true
  else if (key === 'x' && current.value) toggleSelected(current.value.id)
  else return
  event.preventDefault()
}
</script>

<template>
  <div ref="root" tabindex="0" class="flex flex-col gap-4 outline-none" @keydown="onKeydown">
    <div class="flex flex-wrap items-center justify-between gap-3">
      <p class="text-sm text-muted">{{ t('inbox.help') }}</p>
      <UButton
        v-if="assistant.suggestsCategories && items.length"
        size="sm"
        color="neutral"
        variant="outline"
        icon="i-lucide-sparkles"
        :loading="suggesting"
        @click="suggest"
      >
        {{ t('inbox.suggest') }}
      </UButton>
    </div>

    <UEmpty
      v-if="!loading && items.length === 0"
      icon="i-lucide-inbox"
      :title="t('inbox.emptyTitle')"
      :description="t('inbox.emptyDescription')"
      class="neu-inset"
    />

    <template v-else>
      <div v-if="current" class="neu-surface flex flex-col gap-3 p-4">
        <div class="flex flex-wrap items-center gap-3">
          <span class="text-sm text-muted">
            {{ selected.size ? t('inbox.categorizeSelected', { count: selected.size }, selected.size) : t('inbox.categorizeCurrent') }}
          </span>
          <CategoryPicker
            v-if="picking"
            :model-value="null"
            required
            autofocus
            :placeholder="t('categories.pick')"
            @update:model-value="assign"
          />
          <UButton v-else size="sm" icon="i-lucide-tag" :loading="saving" @click="picking = true">
            {{ t('inbox.pickCategory') }} <UKbd value="c" />
          </UButton>
        </div>
        <div
          v-if="suggestion && suggestionCategory && !selected.size"
          class="flex flex-col gap-2 rounded-[14px] border border-dashed border-primary/45 bg-primary/6 px-4 py-3.5"
        >
          <p class="flex items-center gap-1.5 text-xs font-bold text-primary">
            <UIcon name="i-lucide-sparkles" class="size-3.5" />{{ t('inbox.suggested') }}
          </p>
          <p class="text-sm font-extrabold">{{ t('inbox.makeRule') }}</p>
          <i18n-t keypath="inbox.makeRuleText" tag="p" class="text-sm">
            <template #text><strong>{{ suggestionRule }}</strong></template>
            <template #category>{{ suggestionCategory }}</template>
          </i18n-t>
          <div class="flex flex-wrap gap-2">
            <UButton color="primary" :loading="saving" class="min-h-11 rounded-full px-4 text-[13px] font-extrabold" @click="acceptSuggestion(true)">
              {{ t('inbox.createRule') }}
            </UButton>
            <UButton color="neutral" variant="outline" :disabled="saving" class="min-h-11 rounded-full px-4 text-[13px]" @click="acceptSuggestion(false)">
              {{ t('inbox.justThisOne') }}
            </UButton>
          </div>
        </div>
        <div class="flex flex-wrap items-center gap-3">
          <UCheckbox v-model="remember" :label="t('inbox.remember')" />
          <UInput
            v-if="remember"
            v-model="ruleText"
            size="sm"
            class="min-w-56 flex-1"
            :placeholder="t('inbox.rulePlaceholder')"
            :aria-label="t('inbox.ruleText')"
          />
        </div>
      </div>

      <ul class="neu-inset flex max-h-[55vh] flex-col overflow-auto">
        <li
          v-for="(transaction, index) in items"
          :key="transaction.id"
          :data-active="index === active"
          class="flex cursor-pointer items-center gap-3 border-b border-default px-4 py-2.5 last:border-b-0"
          :class="index === active ? 'bg-elevated' : ''"
          @click="active = index; ruleText = suggestRuleText(transaction.label_clean)"
        >
          <UCheckbox
            :model-value="selected.has(transaction.id)"
            :aria-label="t('inbox.select')"
            @update:model-value="toggleSelected(transaction.id)"
            @click.stop
          />
          <span class="w-24 flex-none text-sm text-muted">{{ formatDate(transaction.date) }}</span>
          <span class="min-w-0 flex-1">
            <span class="block truncate text-[15px] font-semibold" :title="transaction.label">{{ transaction.label_clean }}</span>
            <span class="block truncate text-xs text-muted">{{ accountsById.get(transaction.account_id)?.name }}</span>
          </span>
          <span class="flex-none text-[15px] font-semibold" :class="deltaColorClass(Number(transaction.amount))">
            {{ formatCurrency(transaction.amount, accountsById.get(transaction.account_id)?.currency) }}
          </span>
        </li>
      </ul>
      <span class="text-sm text-muted">{{ t('inbox.count', { count: items.length }, items.length) }}</span>
    </template>
  </div>
</template>
