<script setup lang="ts">
import { computed } from 'vue'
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
const top = computed(() => Math.max(1, ...months.value.flatMap((m) => [Number(m.income), Number(m.spending)])))

const bars = computed(() =>
  months.value.map((m) => ({
    key: m.month,
    label: formatMonth(m.month).slice(0, 3),
    income: `${(Number(m.income) / top.value) * 100}%`,
    spending: `${(Number(m.spending) / top.value) * 100}%`,
    title: t('dashboardGrid.incomeVsSpendingBar', {
      month: formatMonth(m.month),
      income: formatCurrency(m.income, currency.value),
      spending: formatCurrency(m.spending, currency.value),
    }),
  })),
)
const ariaLabel = computed(() => bars.value.map((bar) => bar.title).join(' '))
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
    <div v-if="bars.length" role="img" :aria-label="ariaLabel" class="flex min-h-0 flex-1 items-end gap-4">
      <div v-for="bar in bars" :key="bar.key" class="flex h-full min-w-0 flex-1 flex-col items-center gap-2" :title="bar.title">
        <div class="flex min-h-0 w-full flex-1 items-end justify-center gap-1">
          <div class="w-2/5 max-w-7 rounded-[6px_6px_2px_2px] bg-primary" :style="{ height: bar.income }" />
          <div class="w-2/5 max-w-7 rounded-[6px_6px_2px_2px] bg-chart-muted" :style="{ height: bar.spending }" />
        </div>
        <span class="text-xs text-muted">{{ bar.label }}</span>
      </div>
    </div>
  </div>
</template>
