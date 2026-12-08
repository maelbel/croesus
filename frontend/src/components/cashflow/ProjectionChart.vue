<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import type { Currency, Upcoming } from '../../api/types'
import { projectionDefinition } from '../../lib/chartDefinitions'
import { formatCurrency, formatDate, formatDesignDay } from '../../lib/format'

const props = defineProps<{ upcoming: Upcoming; currency?: Currency }>()
const { t } = useI18n()

// As designed: a 220px chart that stretches to the card's width, the zero line dashed near its foot
// and the lowest day marked in red.
const rows = computed(() => props.upcoming.projection.map((day) => ({ date: day.date, balance: Number(day.balance) })))
const definition = computed(() => projectionDefinition(rows.value, props.upcoming.lowest?.date))

const xLabels = computed(() => {
  const days = props.upcoming.projection
  if (days.length < 2) return []
  return [0, 0.25, 0.5, 0.75, 1].map((f) => formatDesignDay(days[Math.round(f * (days.length - 1))]!.date, { short: true }))
})

const ariaLabel = computed(() => {
  const lowest = props.upcoming.lowest
  if (!lowest) return t('upcoming.chartAriaLabel')
  return t('upcoming.chartAriaLabelLowest', {
    amount: formatCurrency(lowest.balance, props.currency),
    date: formatDate(lowest.date),
  })
})
</script>

<template>
  <div v-if="rows.length >= 2">
    <UChart :definition="definition" :height="220" :aria-label="ariaLabel">
      <template #tooltip="{ primaryPoint }">
        <div class="font-semibold">{{ formatCurrency(primaryPoint.datum.balance, currency) }}</div>
        <div class="text-muted">{{ formatDate(primaryPoint.datum.date) }}</div>
      </template>
    </UChart>
    <div class="mt-2 flex justify-between gap-1 text-xs text-muted" aria-hidden="true">
      <span v-for="(label, i) in xLabels" :key="i">{{ label }}</span>
    </div>
  </div>
</template>
