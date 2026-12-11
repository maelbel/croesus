<script setup lang="ts">
import { computed, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import type { Account, IncomePeriod } from '../../api/types'
import { formatCurrency, formatDate, formatSignedCurrency } from '../../lib/format'
import { useOperationImportStore } from '../../stores/operationImport'

// An investment account's income and costs, from its broker history: dividends, interest, fees,
// taxes and realized gains (sales against their PRU), over the last 12 months and since the first
// operation. Shown only once the account has operations.
const props = defineProps<{ account: Account }>()

const { t } = useI18n()
const store = useOperationImportStore()

watch(
  () => props.account.id,
  (id) => void store.fetchIncomeCosts(id).catch(() => undefined),
  { immediate: true },
)

const figures = computed(() => store.incomeCosts[props.account.id] ?? null)
const money = (value: string) => formatCurrency(value, props.account.currency)
const signed = (value: string) => formatSignedCurrency(Number(value), props.account.currency)

const ROWS = [
  { key: 'dividends', sign: 1 },
  { key: 'interest', sign: 1 },
  { key: 'realized_gains', sign: 1 },
  { key: 'fees', sign: -1 },
  { key: 'taxes', sign: -1 },
] as const

const rows = computed(() => {
  const data = figures.value
  if (!data) return []
  return ROWS.map(({ key, sign }) => ({
    key,
    label: t(`accounts.income_${key}`),
    values: [data.last_12_months, data.since_start].map((period: IncomePeriod) => {
      const value = period[key]
      if (sign < 0) return Number(value) ? signed(String(-Number(value))) : money('0')
      return key === 'realized_gains' ? signed(value) : money(value)
    }),
  }))
})
const unpriced = computed(() => figures.value?.since_start.unpriced_sales ?? 0)
</script>

<template>
  <section v-if="figures?.first_operation" aria-labelledby="account-income-title">
    <h3 id="account-income-title" class="mb-1.5 text-[15px] font-extrabold">{{ t('accounts.incomeTitle') }}</h3>
    <table class="w-full border-collapse text-sm">
      <thead>
        <tr class="text-left text-xs text-muted">
          <th scope="col" class="py-1.5 font-bold"><span class="sr-only">{{ t('accounts.incomeWhat') }}</span></th>
          <th scope="col" class="py-1.5 text-right font-bold">{{ t('accounts.incomeLast12Months') }}</th>
          <th scope="col" class="py-1.5 text-right font-bold">{{ t('accounts.incomeSince', { date: formatDate(figures.first_operation) }) }}</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="row.key" :data-row="row.key" class="border-t border-default">
          <th scope="row" class="py-2 text-left font-normal">{{ row.label }}</th>
          <td v-for="(value, index) in row.values" :key="index" class="py-2 text-right font-bold whitespace-nowrap">{{ value }}</td>
        </tr>
      </tbody>
    </table>
    <p v-if="unpriced" class="mt-1.5 text-[13px] text-muted">{{ t('accounts.unpricedSales', { count: unpriced }, unpriced) }}</p>
  </section>
</template>
