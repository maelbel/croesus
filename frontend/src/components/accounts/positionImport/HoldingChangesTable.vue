<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import type { Currency, HoldingChange } from '../../../api/types'
import { formatCurrency } from '../../../lib/format'
import { changeText, reviewOrder } from '../../../lib/positionImport'

// Holdings and what saving does to each (added, or its quantity and unit cost before → after):
// a positions file's review, and the review of holdings computed from the operations ledger.
const props = defineProps<{ holdings: HoldingChange[]; currency: Currency }>()

const { t } = useI18n()
const money = (value: string) => formatCurrency(value, props.currency)

const STATUS_CHIP = {
  added: 'border-primary/50 text-primary',
  changed: 'border-warning/50 text-warning',
  unchanged: 'border-accented text-muted',
} as const

const rows = computed(() =>
  reviewOrder(props.holdings).map((holding: HoldingChange) => ({
    holding,
    quantity: changeText(holding.previous_quantity, holding.quantity),
    unitCost: changeText(holding.previous_unit_cost, holding.unit_cost, money),
  })),
)
</script>

<template>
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
</template>
