<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import type { Account } from '../../../api/types'
import { formatDate, formatDayMonth } from '../../../lib/format'
import { formatLabel } from '../../../lib/imports'
import { fileSize } from '../../../lib/importFlow'
import { unmappedLabels } from '../../../lib/operationImport'
import { useOperationImportStore } from '../../../stores/operationImport'
import OperationsTable from './OperationsTable.vue'

// Step 3, Review: what saving adds to the account's ledger, row by row: new operations, those
// already imported, and rejected rows with why. What's shown is what Save does, as the server
// plans both the same way.
const props = defineProps<{ account: Account }>()
const emit = defineEmits<{ cancel: [] }>()

const { t } = useI18n()
const flow = useOperationImportStore()

const review = computed(() => flow.review)
const showDuplicates = ref(false)

const fileLine = computed(() => {
  const preview = review.value
  if (!preview || !flow.file) return ''
  const parts = [formatLabel(flow.format === 'csv' ? 'csv' : preview.format)]
  if (preview.date_from && preview.date_to) parts.push(`${formatDayMonth(preview.date_from)} – ${formatDate(preview.date_to)}`)
  parts.push(fileSize(flow.file.size), t('importFlow.readOnce'))
  return parts.join(' · ')
})

const cards = computed(() => {
  const preview = review.value
  if (!preview) return []
  return [
    { value: preview.new_count, label: t('operationImport.cardNew'), hint: t('operationImport.cardNewHint'), accent: true },
    { value: preview.duplicate_count, label: t('importFlow.cardDuplicate'), hint: t('importFlow.cardDuplicateHint'), accent: false },
    {
      value: preview.rejected_count,
      label: t('importFlow.cardRejected'),
      hint: preview.rejected_count ? t('operationImport.cardRejectedHint') : t('importFlow.cardRejectedNone'),
      accent: false,
    },
    // Only a CSV file's labels can be ignored.
    ...(flow.format === 'csv'
      ? [{ value: preview.ignored_count, label: t('operationImport.cardIgnored'), hint: t('operationImport.cardIgnoredHint'), accent: false }]
      : []),
  ]
})

const rows = computed(() => (review.value?.rows ?? []).filter((row) => showDuplicates.value || row.status !== 'duplicate'))
const unmapped = computed(() => unmappedLabels(review.value?.type_labels ?? []))
</script>

<template>
  <div v-if="!review" class="flex flex-col gap-6">
    <UAlert v-if="flow.error" color="rust" variant="subtle" icon="i-lucide-file-x" :title="t('importFlow.fileRejected')" :description="flow.error" />
    <p v-else class="text-sm text-muted">{{ t('importFlow.reading') }}</p>
    <div class="flex flex-wrap justify-end gap-2.5">
      <UButton variant="outline" color="neutral" class="min-h-11 rounded-full px-4.5" @click="emit('cancel')">{{ t('common.cancel') }}</UButton>
    </div>
  </div>

  <div v-else class="flex flex-col gap-6">
    <section :aria-label="t('importFlow.fileTitle')" class="neu-surface flex flex-wrap items-center gap-4 bg-default px-6 py-5">
      <span aria-hidden="true" class="flex size-12 flex-none items-center justify-center rounded-[14px] bg-accented text-primary">
        <UIcon name="i-lucide-file-text" class="size-5.5" />
      </span>
      <div class="min-w-0 flex-[1_1_260px]">
        <p class="font-mono text-[15px] font-medium break-all">{{ flow.file?.name }}</p>
        <p class="mt-0.5 text-sm text-muted">{{ fileLine }}</p>
      </div>
      <UButton variant="outline" color="neutral" class="min-h-11 rounded-full px-4" @click="flow.start(props.account.id)">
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

    <p v-if="unmapped.length" class="neu-inset flex items-start gap-2 px-5 py-4 text-sm text-warning">
      <UIcon name="i-lucide-circle-alert" class="mt-0.5 size-5 flex-none" aria-hidden="true" />
      <span>{{ t('operationImport.labelsToMap', { count: unmapped.length }, unmapped.length) }}</span>
    </p>

    <section aria-labelledby="operations-rows-title" class="neu-surface overflow-hidden bg-default">
      <div class="flex flex-wrap items-center justify-between gap-3 border-b border-default px-5 py-4">
        <h2 id="operations-rows-title" class="text-lg font-extrabold">{{ t('operationImport.rowsTitle') }}</h2>
        <UCheckbox
          v-if="review.duplicate_count"
          v-model="showDuplicates"
          :label="t('importFlow.showDuplicates', { count: review.duplicate_count }, review.duplicate_count)"
          class="min-h-11 items-center font-bold"
        />
      </div>
      <OperationsTable :rows="rows" :currency="account.currency" with-status />
    </section>

    <UAlert v-if="flow.error" color="rust" variant="subtle" icon="i-lucide-circle-x" :title="t('importFlow.saveFailed')" :description="flow.error" />

    <div class="flex flex-wrap items-center justify-end gap-2.5 pt-1">
      <UButton v-if="flow.format === 'csv'" variant="ghost" color="neutral" class="min-h-11 rounded-full px-4" @click="flow.backToColumns()">
        {{ t('importFlow.backToColumns') }}
      </UButton>
      <UButton variant="outline" color="neutral" class="min-h-11 rounded-full px-4.5" @click="emit('cancel')">{{ t('common.cancel') }}</UButton>
      <UButton class="min-h-11 rounded-full px-5 font-extrabold" :disabled="review.new_count === 0" :loading="flow.busy" @click="flow.save()">
        {{ review.new_count ? t('operationImport.save', { count: review.new_count }, review.new_count) : t('importFlow.nothingToSave') }}
      </UButton>
    </div>
  </div>
</template>
