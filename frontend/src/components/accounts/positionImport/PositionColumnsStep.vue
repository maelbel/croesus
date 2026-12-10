<script setup lang="ts">
import { computed, onBeforeUnmount, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import type { Currency, PositionCsvLayoutDraft } from '../../../api/types'
import { formatCurrency } from '../../../lib/format'
import { missingPositionChoices, POSITION_COLUMNS, trimNumber } from '../../../lib/positionImport'
import { usePositionImportStore } from '../../../stores/positionImport'
import CsvMappingForm from '../../cashflow/CsvMappingForm.vue'

// Step 2, Columns (CSV only): how to read the broker's file, what each column holds, and how
// Croesus reads it with that, checked live, as for a bank file.
const props = defineProps<{ accountName: string; currency?: Currency }>()
const emit = defineEmits<{ cancel: [] }>()

const { t } = useI18n()
const flow = usePositionImportStore()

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

function updateDraft(value: PositionCsvLayoutDraft) {
  flow.draft = value
}

const note = computed(() => {
  const inspection = flow.inspection
  if (inspection?.saved_layout && inspection.saved_layout_fits) return t('csv.usingSavedLayout')
  if (inspection?.saved_layout) return t('csv.savedLayoutDoesntFit')
  return null
})

const missing = computed(() => (flow.draft ? missingPositionChoices(flow.draft).map((key) => t(key)) : []))
const readHoldings = computed(() => (flow.check?.holdings ?? []).slice(0, PREVIEW_ROWS))
const status = computed(() => {
  const check = flow.check
  if (!check || missing.value.length) return { text: t('importFlow.notReady'), ok: false }
  let text = t('positionImport.holdingsRead', { count: check.holdings.length }, check.holdings.length)
  if (check.rejected_count) text += ` · ${t('importFlow.rowsRejected', { count: check.rejected_count }, check.rejected_count)}`
  return { text, ok: check.rejected_count === 0 }
})
const problem = computed(() => (missing.value.length ? `${t('csv.stillNeeded')} ${missing.value.join(', ')}` : flow.error))
// The first line the settings reject, and why: tells which setting to change.
const rejection = computed(() => (!problem.value && flow.check?.rejected[0]?.reason) || null)
const canContinue = computed(() => flow.check !== null && !missing.value.length && !flow.busy)
const money = (value: string | null) => (value === null ? '—' : formatCurrency(value, props.currency))
</script>

<template>
  <div class="flex flex-col gap-6">
    <CsvMappingForm
      v-if="flow.draft && flow.inspection"
      :model-value="flow.draft"
      :mapping="POSITION_COLUMNS"
      :rows="flow.inspection.rows"
      :column-count="flow.inspection.column_count"
      @update:model-value="updateDraft"
    >
      <template v-if="note" #note>
        <p>{{ note }}</p>
      </template>
    </CsvMappingForm>

    <section aria-labelledby="positions-read-title" class="neu-surface overflow-hidden bg-default">
      <div class="flex flex-wrap items-baseline justify-between gap-3 px-6 pt-4.5 pb-2.5">
        <h2 id="positions-read-title" class="text-lg font-extrabold">{{ t('csv.howCroesusReadsIt') }}</h2>
        <span class="text-[13px] font-bold" :class="status.ok ? 'text-primary' : 'text-warning'">{{ status.text }}</span>
      </div>
      <p v-if="problem" role="status" class="px-6 pt-1 pb-5 text-sm text-warning">{{ problem }}</p>
      <p v-else-if="rejection" role="status" class="px-6 pt-1 pb-3 text-sm text-warning">{{ rejection }}</p>
      <div v-if="!problem && readHoldings.length" class="overflow-x-auto">
        <table class="w-full min-w-140 border-collapse text-sm">
          <thead>
            <tr class="text-left text-xs text-muted">
              <th scope="col" class="px-6 py-2 font-bold">{{ t('positionImport.columnHolding') }}</th>
              <th scope="col" class="px-3 py-2 text-right font-bold">{{ t('positionImport.columnQuantity') }}</th>
              <th scope="col" class="px-3 py-2 text-right font-bold">{{ t('positionImport.columnUnitCost') }}</th>
              <th scope="col" class="px-6 py-2 text-right font-bold">{{ t('positionImport.columnPrice') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(holding, index) in readHoldings" :key="index" class="border-t border-default">
              <td class="px-6 py-2.5">
                {{ holding.name }}
                <span v-if="holding.isin || holding.symbol" class="ml-1 font-mono text-xs text-muted">{{ holding.isin ?? holding.symbol }}</span>
              </td>
              <td class="px-3 py-2.5 text-right whitespace-nowrap">{{ trimNumber(holding.quantity) }}</td>
              <td class="px-3 py-2.5 text-right whitespace-nowrap">{{ money(holding.unit_cost) }}</td>
              <td class="px-6 py-2.5 text-right whitespace-nowrap">{{ money(holding.price) }}</td>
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
