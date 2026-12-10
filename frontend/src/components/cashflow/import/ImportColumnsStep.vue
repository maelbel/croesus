<script setup lang="ts">
import { computed, onBeforeUnmount, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import type { CsvLayoutDraft, Currency } from '../../../api/types'
import { useImportFlowStore } from '../../../stores/importFlow'
import { CASH_COLUMNS, firstRejection, missingChoices } from '../../../lib/csvLayout'
import { formatCurrency, formatDate } from '../../../lib/format'
import CsvMappingForm from '../CsvMappingForm.vue'

// Step 2, Columns (CSV only), as the CSV column mapping artboard draws it: how to read the file,
// what each column holds, and how Croesus reads it with that, checked live.
const props = defineProps<{ accountName: string; currency?: Currency }>()
const emit = defineEmits<{ cancel: [] }>()

const { t } = useI18n()
const flow = useImportFlowStore()

const PREVIEW_ROWS = 10
const CHECK_DELAY_MS = 400

let timer: ReturnType<typeof setTimeout> | undefined
watch(
  () => flow.draft,
  (draft, previous) => {
    if (!draft || !previous) return
    if (draft.delimiter !== previous.delimiter) flow.resplit()
    clearTimeout(timer)
    timer = setTimeout(() => flow.recheck(), CHECK_DELAY_MS)
  },
  { deep: true },
)
onBeforeUnmount(() => clearTimeout(timer))

function updateDraft(value: CsvLayoutDraft) {
  flow.draft = value
}

const DELIMITER_NAMES = { ';': 'semicolon', ',': 'comma', '\t': 'tab', '|': 'pipe' } as const
const note = computed(() => {
  const inspection = flow.inspection
  if (!inspection) return null
  if (inspection.saved_layout && inspection.saved_layout_fits) return t('csv.usingSavedLayout')
  if (inspection.saved_layout) return t('csv.savedLayoutDoesntFit')
  const detected = inspection.detected
  if (!detected?.delimiter) return null
  return t('importFlow.detected', {
    separator: t(`csv.delimiter_${DELIMITER_NAMES[detected.delimiter]}`),
    decimals: detected.decimal_mark === ',' ? '1 234,56' : detected.decimal_mark === '.' ? '1,234.56' : '—',
    dates: detected.date_format ?? '—',
  })
})

const missing = computed(() => (flow.draft ? missingChoices(flow.draft).map((key) => t(key)) : []))
const readRows = computed(() => (flow.check?.rows ?? []).filter((row) => row.status !== 'rejected').slice(0, PREVIEW_ROWS))
const status = computed(() => {
  const check = flow.check
  if (!check || missing.value.length) return { text: t('importFlow.notReady'), ok: false }
  const read = check.rows.filter((row) => row.status !== 'rejected').length
  let text = t('importFlow.rowsRead', { count: read }, read)
  if (check.reconciliation.file_balance !== null) {
    text += ` · ${t('importFlow.balanceChecked', { amount: formatCurrency(check.reconciliation.file_balance, props.currency) })}`
  }
  if (check.rejected_count) text += ` · ${t('importFlow.rowsRejected', { count: check.rejected_count }, check.rejected_count)}`
  return { text, ok: check.rejected_count === 0 }
})
const problem = computed(() => {
  if (missing.value.length) return `${t('csv.stillNeeded')} ${missing.value.join(', ')}`
  return flow.error
})
// Rows the settings reject, and the first reason why: tells which setting to change.
const rejection = computed(() => {
  const check = flow.check
  if (!check || !check.rejected_count || missing.value.length) return null
  const reason = firstRejection(check.rows)
  return reason ? t('importFlow.rejectedBecause', { count: check.rejected_count, reason }, check.rejected_count) : null
})
const canContinue = computed(() => flow.check !== null && !missing.value.length && !flow.busy)
</script>

<template>
  <div class="flex flex-col gap-6">
    <CsvMappingForm
      v-if="flow.draft && flow.inspection"
      :model-value="flow.draft"
      :mapping="CASH_COLUMNS"
      :rows="flow.inspection.rows"
      :column-count="flow.inspection.column_count"
      @update:model-value="updateDraft"
    >
      <template v-if="note" #note>
        <p>{{ note }}</p>
      </template>
    </CsvMappingForm>

    <section aria-labelledby="csv-read-title" class="neu-surface overflow-hidden bg-default">
      <div class="flex flex-wrap items-baseline justify-between gap-3 px-6 pt-4.5 pb-2.5">
        <h2 id="csv-read-title" class="text-lg font-extrabold">{{ t('csv.howCroesusReadsIt') }}</h2>
        <span class="text-[13px] font-bold" :class="status.ok ? 'text-primary' : 'text-warning'">{{ status.text }}</span>
      </div>
      <p v-if="problem" role="status" class="px-6 pt-1 pb-5 text-sm text-warning">{{ problem }}</p>
      <p v-else-if="rejection" role="status" class="px-6 pt-1 pb-3 text-sm text-warning">{{ rejection }}</p>
      <div v-if="!problem && readRows.length" class="overflow-x-auto">
        <table class="w-full min-w-140 border-collapse text-sm">
          <thead>
            <tr class="text-left text-xs text-muted">
              <th scope="col" class="px-6 py-2 font-bold">{{ t('importFlow.columnDate') }}</th>
              <th scope="col" class="px-3 py-2 font-bold">{{ t('importFlow.columnLabel') }}</th>
              <th scope="col" class="px-6 py-2 text-right font-bold">{{ t('importFlow.columnAmount') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(row, index) in readRows" :key="index" class="border-t border-default">
              <td class="px-6 py-2.5 whitespace-nowrap">{{ row.date ? formatDate(row.date) : '—' }}</td>
              <td class="px-3 py-2.5">{{ row.label }}</td>
              <td class="px-6 py-2.5 text-right font-extrabold whitespace-nowrap" :class="Number(row.amount) > 0 ? 'text-primary' : ''">
                {{ row.amount !== null ? formatCurrency(row.amount, currency) : '—' }}
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <p v-else-if="!problem && !rejection" class="px-6 pt-1 pb-5 text-sm text-muted">{{ t('importFlow.reading') }}</p>
    </section>

    <div class="flex flex-wrap items-center justify-between gap-3">
      <UCheckbox v-model="flow.rememberLayout" :label="t('importFlow.rememberLayout', { account: accountName })" class="min-h-11 items-center font-bold" />
      <div class="flex flex-wrap gap-2.5">
        <UButton variant="outline" color="neutral" class="min-h-11 rounded-full px-4.5" @click="emit('cancel')">{{ t('common.cancel') }}</UButton>
        <UButton class="min-h-11 rounded-full px-5 font-extrabold" :disabled="!canContinue" @click="flow.loadReview()">
          {{ t('importFlow.continueToReview') }}
        </UButton>
      </div>
    </div>
  </div>
</template>
