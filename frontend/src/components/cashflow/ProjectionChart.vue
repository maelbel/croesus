<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import type { Currency, Upcoming } from '../../api/types'
import { buildLineChart } from '../../lib/svgChart'
import { formatCurrency, formatDate } from '../../lib/format'

const props = defineProps<{ upcoming: Upcoming; currency?: Currency }>()
const { t } = useI18n()

const W = 760
const H = 180
const TOP = 12
const BASE = 168

const chart = computed(() =>
  buildLineChart(
    props.upcoming.projection.map((day) => Number(day.balance)),
    { width: W, top: TOP, base: BASE, includeZeroBaseline: true, padX: 8 },
  ),
)

const lowestPoint = computed(() => {
  const lowest = props.upcoming.lowest
  if (!chart.value || !lowest) return null
  const index = props.upcoming.projection.findIndex((day) => day.date === lowest.date)
  return index >= 0 ? chart.value.points[index] : null
})

// Where 0 sits on the y axis (the chart always keeps 0 in view).
const zeroY = computed(() => {
  const values = props.upcoming.projection.map((day) => Number(day.balance))
  const max = Math.max(...values, 1)
  const min = Math.min(...values, 0)
  return BASE - ((0 - min) / Math.max(max - min, 1)) * (BASE - TOP)
})

const xLabels = computed(() => {
  const days = props.upcoming.projection
  if (days.length < 2) return []
  return [0, 0.25, 0.5, 0.75, 1].map((f) => formatDate(days[Math.round(f * (days.length - 1))]!.date))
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
  <div v-if="chart" class="flex flex-col gap-2">
    <svg :viewBox="`0 0 ${W} ${H}`" width="100%" class="block" role="img" :aria-label="ariaLabel">
      <title>{{ ariaLabel }}</title>
      <defs>
        <linearGradient id="projection-grad" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="var(--ui-primary)" stop-opacity="0.22" />
          <stop offset="100%" stop-color="var(--ui-primary)" stop-opacity="0" />
        </linearGradient>
      </defs>
      <polygon :points="chart.area" fill="url(#projection-grad)" />
      <line :x1="0" :x2="W" :y1="zeroY" :y2="zeroY" stroke="var(--ui-border-accented)" stroke-width="1" stroke-dasharray="4 4" />
      <polyline :points="chart.line" fill="none" stroke="var(--ui-primary)" stroke-width="2.2" stroke-linejoin="round" stroke-linecap="round" />
      <circle v-if="lowestPoint" :cx="lowestPoint.x" :cy="lowestPoint.y" r="5" fill="var(--ui-error)" stroke="var(--ui-bg)" stroke-width="3" />
    </svg>
    <div class="flex justify-between gap-1" aria-hidden="true">
      <span v-for="(label, i) in xLabels" :key="i" class="text-[11px] text-muted">{{ label }}</span>
    </div>
  </div>
</template>
