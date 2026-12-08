<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { trendPoints, type TrendPoint } from '../../lib/widgetSources'
import { useTrendPeriod, type Period } from '../../lib/trendPeriod'
import { formatAxisDate, formatCurrency, formatPercent, formatDate, deltaColorClass } from '../../lib/format'

const props = defineProps<{ source?: string; widgetId: string }>()

const { t } = useI18n()

// As designed: a 160px chart under the figure.
const H = 160
const MAX_X_LABELS = 6

const period = useTrendPeriod(props.widgetId)

function cutoffDate(p: Period, latest: Date): Date | null {
  const d = new Date(latest)
  switch (p) {
    case '1D':
      d.setDate(d.getDate() - 1)
      return d
    case '1W':
      d.setDate(d.getDate() - 7)
      return d
    case '1M':
      d.setMonth(d.getMonth() - 1)
      return d
    case 'YTD':
      return new Date(latest.getFullYear(), 0, 1)
    case '1Y':
      d.setFullYear(d.getFullYear() - 1)
      return d
    case 'MAX':
      return null
  }
}

const points = computed(() => (props.source ? trendPoints(props.source) : []))

// Real valuation history, not authored daily/weekly data — a period like 1D or 1W often has
// fewer than 2 points to draw a line from, which the chart below already handles by hiding
// itself rather than showing something misleading.
const filteredPoints = computed<TrendPoint[]>(() => {
  const list = points.value
  if (list.length === 0) return []
  const cutoff = cutoffDate(period.value, new Date(list[list.length - 1].date))
  if (!cutoff) return list
  return list.filter((p) => new Date(p.date) >= cutoff)
})

const chart = computed(() => {
  const list = filteredPoints.value
  const n = list.length
  if (n < 2) return null

  const labelStep = Math.max(1, Math.ceil(n / MAX_X_LABELS))
  const span = ['1D', '1W', '1M'].includes(period.value) ? 'days' : 'months'
  const xLabels = list
    .map((_, i) => i)
    .filter((i) => i % labelStep === 0 || i === n - 1)
    .map((i, k, all) => ({ label: formatAxisDate(list[i]!.date, { span, edge: k === 0 || k === all.length - 1 }) }))
    // Valuations aren't evenly spaced, so two ticks can land in the same month: name it once.
    .filter((label, k, all) => k === 0 || label.label !== all[k - 1].label)

  const latest = list[n - 1]!.value
  const first = list[0]!.value
  // A percent change is only meaningful against a strictly positive baseline — net worth can
  // legitimately be zero or negative early in its history (before enough assets exist to offset
  // a liability, e.g. right after taking out a loan), and dividing by that baseline produces a
  // sign-flipped, wildly oversized ratio (e.g. "-234%") rather than anything a reader could use.
  const ratio = first > 0 ? (latest - first) / first : null

  return { rows: list.map((p) => ({ date: p.date, value: p.value })), xLabels, latest, ratio }
})

</script>

<template>
  <div class="flex flex-col gap-4">
    <div class="flex items-baseline gap-2.5">
      <span class="font-heading text-[34px] leading-[1.1] font-extrabold tracking-tight">{{ formatCurrency(chart?.latest ?? 0) }}</span>
      <span v-if="chart?.ratio != null" class="text-sm font-bold" :class="deltaColorClass(chart.ratio)">{{ formatPercent(chart.ratio) }} · {{ period }}</span>
    </div>
    <template v-if="chart">
      <!-- As designed: no axes or grid, the dates in a row underneath. -->
      <UChart
        type="area"
        :data="chart.rows"
        index="date"
        :categories="[{ key: 'value', label: t('dashboardGrid.trendChartAriaLabel'), color: 'primary' }]"
        :height="H"
        :x-axis="false"
        :y-axis="false"
        :grid="false"
        :legend="false"
        :format="(value: number) => formatCurrency(value)"
        :aria-label="t('dashboardGrid.trendChartAriaLabel')"
      >
        <template #tooltip="{ title, rows }">
          <div class="font-semibold">{{ rows[0]?.value }}</div>
          <div v-if="title" class="text-muted">{{ formatDate(title) }}</div>
        </template>
      </UChart>
      <div class="-mt-2.5 flex justify-between gap-1">
        <span v-for="(l, i) in chart.xLabels" :key="i" class="text-xs text-muted">{{ l.label }}</span>
      </div>
    </template>
  </div>
</template>
