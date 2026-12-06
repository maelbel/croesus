<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import { useToast } from '@nuxt/ui/composables'
import type { TableColumn, TableRow } from '@nuxt/ui'
import type { Payee } from '../../api/types'
import { usePayeesStore } from '../../stores/payees'
import { useCashflowStore } from '../../stores/cashflow'
import { useAssistantStore } from '../../stores/assistant'
import { useDeleteAction } from '../../composables/useDeleteAction'
import { errorMessage } from '../../lib/errors'
import { deltaColorClass, formatCurrency, formatDate } from '../../lib/format'
import EllipsisMenu from '../EllipsisMenu.vue'

const { t } = useI18n()
const router = useRouter()
const toast = useToast()
const payeesStore = usePayeesStore()
const cashflowStore = useCashflowStore()
const remove = useDeleteAction('payee')
const assistant = useAssistantStore()

onMounted(() => {
  payeesStore.fetchAll()
  assistant.ensureSettings().catch(() => undefined)
})

// With payee clean-up on, the Assistant proposes cleaner names (after an import, or on request),
// one at a time, as designed: renaming is the user's choice.
const nameSuggestion = computed(() => assistant.payeeSuggestions[0] ?? null)
const suggestingNames = ref(false)

async function suggestNames() {
  suggestingNames.value = true
  try {
    const found = await assistant.suggestPayeeNames()
    if (!found.length) toast.add({ title: t('payees.noNameSuggestions'), color: 'neutral' })
  } catch (error) {
    toast.add({ title: t('payees.suggestNamesFailed'), description: errorMessage(error), color: 'rust' })
  } finally {
    suggestingNames.value = false
  }
}

async function acceptName() {
  const suggestion = nameSuggestion.value
  if (!suggestion) return
  assistant.forgetPayeeSuggestion(suggestion.payee_id)
  await run(() => payeesStore.rename(suggestion.payee_id, suggestion.name))
  assistant.confirmed('payee_name')
}

const search = ref('')
const shown = computed(() => {
  const needle = search.value.trim().toLowerCase()
  return needle ? payeesStore.payees.filter((p) => p.name.toLowerCase().includes(needle)) : payeesStore.payees
})

const renaming = ref<Payee | null>(null)
const newName = ref('')
const merging = ref<Payee | null>(null)
const mergeInto = ref<number | undefined>(undefined)
const mergeOptions = computed(() =>
  payeesStore.payees.filter((p) => p.id !== merging.value?.id).map((p) => ({ label: p.name, value: p.id })),
)

async function run(action: () => Promise<unknown>) {
  try {
    await action()
    await cashflowStore.refreshAfterCategorizing()
  } catch (error) {
    toast.add({ title: t('entities.payee.saveError'), description: errorMessage(error), color: 'rust' })
  }
}

async function saveRename() {
  const payee = renaming.value
  renaming.value = null
  if (payee && newName.value.trim()) await run(() => payeesStore.rename(payee.id, newName.value.trim()))
}

async function saveMerge() {
  const payee = merging.value
  merging.value = null
  if (payee && mergeInto.value !== undefined) {
    const into = mergeInto.value
    await run(() => payeesStore.merge(payee.id, into))
  }
}

function menu(payee: Payee) {
  return [
    { label: t('payees.rename'), icon: 'i-lucide-pencil', onSelect: () => ((renaming.value = payee), (newName.value = payee.name)) },
    { label: t('payees.merge'), icon: 'i-lucide-merge', onSelect: () => ((merging.value = payee), (mergeInto.value = undefined)) },
    {
      label: t('common.delete'),
      icon: 'i-lucide-trash-2',
      color: 'rust' as const,
      onSelect: () => remove(t('payees.deleteConfirm', { name: payee.name }), () => run(() => payeesStore.remove(payee.id))),
    },
  ]
}

const columns = computed<TableColumn<Payee>[]>(() => [
  { id: 'name', header: t('payees.columnName') },
  { id: 'count', header: t('payees.columnCount'), meta: { class: { th: 'text-right', td: 'text-right' } } },
  { id: 'total', header: t('payees.columnTotal'), meta: { class: { th: 'text-right', td: 'text-right whitespace-nowrap' } } },
  { id: 'last', header: t('payees.columnLast') },
  { id: 'actions', header: '', meta: { class: { td: 'text-right' } } },
])
</script>

<template>
  <div class="flex flex-col gap-4">
    <section
      v-if="nameSuggestion"
      :aria-label="t('payees.cleanupTitle')"
      class="flex flex-wrap items-center gap-3.5 rounded-[16px] border border-dashed border-primary/45 bg-primary/6 px-5 py-4"
    >
      <p class="m-0 flex-[1_1_360px] text-sm">
        <strong class="text-primary">{{ t('payees.cleanupTitle') }}</strong>
        <i18n-t keypath="payees.cleanupText" tag="span">
          <template #current><span class="font-mono text-[13px]">{{ nameSuggestion.current_name }}</span></template>
          <template #name><strong>{{ nameSuggestion.name }}</strong></template>
        </i18n-t>
        <span v-if="assistant.payeeSuggestions.length > 1" class="text-muted">
          · {{ t('payees.cleanupMore', { count: assistant.payeeSuggestions.length - 1 }, assistant.payeeSuggestions.length - 1) }}
        </span>
      </p>
      <div class="flex flex-wrap gap-2">
        <UButton color="primary" class="min-h-11 rounded-full px-4 text-[13px] font-extrabold" @click="acceptName">
          {{ t('payees.cleanupRename') }}
        </UButton>
        <UButton
          color="neutral"
          variant="outline"
          class="min-h-11 rounded-full px-4 text-[13px]"
          @click="assistant.forgetPayeeSuggestion(nameSuggestion.payee_id)"
        >
          {{ t('payees.cleanupKeep') }}
        </UButton>
      </div>
    </section>

    <div class="flex flex-wrap items-center justify-between gap-3">
      <UInput v-model="search" icon="i-lucide-search" :placeholder="t('payees.search')" class="max-w-sm" />
      <UButton
        v-if="assistant.cleansPayees && payeesStore.payees.length"
        size="sm"
        color="neutral"
        variant="outline"
        icon="i-lucide-sparkles"
        :loading="suggestingNames"
        @click="suggestNames"
      >
        {{ t('payees.suggestNames') }}
      </UButton>
    </div>

    <UTable v-if="shown.length" :data="shown" :columns="columns">
      <template #name-cell="{ row }: { row: TableRow<Payee> }">
        <button type="button" class="truncate text-left text-[15px] font-semibold hover:underline" @click="router.push({ name: 'payee', params: { id: row.original.id } })">
          {{ row.original.name }}
        </button>
      </template>
      <template #count-cell="{ row }: { row: TableRow<Payee> }">
        <span class="text-sm text-muted">{{ row.original.transaction_count }}</span>
      </template>
      <template #total-cell="{ row }: { row: TableRow<Payee> }">
        <span class="font-semibold" :class="deltaColorClass(Number(row.original.total))">{{ formatCurrency(row.original.total) }}</span>
      </template>
      <template #last-cell="{ row }: { row: TableRow<Payee> }">
        <span class="text-sm text-muted">{{ row.original.last_date ? formatDate(row.original.last_date) : '—' }}</span>
      </template>
      <template #actions-cell="{ row }: { row: TableRow<Payee> }">
        <EllipsisMenu :items="menu(row.original)" size="xs" />
      </template>
    </UTable>
    <UEmpty v-else icon="i-lucide-store" :title="t('payees.emptyTitle')" :description="t('payees.emptyDescription')" class="neu-inset" />

    <UModal :open="renaming !== null" :title="t('payees.rename')" @update:open="!$event && (renaming = null)">
      <template #body>
        <form class="flex gap-2" @submit.prevent="saveRename">
          <UInput v-model="newName" autofocus maxlength="200" class="flex-1" />
          <UButton type="submit">{{ t('common.save') }}</UButton>
        </form>
      </template>
    </UModal>

    <UModal
      :open="merging !== null"
      :title="t('payees.mergeTitle', { name: merging?.name ?? '' })"
      :description="t('payees.mergeDescription')"
      @update:open="!$event && (merging = null)"
    >
      <template #body>
        <form class="flex gap-2" @submit.prevent="saveMerge">
          <USelectMenu v-model="mergeInto" :items="mergeOptions" value-key="value" :placeholder="t('payees.mergeInto')" class="flex-1" />
          <UButton type="submit" :disabled="mergeInto === undefined">{{ t('payees.merge') }}</UButton>
        </form>
      </template>
    </UModal>
  </div>
</template>
