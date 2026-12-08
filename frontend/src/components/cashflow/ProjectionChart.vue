<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import type { Currency, Upcoming } from '../../api/types'
import { buildLineChart } from '../../lib/svgChart'
import { formatCurrency, formatDate, formatDesignDay } from '../../lib/format'

const props = defineProps<{ upcoming: Upcoming; currency?: Currency }>()
const { t } = useI18n()

// As designed: a 220px chart that stretches to the card's width, the zero line dashed near its foot.
const W = 1000
const H = 220
const TOP = 20
const BASE = 200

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
  <div v-if="chart">
    <div class="relative h-[220px]">
      <svg :viewBox="`0 0 ${W} ${H}`" width="100%" :height="H" preserveAspectRatio="none" class="block" role="img" :aria-label="ariaLabel">
        <title>{{ ariaLabel }}</title>
        <polygon :points="chart.area" fill="var(--ui-primary)" fill-opacity="0.1" />
        <line :x1="0" :x2="W" :y1="zeroY" :y2="zeroY" stroke="var(--ui-border-accented)" stroke-width="1" stroke-dasharray="4 4" vector-effect="non-scaling-stroke" />
        <polyline :points="chart.line" fill="none" stroke="var(--ui-primary)" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round" vector-effect="non-scaling-stroke" />
      </svg>
      <!-- Drawn outside the stretched svg so they keep their shape: the lowest point, and €0 on its line. -->
      <span
        v-if="lowestPoint"
        aria-hidden="true"
        class="absolute -mt-1.5 -ml-1.5 size-3 rounded-full bg-rust ring-4 ring-(--ui-bg-elevated)"
        :style="{ left: `${(lowestPoint.x / W) * 100}%`, top: `${lowestPoint.y}px` }"
      />
      <span aria-hidden="true" class="absolute right-0 bg-elevated pl-1.5 text-[11px] text-muted" :style="{ top: `${zeroY - 10}px` }">
        {{ formatCurrency(0, currency).replace(/[.,]00/, '') }}
      </span>
    </div>
    <div class="mt-2 flex justify-between gap-1 text-xs text-muted" aria-hidden="true">
      <span v-for="(label, i) in xLabels" :key="i">{{ label }}</span>
    </div>
  </div>
</template>
