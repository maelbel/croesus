<script setup lang="ts">
import { computed, onBeforeUnmount, ref, useTemplateRef, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useCashflowStatsStore } from '../../stores/cashflowStats'
import { formatCurrency, formatCurrencyRounded, formatMonth } from '../../lib/format'

defineProps<{ source?: string }>()

const { t } = useI18n()
const statsStore = useCashflowStatsStore()

// The complete months (the running one would always look like a dip), from the first one with
// any money in or out: months before the ledger starts aren't zero, just unknown.
const months = computed(() => {
  const complete = statsStore.monthly?.months.slice(0, -1) ?? []
  const first = complete.findIndex((m) => Number(m.income) > 0 || Number(m.spending) > 0)
  return first === -1 ? [] : complete.slice(first)
})
const currency = computed(() => statsStore.monthly?.currency)
const rows = computed(() =>
  months.value.map((m) => ({ month: formatMonth(m.month).slice(0, 3), income: Number(m.income), spending: Number(m.spending) })),
)
const ariaLabel = computed(() =>
  months.value
    .map((m) =>
      t('dashboardGrid.incomeVsSpendingBar', {
        month: formatMonth(m.month),
        income: formatCurrency(m.income, currency.value),
        spending: formatCurrency(m.spending, currency.value),
      }),
    )
    .join(' '),
)

// The bars fill whatever height the widget's cell leaves under the legend.
const box = useTemplateRef<HTMLElement>('box')
const height = ref(0)
let observer: ResizeObserver | undefined
// The box only exists once the months have loaded.
watch(box, (element) => {
  observer?.disconnect()
  if (!element || typeof ResizeObserver === 'undefined') return
  observer = new ResizeObserver(([entry]) => (height.value = Math.floor(entry!.contentRect.height)))
  observer.observe(element)
})
onBeforeUnmount(() => observer?.disconnect())
</script>

<template>
  <div class="flex h-full flex-col gap-5">
    <div class="flex flex-wrap gap-4 text-[13px] text-muted">
      <span class="flex items-center gap-1.5"><span class="size-2.5 rounded-[3px] bg-primary" />{{ t('dashboardGrid.income') }}</span>
      <span class="flex items-center gap-1.5"><span class="size-2.5 rounded-[3px] bg-chart-muted" />{{ t('dashboardGrid.spending') }}</span>
      <span v-if="statsStore.monthly?.average_spending" class="ml-auto">
        {{ t('dashboardGrid.averageSpending', { amount: formatCurrencyRounded(statsStore.monthly.average_spending, currency) }) }}
      </span>
    </div>
    <div v-if="rows.length" ref="box" class="min-h-0 flex-1">
      <UChart
        v-if="height > 0"
        type="bar"
        :data="rows"
        index="month"
        :categories="[
          { key: 'income', label: t('dashboardGrid.income'), color: 'primary' },
          { key: 'spending', label: t('dashboardGrid.spending'), color: 'var(--app-chart-muted)' },
        ]"
        :height="height"
        :y-axis="false"
        :grid="false"
        :legend="false"
        :format="(value: number) => formatCurrency(value, currency)"
        :aria-label="ariaLabel"
      />
    </div>
  </div>
</template>
