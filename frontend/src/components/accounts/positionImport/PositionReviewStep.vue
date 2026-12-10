<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import type { Account, HoldingChange } from '../../../api/types'
import { formatCurrency } from '../../../lib/format'
import { formatLabel } from '../../../lib/imports'
import { fileSize } from '../../../lib/importFlow'
import { changeText, reviewOrder, trimNumber } from '../../../lib/positionImport'
import { usePositionImportStore } from '../../../stores/positionImport'

// Step 3, Review: every holding in the file and what saving does to it (added, or its quantity and
// unit cost before → after), then the account's holdings that aren't in the file. Those are kept
// unless ticked: nothing is removed by default. What's shown is what Save does, as the server
// plans both the same way.
const props = defineProps<{ account: Account }>()
const emit = defineEmits<{ cancel: [] }>()

const { t } = useI18n()
const flow = usePositionImportStore()

const review = computed(() => flow.review)
const money = (value: string) => formatCurrency(value, props.account.currency)

const fileLine = computed(() => {
  const preview = review.value
  if (!preview || !flow.file) return ''
  return [formatLabel(flow.format === 'csv' ? 'csv' : preview.format), fileSize(flow.file.size), t('importFlow.readOnce')].join(' · ')
})

const cards = computed(() => {
  const preview = review.value
  if (!preview) return []
  return [
    { value: preview.added_count, label: t('positionImport.cardAdded'), hint: t('positionImport.cardAddedHint'), accent: true },
    {
      value: preview.changed_count,
      label: t('positionImport.cardChanged'),
      hint: t('positionImport.cardChangedHint', { count: preview.unchanged_count }, preview.unchanged_count),
      accent: preview.changed_count > 0,
    },
    { value: preview.missing.length, label: t('positionImport.cardMissing'), hint: t('positionImport.cardMissingHint'), accent: false },
    {
      value: preview.rejected_count,
      label: t('importFlow.cardRejected'),
      hint: preview.rejected_count ? t('positionImport.cardRejectedHint') : t('importFlow.cardRejectedNone'),
      accent: false,
    },
  ]
})

const STATUS_CHIP = {
  added: 'border-primary/50 text-primary',
  changed: 'border-warning/50 text-warning',
  unchanged: 'border-accented text-muted',
} as const

const rows = computed(() =>
  reviewOrder(review.value?.holdings ?? []).map((holding: HoldingChange) => ({
    holding,
    quantity: changeText(holding.previous_quantity, holding.quantity),
    unitCost: changeText(holding.previous_unit_cost, holding.unit_cost, money),
  })),
)

const changes = computed(() => (review.value ? review.value.added_count + review.value.changed_count + flow.removeIds.length : 0))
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
      <UButton variant="outline" color="neutral" class="min-h-11 rounded-full px-4" @click="flow.start(account.id)">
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

    <section aria-labelledby="positions-holdings-title" class="neu-surface overflow-hidden bg-default">
      <h2 id="positions-holdings-title" class="border-b border-default px-5 py-4 text-lg font-extrabold">{{ t('positionImport.holdingsTitle') }}</h2>
      <div class="overflow-x-auto">
        <table class="w-full min-w-190 border-collapse text-sm">
          <thead>
            <tr class="text-left text-xs text-muted">
              <th scope="col" class="px-5 py-2.5 font-bold">{{ t('importFlow.columnStatus') }}</th>
              <th scope="col" class="px-3 py-2.5 font-bold">{{ t('positionImport.columnHolding') }}</th>
              <th scope="col" class="px-3 py-2.5 text-right font-bold">{{ t('positionImport.columnQuantity') }}</th>
              <th scope="col" class="px-5 py-2.5 text-right font-bold">{{ t('positionImport.columnUnitCost') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="({ holding, quantity, unitCost }, index) in rows"
              :key="index"
              :data-status="holding.status"
              class="border-t border-default"
              :class="holding.status === 'unchanged' ? 'text-muted' : ''"
            >
              <td class="px-5 py-3">
                <span class="inline-block rounded-full border px-2.5 py-0.5 text-xs font-extrabold whitespace-nowrap" :class="STATUS_CHIP[holding.status]">
                  {{ t(`positionImport.status_${holding.status}`) }}
                </span>
              </td>
              <td class="px-3 py-3">
                <p class="font-semibold">{{ holding.name }}</p>
                <p class="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted">
                  <span v-if="holding.isin" class="font-mono">{{ holding.isin }}</span>
                  <span v-if="holding.symbol" class="font-mono">{{ holding.symbol }}</span>
                  <span v-if="holding.matched_by">{{ t(`positionImport.matchedBy_${holding.matched_by}`) }}</span>
                  <span v-if="holding.unpriced" class="font-bold text-warning">{{ t('positionImport.unpriced') }}</span>
                </p>
              </td>
              <td class="px-3 py-3 text-right whitespace-nowrap">
                <template v-if="quantity.before !== null">
                  <span class="text-muted line-through">{{ quantity.before }}</span> →
                </template>
                <span :class="quantity.before !== null ? 'font-extrabold' : ''">{{ quantity.after }}</span>
              </td>
              <td class="px-5 py-3 text-right whitespace-nowrap">
                <template v-if="unitCost.before !== null">
                  <span class="text-muted line-through">{{ unitCost.before }}</span> →
                </template>
                <span :class="unitCost.before !== null ? 'font-extrabold' : ''">{{ unitCost.after }}</span>
                <p v-if="holding.unit_cost_from_price" class="text-xs text-muted">{{ t('positionImport.costFromPrice') }}</p>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <section v-if="review.missing.length" aria-labelledby="positions-missing-title" class="neu-surface bg-default px-6 py-5">
      <h2 id="positions-missing-title" class="text-lg font-extrabold">{{ t('positionImport.missingTitle') }}</h2>
      <p class="mt-1 mb-3 text-sm text-muted">{{ t('positionImport.missingHint') }}</p>
      <ul class="m-0 flex list-none flex-col gap-1 p-0">
        <li v-for="missing in review.missing" :key="missing.asset_id">
          <UCheckbox
            :model-value="flow.removeIds.includes(missing.asset_id)"
            :label="t('positionImport.removeHolding', { name: missing.name })"
            :description="[missing.isin ?? missing.symbol, t('positionImport.quantityHeld', { quantity: trimNumber(missing.quantity) })].filter(Boolean).join(' · ')"
            class="min-h-11 items-center"
            @update:model-value="flow.toggleRemove(missing.asset_id, $event === true)"
          />
        </li>
      </ul>
    </section>

    <section v-if="review.rejected.length" aria-labelledby="positions-rejected-title" class="neu-inset px-5 py-4">
      <h2 id="positions-rejected-title" class="text-sm font-extrabold">{{ t('positionImport.rejectedTitle') }}</h2>
      <ul class="mt-1.5 mb-0 pl-5 font-mono text-[13px] text-toned">
        <li v-for="(rejected, index) in review.rejected" :key="index">{{ rejected.reason }}</li>
      </ul>
    </section>

    <UAlert v-if="flow.error" color="rust" variant="subtle" icon="i-lucide-circle-x" :title="t('importFlow.saveFailed')" :description="flow.error" />

    <div class="flex flex-wrap items-center justify-end gap-2.5 pt-1">
      <UButton v-if="flow.format === 'csv'" variant="ghost" color="neutral" class="min-h-11 rounded-full px-4" @click="flow.backToColumns()">
        {{ t('importFlow.backToColumns') }}
      </UButton>
      <UButton variant="outline" color="neutral" class="min-h-11 rounded-full px-4.5" @click="emit('cancel')">{{ t('common.cancel') }}</UButton>
      <UButton class="min-h-11 rounded-full px-5 font-extrabold" :disabled="changes === 0" :loading="flow.busy" @click="flow.save()">
        {{ changes ? t('positionImport.save', { count: changes }, changes) : t('positionImport.nothingToSave') }}
      </UButton>
    </div>
  </div>
</template>
