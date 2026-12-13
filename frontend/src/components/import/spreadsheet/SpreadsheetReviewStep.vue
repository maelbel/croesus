<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import type { ValueChange } from '../../../api/types'
import { formatCurrency, formatDate } from '../../../lib/format'
import { fileSize } from '../../../lib/importFlow'
import { formatLabel } from '../../../lib/imports'
import { groupByAccount, wasRounded } from '../../../lib/valuationImport'
import { useValuationImportStore } from '../../../stores/valuationImport'

// Step 3, Review: every value the file gives, by account, and what saving does with it: added,
// changed (old → new), unchanged, or kept as it is when existing values are kept. A value that
// takes precedence over one calculated from holdings or transactions says so, and so does one
// rounded to the cent. Then the rows that couldn't be read, with the reason. What's shown is what
// Save does, as the server plans both the same way.
const emit = defineEmits<{ cancel: [] }>()

const { t } = useI18n()
const flow = useValuationImportStore()

const review = computed(() => flow.review)
const accounts = computed(() => new Map(flow.accounts.map((account) => [account.id, account])))
const groups = computed(() => (review.value ? groupByAccount(review.value.values, flow.accounts) : []))

const fileLine = computed(() => {
  if (!review.value || !flow.file) return ''
  const parts = [formatLabel(review.value.format), fileSize(flow.file.size), t('importFlow.readOnce')]
  if (review.value.sheet) parts.splice(1, 0, t('valuationImport.sheetNamed', { sheet: review.value.sheet }))
  return parts.join(' · ')
})

const cards = computed(() => {
  const preview = review.value
  if (!preview) return []
  return [
    { value: preview.added_count, label: t('valuationImport.cardAdded'), hint: t('valuationImport.cardAddedHint'), accent: true },
    {
      value: preview.changed_count,
      label: t('valuationImport.cardChanged'),
      hint: t('valuationImport.cardChangedHint', { count: preview.unchanged_count }, preview.unchanged_count),
      accent: preview.changed_count > 0,
    },
    {
      value: preview.skipped_count,
      label: t('valuationImport.cardSkipped'),
      hint: t('valuationImport.cardSkippedHint'),
      accent: false,
    },
    {
      value: preview.rejected_count,
      label: t('importFlow.cardRejected'),
      hint: preview.rejected_count ? t('valuationImport.cardRejectedHint') : t('importFlow.cardRejectedNone'),
      accent: false,
    },
  ]
})

const writes = computed(() => (review.value ? review.value.added_count + review.value.changed_count : 0))

function money(value: string | null, accountId: number): string {
  return value === null ? '—' : formatCurrency(value, accounts.value.get(accountId)?.currency)
}

function notes(value: ValueChange): string[] {
  const list: string[] = []
  if (value.replaces_computed !== null) list.push(t('valuationImport.replacesComputed', { value: money(value.replaces_computed, value.account_id) }))
  if (wasRounded(value)) list.push(t('valuationImport.rounded', { value: value.file_value }))
  return list
}

const STATUS_CLASS: Record<ValueChange['status'], string> = {
  added: 'text-primary',
  changed: 'text-warning',
  unchanged: 'text-muted',
  skipped: 'text-muted',
}

function toggleUpdates(value: boolean) {
  flow.updateExisting = value
  void flow.loadReview()
}
</script>

<template>
  <div v-if="!review" class="flex flex-col gap-6">
    <UAlert v-if="flow.error" color="rust" variant="subtle" icon="i-lucide-file-x" :title="t('importFlow.fileRejected')" :description="flow.error" />
    <p v-else class="text-sm text-muted">{{ t('importFlow.reading') }}</p>
    <div class="flex flex-wrap justify-end gap-2.5">
      <UButton variant="ghost" color="neutral" class="min-h-11 rounded-full px-4" @click="flow.backToColumns()">{{ t('importFlow.backToColumns') }}</UButton>
      <UButton variant="outline" color="neutral" class="min-h-11 rounded-full px-4.5" @click="emit('cancel')">{{ t('common.cancel') }}</UButton>
    </div>
  </div>

  <div v-else class="flex flex-col gap-6">
    <section :aria-label="t('importFlow.fileTitle')" class="neu-surface flex flex-wrap items-center gap-4 bg-default px-6 py-5">
      <span aria-hidden="true" class="flex size-12 flex-none items-center justify-center rounded-[14px] bg-accented text-primary">
        <UIcon name="i-lucide-sheet" class="size-5.5" />
      </span>
      <div class="min-w-0 flex-[1_1_260px]">
        <p class="font-mono text-[15px] font-medium break-all">{{ flow.file?.name }}</p>
        <p class="mt-0.5 text-sm text-muted">{{ fileLine }}</p>
      </div>
      <UButton variant="outline" color="neutral" class="min-h-11 rounded-full px-4" @click="flow.start()">
        {{ t('importFlow.chooseAnother') }}
      </UButton>
    </section>

    <section :aria-label="t('importFlow.summary')" class="grid grid-cols-[repeat(auto-fit,minmax(200px,1fr))] gap-4">
      <div v-for="card in cards" :key="card.label" class="neu-surface bg-default px-5 py-4.5">
        <p class="text-[30px] leading-tight font-extrabold" :class="card.accent ? 'text-primary' : ''">{{ card.value }}</p>
        <p class="text-sm font-bold">{{ card.label }}</p>
        <p class="mt-0.5 text-[13px] text-muted">{{ card.hint }}</p>
      </div>
    </section>

    <USwitch
      :model-value="flow.updateExisting"
      :label="t('valuationImport.updateExisting')"
      :description="t('valuationImport.updateExistingHint')"
      :disabled="flow.busy"
      @update:model-value="toggleUpdates($event)"
    />

    <section
      v-for="group in groups"
      :key="group.accountId"
      :aria-labelledby="`valuations-account-${group.accountId}`"
      class="neu-surface overflow-hidden bg-default"
    >
      <div class="flex flex-wrap items-baseline justify-between gap-3 border-b border-default px-6 py-4">
        <h2 :id="`valuations-account-${group.accountId}`" class="text-lg font-extrabold">{{ accounts.get(group.accountId)?.name ?? '—' }}</h2>
        <span class="text-[13px] text-muted">{{ t('valuationImport.accountWrites', { count: group.writes }, group.writes) }}</span>
      </div>
      <div class="overflow-x-auto">
        <table class="w-full min-w-140 border-collapse text-sm">
          <thead>
            <tr class="text-left text-xs text-muted">
              <th scope="col" class="px-6 py-2 font-bold">{{ t('valuationImport.columnDate') }}</th>
              <th scope="col" class="px-3 py-2 font-bold">{{ t('valuationImport.columnStatus') }}</th>
              <th scope="col" class="px-6 py-2 text-right font-bold">{{ t('valuationImport.columnValue') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="value in group.values" :key="value.date" class="border-t border-default" :class="value.status === 'unchanged' ? 'text-muted' : ''">
              <td class="px-6 py-2.5 whitespace-nowrap">{{ formatDate(value.date) }}</td>
              <td class="px-3 py-2.5">
                <span class="font-bold" :class="STATUS_CLASS[value.status]">{{ t(`valuationImport.status_${value.status}`) }}</span>
                <span v-for="note in notes(value)" :key="note" class="block text-xs text-muted">{{ note }}</span>
              </td>
              <td class="px-6 py-2.5 text-right whitespace-nowrap">
                <template v-if="value.status === 'changed' || value.status === 'skipped'">
                  <span class="text-muted" :class="value.status === 'changed' ? 'line-through' : ''">{{ money(value.previous_value, value.account_id) }}</span>
                  <span aria-hidden="true" class="mx-1.5 text-muted">→</span>
                  <span class="sr-only">{{ t('valuationImport.becomes') }}</span>
                </template>
                <span :class="value.status === 'skipped' ? 'text-muted' : 'font-bold'">{{ money(value.value, value.account_id) }}</span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <section v-if="review.rejected.length" aria-labelledby="valuations-rejected-title" class="neu-inset px-5 py-4">
      <h2 id="valuations-rejected-title" class="text-sm font-extrabold">{{ t('valuationImport.rejectedTitle') }}</h2>
      <ul class="mt-1.5 mb-0 pl-5 font-mono text-[13px] text-toned">
        <li v-for="(rejected, index) in review.rejected" :key="index">{{ rejected.reason }}</li>
      </ul>
    </section>

    <UAlert v-if="flow.error" color="rust" variant="subtle" icon="i-lucide-circle-x" :title="t('importFlow.saveFailed')" :description="flow.error" />

    <div class="flex flex-wrap items-center justify-end gap-2.5 pt-1">
      <UButton variant="ghost" color="neutral" class="min-h-11 rounded-full px-4" @click="flow.backToColumns()">{{ t('importFlow.backToColumns') }}</UButton>
      <UButton variant="outline" color="neutral" class="min-h-11 rounded-full px-4.5" @click="emit('cancel')">{{ t('common.cancel') }}</UButton>
      <UButton class="min-h-11 rounded-full px-5 font-extrabold" :disabled="writes === 0" :loading="flow.busy" @click="flow.save()">
        {{ writes ? t('valuationImport.save', { count: writes }, writes) : t('valuationImport.nothingToSave') }}
      </UButton>
    </div>
  </div>
</template>
