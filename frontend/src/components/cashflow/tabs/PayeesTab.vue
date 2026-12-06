<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute } from 'vue-router'
import { useToast } from '@nuxt/ui/composables'
import type { Payee } from '../../../api/types'
import { categoryName } from '../../../lib/categories'
import { errorMessage } from '../../../lib/errors'
import { formatCurrency } from '../../../lib/format'
import { useAssistantStore } from '../../../stores/assistant'
import { useCategoriesStore } from '../../../stores/categories'
import { useCashflowStore } from '../../../stores/cashflow'
import { usePayeesStore } from '../../../stores/payees'
import { useRecurringStore } from '../../../stores/recurring'
import { useCashAccounts } from '../../../composables/useCashAccounts'
import { useDeleteAction } from '../../../composables/useDeleteAction'
import { useRhythmLabel } from '../../../composables/useScheduleLabel'
import PayeeDetails from '../PayeeDetails.vue'
import PayeeMerge from '../PayeeMerge.vue'
import RuleFormModal from '../RuleFormModal.vue'

// Cash flow › Payees, as the artboard draws it: a suggestion when two payees look like the same
// one (Merge / Keep separate), the payees with their category, count and monthly average or rhythm,
// and the selected payee's details beside them (below them on narrow screens). ?payee=… selects one.
const { t, te } = useI18n()
const toast = useToast()
const route = useRoute()
const payeesStore = usePayeesStore()
const categoriesStore = useCategoriesStore()
const cashflowStore = useCashflowStore()
const recurringStore = useRecurringStore()
const assistant = useAssistantStore()
const accounts = useCashAccounts()
const confirmDelete = useDeleteAction('payee')

onMounted(() => {
  payeesStore.fetchAll()
  payeesStore.fetchDuplicates().catch(() => undefined)
  if (!recurringStore.loaded) recurringStore.fetchAll().catch(() => undefined)
  if (!categoriesStore.rules.length) categoriesStore.fetchRules().catch(() => undefined)
  assistant.ensureSettings().catch(() => undefined)
})

// --- The list and the selected payee ---

const search = ref('')
const shown = computed(() => {
  const needle = search.value.trim().toLowerCase()
  return needle ? payeesStore.payees.filter((p) => p.name.toLowerCase().includes(needle)) : payeesStore.payees
})
const selectedId = ref<number | null>(null)
const selected = computed(() => (selectedId.value !== null ? payeesStore.byId.get(selectedId.value) : undefined) ?? shown.value[0] ?? null)
watch(
  () => route.query.payee,
  (payee) => {
    if (payee) selectedId.value = Number(payee)
  },
  { immediate: true },
)

const rhythmLabel = useRhythmLabel()
/** "Monthly · 12th" for a payee with a confirmed recurring payment, else null. */
function rhythm(payee: Payee): string | null {
  const recurring = recurringStore.items.find((item) => item.payee_id === payee.id && item.status === 'confirmed')
  return recurring ? rhythmLabel(recurring) : null
}

function row(payee: Payee) {
  const category = payee.top_category_id !== null ? categoriesStore.byId.get(payee.top_category_id) : undefined
  const six = Number(payee.six_month_total)
  return {
    category: category ? categoryName(category, t, te) : t('categories.none'),
    uncategorized: !category,
    average: t('payees.perMonth', { amount: `${six > 0 ? '+' : ''}${formatCurrency(Math.abs(six) / 6)}` }),
    tag: rhythm(payee) ?? t('payees.avgSixMonths'),
  }
}

// On a narrow screen the details wrap under the list (as the artboard lays them out): choosing a
// payee then brings them into view.
function select(payee: Payee) {
  selectedId.value = payee.id
  nextTick(() => {
    const details = document.querySelector<HTMLElement>('[data-payee-details]')
    const list = document.querySelector<HTMLElement>('[data-payee-list]')
    if (details && list && details.offsetTop > list.offsetTop) details.scrollIntoView({ behavior: 'smooth', block: 'start' })
  })
}

// --- Duplicate suggestions ---

const duplicate = computed(() => payeesStore.duplicates[0] ?? null)
const outcome = ref<string | null>(null)
const busy = ref(false)

async function run(action: () => Promise<unknown>) {
  busy.value = true
  try {
    await action()
  } catch (error) {
    toast.add({ title: t('entities.payee.saveError'), description: errorMessage(error), color: 'rust' })
  } finally {
    busy.value = false
  }
}

const mergeDuplicate = () =>
  run(async () => {
    const pair = duplicate.value
    if (!pair) return
    await payeesStore.merge(pair.payee.id, pair.into.id)
    await cashflowStore.refreshAfterCategorizing()
    outcome.value = t('payees.merged', { label: pair.label ?? pair.payee.name, name: pair.into.name })
    selectedId.value = pair.into.id
  })
const keepSeparate = () =>
  run(async () => {
    const pair = duplicate.value
    if (!pair) return
    await payeesStore.keepSeparate(pair.payee.id, pair.into.id)
    outcome.value = t('payees.keptSeparate')
  })

// --- Merging by hand, and deleting ---

const merging = ref<Payee | null>(null)
watch(selectedId, () => (merging.value = null))

const mergeInto = (into: Payee) =>
  run(async () => {
    const source = merging.value
    if (!source) return
    const label = source.labels[0] ?? source.name
    await payeesStore.merge(source.id, into.id)
    await cashflowStore.refreshAfterCategorizing()
    merging.value = null
    selectedId.value = into.id
    outcome.value = t('payees.merged', { label, name: into.name })
  })

function removePayee(payee: Payee) {
  return confirmDelete(t('payees.deleteAsk', { name: payee.name, count: payee.transaction_count }, payee.transaction_count), () =>
    run(async () => {
      await payeesStore.remove(payee.id)
      await cashflowStore.refreshAfterCategorizing()
      selectedId.value = null
    }),
  )
}

// With payee clean-up on, the Assistant proposes cleaner names (after an import, or on request),
// one at a time: renaming is the user's choice.
const nameSuggestion = computed(() => assistant.payeeSuggestions[0] ?? null)
async function acceptName() {
  const suggestion = nameSuggestion.value
  if (!suggestion) return
  assistant.forgetPayeeSuggestion(suggestion.payee_id)
  await run(() => payeesStore.rename(suggestion.payee_id, suggestion.name))
  assistant.confirmed('payee_name')
}

// --- Its rule ---

const ruleForm = ref<InstanceType<typeof RuleFormModal> | null>(null)
function openRule(payee: Payee) {
  const rule = payee.rule_id !== null ? categoriesStore.rules.find((item) => item.id === payee.rule_id) : undefined
  if (rule) ruleForm.value?.openEdit(rule)
  else ruleForm.value?.openCreate({ label_operator: 'contains', label_value: payee.name, payee_id: payee.id })
}
// A saved rule changes the payee's default category.
watch(
  () => categoriesStore.rules,
  () => payeesStore.fetchAll(),
)

const CARD = 'flex flex-wrap items-center gap-3.5 rounded-2xl border border-dashed border-primary/45 bg-primary/6 px-5 py-4'
const ACTION = 'min-h-11 px-4 py-0 text-[13px] leading-normal'
const OUTLINE = 'border border-accented bg-transparent font-bold ring-0'
</script>

<template>
  <div class="flex flex-col gap-6 leading-normal">
    <RuleFormModal ref="ruleForm" :accounts="accounts" />

    <section v-if="duplicate" :aria-label="t('payees.duplicateTitle')" :class="CARD">
      <i18n-t keypath="payees.duplicateText" tag="p" class="min-w-0 flex-[1_1_360px] text-sm">
        <template #label>
          <strong class="text-primary">{{ t('payees.duplicateTitle') }}</strong>
          {{ ' ' }}<span class="font-mono text-[13px]">{{ duplicate.label ?? duplicate.payee.name }}</span>
        </template>
        <template #count>{{ t('payees.duplicateCount', { count: duplicate.transaction_count }, duplicate.transaction_count) }}</template>
        <template #name><strong>{{ duplicate.into.name }}</strong></template>
      </i18n-t>
      <div class="flex flex-wrap gap-2">
        <UButton :label="t('payees.mergeAction')" color="primary" :class="[ACTION, 'font-extrabold']" :loading="busy" @click="mergeDuplicate" />
        <UButton :label="t('payees.keepSeparate')" color="neutral" variant="outline" :class="[ACTION, OUTLINE]" :disabled="busy" @click="keepSeparate" />
      </div>
    </section>
    <p v-if="outcome" role="status" class="rounded-2xl bg-elevated px-5 py-3.5 text-sm font-bold">{{ outcome }}</p>

    <section v-if="nameSuggestion" :aria-label="t('payees.cleanupTitle')" :class="CARD">
      <p class="min-w-0 flex-[1_1_360px] text-sm">
        <strong class="text-primary">{{ t('payees.cleanupTitle') }}</strong>
        {{ ' ' }}
        <i18n-t keypath="payees.cleanupText" tag="span">
          <template #current><span class="font-mono text-[13px]">{{ nameSuggestion.current_name }}</span></template>
          <template #name><strong>{{ nameSuggestion.name }}</strong></template>
        </i18n-t>
        <span v-if="assistant.payeeSuggestions.length > 1" class="text-muted">
          · {{ t('payees.cleanupMore', { count: assistant.payeeSuggestions.length - 1 }, assistant.payeeSuggestions.length - 1) }}
        </span>
      </p>
      <div class="flex flex-wrap gap-2">
        <UButton :label="t('payees.cleanupRename')" color="primary" :class="[ACTION, 'font-extrabold']" :loading="busy" @click="acceptName" />
        <UButton
          :label="t('payees.cleanupKeep')"
          color="neutral"
          variant="outline"
          :class="[ACTION, OUTLINE]"
          @click="assistant.forgetPayeeSuggestion(nameSuggestion.payee_id)"
        />
      </div>
    </section>

    <div class="flex flex-wrap items-start gap-5">
      <section data-payee-list :aria-label="t('payees.allPayees')" class="min-w-0 flex-[1_1_420px] overflow-hidden rounded-2xl bg-elevated">
        <div class="border-b border-default px-5 py-3.5">
          <UInput
            v-model="search"
            type="search"
            class="w-full"
            :placeholder="t('payees.searchCount', { count: payeesStore.payees.length })"
            :aria-label="t('payees.search')"
            :ui="{ base: 'min-h-11 rounded-xl bg-default px-3.5 text-sm ring-1 ring-accented' }"
          />
        </div>
        <p v-if="!shown.length" class="px-5 py-10 text-center text-sm text-muted">
          {{ payeesStore.payees.length ? t('payees.nothingFound') : t('payees.emptyDescription') }}
        </p>
        <!-- A row, not a pill: style.css rounds every Nuxt UI button, hence the important radius. -->
        <UButton
          v-for="payee in shown"
          :key="payee.id"
          color="neutral"
          variant="ghost"
          :aria-pressed="payee.id === selected?.id"
          class="flex min-h-15 w-full items-center gap-3 !rounded-none border-t border-l-[3px] border-t-default px-5 py-2.5 text-left leading-normal font-normal first-of-type:border-t-0"
          :class="payee.id === selected?.id ? 'border-l-primary bg-accented hover:bg-accented' : 'border-l-transparent'"
          @click="select(payee)"
        >
          <UAvatar
            :text="payee.name.charAt(0).toUpperCase() || '?'"
            size="lg"
            :ui="{ root: 'bg-accented', fallback: 'font-extrabold text-subtle' }"
            aria-hidden="true"
          />
          <span class="min-w-0 flex-1">
            <span class="block truncate text-[15px] font-bold text-highlighted">{{ payee.name }}</span>
            <span class="block truncate text-[13px]" :class="row(payee).uncategorized ? 'text-warning' : 'text-muted'">
              {{ t('payees.rowCount', { category: row(payee).category, count: payee.transaction_count }, payee.transaction_count) }}
            </span>
          </span>
          <span class="flex-none text-right">
            <span class="block text-sm font-extrabold text-highlighted">{{ row(payee).average }}</span>
            <span class="block text-xs text-muted">{{ row(payee).tag }}</span>
          </span>
        </UButton>
      </section>

      <PayeeMerge v-if="selected && merging" data-payee-details :payee="merging" :busy="busy" @merge="mergeInto" @cancel="merging = null" />
      <PayeeDetails
        v-else-if="selected"
        data-payee-details
        :payee="selected"
        :rhythm="rhythm(selected)"
        @rule="openRule"
        @merge="merging = $event"
        @remove="removePayee"
      />
    </div>
  </div>
</template>
