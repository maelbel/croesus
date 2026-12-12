<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useAccountsStore } from '../stores/accounts'
import { useValuationsStore } from '../stores/valuations'
import { useNetWorthStore } from '../stores/networth'
import { useFxRatesStore } from '../stores/fxRates'
import { accountTypeLabel, type AccountType } from '../api/types'
import { compositionDefinition } from '../lib/chartDefinitions'
import { formatCurrencyRounded, formatDate } from '../lib/format'

const { t } = useI18n()
const accountsStore = useAccountsStore()
const valuationsStore = useValuationsStore()
const netWorthStore = useNetWorthStore()
const fxRatesStore = useFxRatesStore()

const HEIGHT = 210
const MAX_X_LABELS = 10

/** Forward-filled value of one account as of `date` — the same convention the
 * backend's own net-worth history uses (last known valuation, carried forward). */
function valueAsOf(accountId: number, date: string): number {
  const list = valuationsStore.byAccount.get(accountId)
  if (!list) return 0
  let value = 0
  for (const valuation of list) {
    if (valuation.date <= date) value = Number(valuation.value)
    else break
  }
  return value
}

const chart = computed(() => {
  const dates = netWorthStore.history.map((h) => h.date)
  const n = dates.length
  if (n < 2) return null

  // valueAsOf() is in the account's own currency — convert before summing across accounts, same
  // as AccountsPage.vue/LiabilitiesPage.vue, or a foreign-currency account throws off both the
  // stacked totals here and their comparison against the (correctly converted) liabilities line.
  function accountsForType(type: string) {
    return accountsStore.visibleAccounts
      .filter((a) => a.type === type)
      .reduce((sum, a) => sum + fxRatesStore.convert(valueAsOf(a.id, dates[n - 1]), a.currency), 0)
  }
  // Compute each type's total once and sort off that, rather than calling
  // accountsForType() (an O(accounts) scan) from inside the comparator,
  // where it'd rerun on every comparison.
  const typesPresent = [...new Set(accountsStore.visibleAccounts.map((a) => a.type))]
  const latestTotalByType = new Map(typesPresent.map((type) => [type, accountsForType(type)]))
  const typeOrder = [...typesPresent].sort(
    (a, b) => latestTotalByType.get(b)! - latestTotalByType.get(a)!,
  )

  const totalsByDate = dates.map((date) =>
    typeOrder.reduce(
      (byType, type) => {
        byType[type] = accountsStore.visibleAccounts
          .filter((a) => a.type === type)
          .reduce((sum, a) => sum + fxRatesStore.convert(valueAsOf(a.id, date), a.currency), 0)
        return byType
      },
      {} as Record<string, number>,
    ),
  )

  const bands = typeOrder.map((type, idx) => ({ key: type, label: accountTypeLabel(type as AccountType), color: `var(--band-${(idx % 6) + 1})` }))
  const rows = dates.map((date, i) => ({ date, values: totalsByDate[i]!, liabilities: netWorthStore.history[i]!.total_liabilities }))

  const labelStep = Math.max(1, Math.ceil(n / MAX_X_LABELS))
  const xLabels = dates.map((date) => formatDate(date)).filter((_, i) => i % labelStep === 0 || i === n - 1)

  return { bands, rows, xLabels, definition: compositionDefinition(rows, bands) }
})

// Richest-to-thinnest band reads top-to-bottom in the tooltip, matching the stack itself.
function tooltipFor(row: { date: string; values: Record<string, number>; liabilities: number }) {
  const bands = chart.value?.bands ?? []
  return {
    date: formatDate(row.date),
    rows: [...bands].reverse().map((band) => ({ label: band.label, fill: band.color, value: row.values[band.key] ?? 0 })),
    total: Object.values(row.values).reduce((a, b) => a + b, 0),
    liabilities: row.liabilities,
  }
}
</script>

<template>
  <div v-if="chart" class="flex flex-col gap-7">
    <UChart :definition="chart.definition" :height="HEIGHT" :aria-label="t('compositionChart.ariaLabel')">
      <template #tooltip="{ primaryPoint }">
        <div v-if="'liabilities' in primaryPoint.datum" class="flex w-max flex-col gap-1.5 p-2 text-[12.5px]">
          <template v-for="tip in [tooltipFor(primaryPoint.datum)]" :key="tip.date">
            <span class="font-heading text-[13px] font-extrabold">{{ tip.date }}</span>
            <span v-for="row in tip.rows" :key="row.label" class="flex items-center justify-between gap-4">
              <span class="flex min-w-0 items-center gap-1.5 text-muted">
                <span class="block h-2.5 w-2.5 flex-none" :style="{ background: row.fill }" />
                <span class="truncate">{{ row.label }}</span>
              </span>
              <span class="flex-none font-semibold">{{ formatCurrencyRounded(row.value) }}</span>
            </span>
            <span class="flex items-center justify-between gap-4 border-t border-default pt-1.5 text-muted">
              <span class="flex items-center gap-1.5">
                <span class="block h-[2.5px] w-2.5 flex-none" style="background: var(--ui-rust)" />
                {{ t('compositionChart.liabilitiesLegend') }}
              </span>
              <span class="font-semibold">{{ formatCurrencyRounded(tip.liabilities) }}</span>
            </span>
            <span class="flex items-center justify-between gap-4 font-bold">
              <span>{{ t('compositionChart.totalLabel') }}</span>
              <span>{{ formatCurrencyRounded(tip.total) }}</span>
            </span>
          </template>
        </div>
      </template>
    </UChart>
    <div class="flex justify-between gap-1">
      <span v-for="(label, i) in chart.xLabels" :key="i" class="text-[10px] text-muted">{{ label }}</span>
    </div>
    <div class="flex flex-wrap gap-4.5 text-[13.5px] text-muted">
      <span v-for="band in chart.bands" :key="band.key" class="flex items-center gap-1.5">
        <span class="block h-2.5 w-2.5" :style="{ background: band.color }" />
        {{ band.label }}
      </span>
      <span class="flex items-center gap-1.5">
        <span class="block h-[2.5px] w-4.5" style="background: var(--ui-rust)" />
        {{ t('compositionChart.liabilitiesLegend') }}
      </span>
    </div>
  </div>
  <div v-else class="flex h-full min-h-[150px] items-center justify-center text-center text-[13.5px] text-muted">
    {{ t('compositionChart.insufficientData') }}
  </div>
</template>
