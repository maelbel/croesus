<script setup lang="ts">
import { computed, onBeforeUnmount, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import type { ValuationShape } from '../../../api/types'
import { formatCurrency, formatDate } from '../../../lib/format'
import { ACCOUNT_COLUMNS, missingValuationChoices, ROWS_COLUMNS, withShape, type ValuationDraft } from '../../../lib/valuationImport'
import { useValuationImportStore } from '../../../stores/valuationImport'
import CsvMappingForm from '../../cashflow/CsvMappingForm.vue'
import SpreadsheetAccountsPanel from './SpreadsheetAccountsPanel.vue'

// Step 2, Columns: which sheet (XLSX), how the file is laid out (one row per value, or one column
// per account), what each column holds, which of your accounts each name in the file is, and how
// Croesus reads it with that, checked live.
const emit = defineEmits<{ cancel: [] }>()

const { t } = useI18n()
const flow = useValuationImportStore()

const PREVIEW_ROWS = 8
const CHECK_DELAY_MS = 400

let timer: ReturnType<typeof setTimeout> | undefined
watch(
  () => flow.draft,
  (draft, previous) => {
    if (!draft || !previous) return
    if (draft.delimiter !== previous.delimiter && flow.format === 'csv') void flow.reinspect({ delimiter: draft.delimiter })
    clearTimeout(timer)
    timer = setTimeout(() => flow.recheck(), CHECK_DELAY_MS)
  },
  { deep: true },
)
onBeforeUnmount(() => clearTimeout(timer))

function updateDraft(value: ValuationDraft) {
  flow.draft = value
}

const shapeOptions = computed(() =>
  (['rows', 'columns'] as const).map((value) => ({
    value,
    label: t(`valuationImport.shape_${value}`),
    description: t(`valuationImport.shapeHint_${value}`),
  })),
)
function setShape(shape: ValuationShape) {
  if (flow.draft) flow.draft = withShape(flow.draft, shape)
}

const sheetOptions = computed(() => (flow.inspection?.sheets ?? []).map((name) => ({ label: name, value: name })))
function setSheet(sheet: string) {
  void flow.reinspect({ sheet })
}

const note = computed(() => {
  const inspection = flow.inspection
  if (inspection?.saved_layout && inspection.saved_layout_fits) return t('csv.usingSavedLayout')
  if (inspection?.saved_layout) return t('csv.savedLayoutDoesntFit')
  return null
})

const missing = computed(() => (flow.draft ? missingValuationChoices(flow.draft, flow.format).map((key) => t(key)) : []))
const accountNames = computed(() => new Map(flow.accounts.map((account) => [account.id, account])))
const readValues = computed(() => (flow.check?.values ?? []).slice(0, PREVIEW_ROWS))
const status = computed(() => {
  const check = flow.check
  if (!check || missing.value.length) return { text: t('importFlow.notReady'), ok: false }
  let text = t('valuationImport.valuesRead', { count: check.values.length }, check.values.length)
  if (check.rejected_count) text += ` · ${t('importFlow.rowsRejected', { count: check.rejected_count }, check.rejected_count)}`
  return { text, ok: check.rejected_count === 0 && check.unmapped.length === 0 }
})
const problem = computed(() => (missing.value.length ? `${t('csv.stillNeeded')} ${missing.value.join(', ')}` : flow.error))
const rejection = computed(() => (!problem.value && flow.check?.rejected[0]?.reason) || null)
const unmapped = computed(() => flow.check?.unmapped ?? [])
const canContinue = computed(() => flow.check !== null && !missing.value.length && !unmapped.value.length && !flow.busy)
</script>

<template>
  <div v-if="flow.draft && flow.inspection" class="flex flex-col gap-6">
    <section :aria-label="t('valuationImport.layoutTitle')" class="neu-surface flex flex-col gap-5 bg-default px-6 py-5">
      <UFormField v-if="sheetOptions.length > 1" :label="t('valuationImport.sheet')">
        <USelect :model-value="flow.inspection.sheet ?? undefined" :items="sheetOptions" class="w-full max-w-xs" @update:model-value="setSheet($event as string)" />
      </UFormField>
      <UFormField :label="t('valuationImport.shapeLabel')">
        <URadioGroup :model-value="flow.draft.shape ?? undefined" :items="shapeOptions" @update:model-value="setShape($event as ValuationShape)" />
      </UFormField>
    </section>

    <CsvMappingForm
      v-if="flow.draft.shape === 'rows'"
      :model-value="flow.draft"
      :mapping="ROWS_COLUMNS"
      :rows="flow.inspection.rows"
      :column-count="flow.inspection.column_count"
      :no-delimiter="flow.format === 'xlsx'"
      @update:model-value="updateDraft"
    >
      <template #note>
        <p v-if="flow.format === 'xlsx'">{{ t('valuationImport.xlsxNote') }}</p>
        <p v-if="note">{{ note }}</p>
      </template>
    </CsvMappingForm>
    <CsvMappingForm
      v-else-if="flow.draft.shape === 'columns'"
      :model-value="flow.draft"
      :mapping="ACCOUNT_COLUMNS"
      :rows="flow.inspection.rows"
      :column-count="flow.inspection.column_count"
      :no-delimiter="flow.format === 'xlsx'"
      @update:model-value="updateDraft"
    >
      <template #note>
        <p v-if="flow.format === 'xlsx'">{{ t('valuationImport.xlsxNote') }}</p>
        <p v-if="note">{{ note }}</p>
      </template>
    </CsvMappingForm>

    <SpreadsheetAccountsPanel v-if="flow.check?.labels.length" :labels="flow.check.labels" />

    <section aria-labelledby="valuations-read-title" class="neu-surface overflow-hidden bg-default">
      <div class="flex flex-wrap items-baseline justify-between gap-3 px-6 pt-4.5 pb-2.5">
        <h2 id="valuations-read-title" class="text-lg font-extrabold">{{ t('csv.howCroesusReadsIt') }}</h2>
        <span class="text-[13px] font-bold" :class="status.ok ? 'text-primary' : 'text-warning'">{{ status.text }}</span>
      </div>
      <p v-if="problem" role="status" class="px-6 pt-1 pb-5 text-sm text-warning">{{ problem }}</p>
      <p v-else-if="unmapped.length" role="status" class="px-6 pt-1 pb-3 text-sm text-warning">
        {{ t('valuationImport.stillToMap', { names: unmapped.join(', ') }) }}
      </p>
      <p v-else-if="rejection" role="status" class="px-6 pt-1 pb-3 text-sm text-warning">{{ rejection }}</p>
      <div v-if="!problem && readValues.length" class="overflow-x-auto">
        <table class="w-full min-w-120 border-collapse text-sm">
          <thead>
            <tr class="text-left text-xs text-muted">
              <th scope="col" class="px-6 py-2 font-bold">{{ t('valuationImport.columnDate') }}</th>
              <th scope="col" class="px-3 py-2 font-bold">{{ t('valuationImport.columnAccount') }}</th>
              <th scope="col" class="px-6 py-2 text-right font-bold">{{ t('valuationImport.columnValue') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(value, index) in readValues" :key="index" class="border-t border-default">
              <td class="px-6 py-2.5 whitespace-nowrap">{{ formatDate(value.date) }}</td>
              <td class="px-3 py-2.5">{{ accountNames.get(value.account_id)?.name ?? '—' }}</td>
              <td class="px-6 py-2.5 text-right whitespace-nowrap">{{ formatCurrency(value.value, accountNames.get(value.account_id)?.currency) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p v-else-if="!problem && !rejection && !unmapped.length" class="px-6 pt-1 pb-5 text-sm text-muted">{{ t('importFlow.reading') }}</p>
    </section>

    <div class="flex flex-wrap items-center justify-between gap-3">
      <UCheckbox v-model="flow.rememberLayout" :label="t('valuationImport.rememberLayout')" class="min-h-11 items-center font-bold" />
      <div class="flex flex-wrap gap-2.5">
        <UButton variant="outline" color="neutral" class="min-h-11 rounded-full px-4.5" @click="emit('cancel')">{{ t('common.cancel') }}</UButton>
        <UButton class="min-h-11 rounded-full px-5 font-extrabold" :disabled="!canContinue" @click="flow.loadReview()">
          {{ t('importFlow.continueToReview') }}
        </UButton>
      </div>
    </div>
  </div>
</template>
