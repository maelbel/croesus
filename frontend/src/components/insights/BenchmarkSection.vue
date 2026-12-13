<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useToast } from '@nuxt/ui/composables'
import { useScopeStore } from '../../stores/scope'
import { useInsightsStore } from '../../stores/insights'
import { BENCHMARK_INDEXES, benchmarkRows, benchmarkTicks, formatReturn, gapPoints } from '../../lib/benchmark'
import { benchmarkDefinition } from '../../lib/chartDefinitions'
import { cashflowTab } from '../../lib/cashflowTabs'
import { errorMessage } from '../../lib/errors'
import { formatCurrency, formatCurrencyRounded, formatDesignDay, formatMonthYear } from '../../lib/format'
import type { BenchmarkIndex } from '../../api/types'
import ShareChartButton from '../share/ShareChartButton.vue'

// Performance vs index, as designed: your yearly return next to the same money, paid in on the
// same days, in an index (or at an expected return), over a chart of both and of what was paid in.
const { t } = useI18n()
const toast = useToast()
const store = useInsightsStore()

const comparison = computed(() => store.benchmark)
// The card the share action pictures (#176); its controls are left out of the picture.
const section = ref<HTMLElement | null>(null)
const currency = computed(() => comparison.value?.currency)
const money = (value: number | string) => formatCurrency(value, currency.value)

const scopeStore = useScopeStore()
const load = () => store.fetchBenchmark().catch((error) => toast.add({ title: t('insights.loadFailed'), description: errorMessage(error), color: 'rust' }))
onMounted(load)
// Mine / Household (#206): back to all accounts, as the one chosen may not be in the other scope.
scopeStore.onChange(load)

// The benchmark's name: an index's, the symbol, or "5.0% expected".
const name = computed(() => {
  const c = comparison.value
  if (!c) return ''
  return c.choice.kind === 'rate' ? t('insights.benchmark.expected', { rate: formatReturn(Number(c.choice.rate ?? 0)) }) : c.label
})

// --- The picker: an index, a symbol, or an expected return.
type Pick = BenchmarkIndex | 'symbol' | 'rate'
const picked = ref<Pick>('msci_world')
const symbolDraft = ref('')
const rateDraft = ref('5.0')
const saving = ref(false)
watch(
  () => comparison.value?.choice,
  (choice) => {
    if (!choice) return
    picked.value = choice.kind === 'index' ? (choice.index ?? 'msci_world') : choice.kind
    if (choice.symbol) symbolDraft.value = choice.symbol
    if (choice.rate) rateDraft.value = (Number(choice.rate) * 100).toFixed(1)
  },
  { immediate: true },
)
const pickerItems = computed(() => [
  ...BENCHMARK_INDEXES.map((index) => ({ label: index.label, value: index.key as Pick, suffix: index.symbol })),
  { label: t('insights.benchmark.customSymbol'), value: 'symbol' as Pick, suffix: 'Yahoo Finance' },
  { label: t('insights.benchmark.expectedReturn'), value: 'rate' as Pick, suffix: t('insights.benchmark.perYear') },
])

async function save(choice: Parameters<typeof store.chooseBenchmark>[0]) {
  saving.value = true
  try {
    await store.chooseBenchmark(choice)
  } catch (error) {
    toast.add({ title: t('insights.benchmark.saveFailed'), description: errorMessage(error), color: 'rust' })
  } finally {
    saving.value = false
  }
}

function onPick(value: Pick) {
  picked.value = value
  if (value !== 'symbol' && value !== 'rate') save({ kind: 'index', index: value })
}
function saveSymbol() {
  if (symbolDraft.value.trim()) save({ kind: 'symbol', symbol: symbolDraft.value.trim() })
}
function saveRate() {
  const percent = Number(rateDraft.value.replace(',', '.'))
  if (Number.isFinite(percent)) save({ kind: 'rate', rate: (percent / 100).toFixed(4) })
}

// --- The account filter.
const scopes = computed(() => [
  { label: t('insights.benchmark.allAccounts'), value: 'all' },
  ...(comparison.value?.accounts ?? []).map((account) => ({ label: account.account_name, value: String(account.account_id) })),
])
const scope = computed(() => (comparison.value?.account_id == null ? 'all' : String(comparison.value.account_id)))
function onScope(value: unknown) {
  if (!value || value === scope.value) return
  store.fetchBenchmark(value === 'all' ? null : Number(value)).catch(() => undefined)
}

// --- Figures.
const yours = computed(() => (comparison.value?.yours == null ? null : Number(comparison.value.yours)))
const theirs = computed(() => (comparison.value?.benchmark_return == null ? null : Number(comparison.value.benchmark_return)))
const gap = computed(() => (comparison.value?.gap == null ? null : gapPoints(Number(comparison.value.gap))))
const since = computed(() => (comparison.value?.since ? `${formatDesignDay(comparison.value.since, { short: true })} ${comparison.value.since.slice(0, 4)}` : ''))

// --- Chart.
const rows = computed(() => benchmarkRows(comparison.value))
const definition = computed(() => benchmarkDefinition(rows.value, (value) => formatCurrencyRounded(value, currency.value)))
const ticks = computed(() => benchmarkTicks(rows.value.map((row) => row.date)))
const chartLabel = computed(() => {
  const c = comparison.value
  if (!c?.since) return ''
  return t('insights.benchmark.chartAria', {
    since: since.value,
    value: money(c.value),
    benchmark: c.benchmark_value === null ? '—' : money(c.benchmark_value),
    name: name.value,
    paid: money(c.paid_in),
  })
})
function rowOn(date: string) {
  return rows.value.find((row) => row.date === date)
}
</script>

<template>
  <section ref="section" aria-labelledby="insights-bench" class="neu-surface min-w-0 flex-[1_1_100%] pt-[22px] pb-2">
    <div class="flex flex-wrap items-center justify-between gap-3 px-6">
      <h2 id="insights-bench" class="text-xs font-bold tracking-[0.06em] text-muted uppercase">{{ t('insights.benchmark.title') }}</h2>
      <div class="flex flex-wrap items-center gap-2" data-share-hide>
        <label for="insights-bench-pick" class="text-sm text-muted">{{ t('insights.benchmark.compareWith') }}</label>
        <USelect
          id="insights-bench-pick"
          :model-value="picked"
          :items="pickerItems"
          :loading="saving"
          class="min-w-44 rounded-full font-bold"
          @update:model-value="(value: unknown) => onPick(value as Pick)"
        />
        <form v-if="picked === 'symbol'" class="flex items-center gap-2" @submit.prevent="saveSymbol">
          <UInput v-model="symbolDraft" :placeholder="t('insights.benchmark.symbolPlaceholder')" :aria-label="t('insights.benchmark.customSymbol')" class="w-36" />
          <UButton type="submit" size="sm" :loading="saving">{{ t('insights.benchmark.compare') }}</UButton>
        </form>
        <form v-else-if="picked === 'rate'" class="flex items-center gap-2" @submit.prevent="saveRate">
          <UInput v-model="rateDraft" inputmode="decimal" :aria-label="t('insights.benchmark.expectedReturn')" class="w-20" />
          <span class="text-sm text-muted">{{ t('insights.benchmark.percentPerYear') }}</span>
          <UButton type="submit" size="sm" :loading="saving">{{ t('insights.benchmark.compare') }}</UButton>
        </form>
        <ShareChartButton :target="section" :name="t('insights.benchmark.title')" slug="benchmark" />
      </div>
    </div>

    <template v-if="comparison && comparison.since">
      <div class="flex flex-wrap items-end justify-between gap-5 px-6 pt-2">
        <div>
          <div class="flex flex-wrap items-end gap-7">
            <div>
              <p class="text-[13px] font-bold text-muted">{{ t('insights.benchmark.yourAccounts') }}</p>
              <p class="mt-0.5 font-heading text-[34px] leading-[1.1] font-extrabold">
                {{ yours === null ? '—' : formatReturn(yours, !comparison.yearly) }}
                <span class="text-sm font-bold text-muted">{{ comparison.yearly ? t('insights.benchmark.aYear') : t('insights.benchmark.since', { date: since }) }}</span>
              </p>
            </div>
            <div v-if="theirs !== null">
              <p class="text-[13px] font-bold text-muted">{{ name }}</p>
              <p class="mt-0.5 font-heading text-[34px] leading-[1.1] font-extrabold text-toned">
                {{ formatReturn(theirs, !comparison.yearly) }}
                <span class="text-sm font-bold text-muted">{{ comparison.yearly ? t('insights.benchmark.aYear') : t('insights.benchmark.sameDays') }}</span>
              </p>
            </div>
            <span
              v-if="gap"
              class="mb-1 rounded-full px-2.5 py-1 text-[13px] font-extrabold"
              :class="gap.ahead ? 'bg-primary/12 text-primary' : 'bg-warning/12 text-warning'"
            >
              {{ t(gap.ahead ? 'insights.benchmark.ahead' : 'insights.benchmark.behind', { points: gap.points }) }}
            </span>
          </div>
          <p class="mt-2 text-sm text-muted">
            {{ comparison.yearly ? t('insights.benchmark.howYearly', { date: since }) : t('insights.benchmark.howTotal') }}
          </p>
          <p v-if="Number(comparison.opening) > 0" class="mt-1 text-[13px] text-muted">
            {{ t('insights.benchmark.opening', { amount: money(comparison.opening) }) }}
          </p>
          <p v-if="!comparison.available" class="mt-1 text-[13px] text-warning">{{ t('insights.benchmark.unavailable', { name }) }}</p>
        </div>
        <UToggleGroup
          v-if="comparison.accounts.length > 1"
          data-share-hide
          :aria-label="t('insights.benchmark.accounts')"
          :items="scopes.map((s) => ({ ...s, class: 'rounded-full px-3 py-1.5 text-[13px] font-bold whitespace-nowrap' }))"
          :model-value="scope"
          color="neutral"
          variant="link"
          active-color="neutral"
          active-variant="soft"
          :ui="{ root: 'flex flex-wrap gap-0.5 rounded-full bg-accented p-[3px]' }"
          @update:model-value="onScope"
        />
      </div>

      <div class="flex flex-wrap gap-5 px-6 pt-[18px] text-[13px] text-muted" aria-hidden="true">
        <span class="flex items-center gap-2"><span class="w-4 border-t-[3px] border-primary" />{{ t('insights.benchmark.yourAccounts') }} <strong class="text-default">{{ money(comparison.value) }}</strong></span>
        <span v-if="comparison.benchmark_value !== null" class="flex items-center gap-2">
          <span class="w-4 border-t-[3px] border-chart-benchmark" />{{ t('insights.benchmark.sameMoneyIn', { name }) }} <strong class="text-default">{{ money(comparison.benchmark_value) }}</strong>
        </span>
        <span class="flex items-center gap-2"><span class="w-4 border-t-[3px] border-dashed border-chart-muted" />{{ t('insights.paidIn') }} <strong class="text-default">{{ money(comparison.paid_in) }}</strong></span>
      </div>

      <div v-if="rows.length >= 2" class="px-6 pt-2">
        <UChart :definition="definition" :height="300" :aria-label="chartLabel">
          <template #tooltip="{ primaryPoint }">
            <template v-for="row in [rowOn(primaryPoint.datum.date)]" :key="row?.date">
              <div v-if="row" class="flex min-w-52 flex-col gap-1 p-1 text-[13px]">
                <span class="font-extrabold">{{ formatMonthYear(row.date) }}</span>
                <span class="flex justify-between gap-4"><span class="flex items-center gap-1.5 text-muted"><span class="size-2 rounded-full bg-primary" />{{ t('insights.benchmark.yourAccounts') }}</span><strong>{{ money(row.value) }}</strong></span>
                <span v-if="row.benchmark !== null" class="flex justify-between gap-4"><span class="flex items-center gap-1.5 text-muted"><span class="size-2 rounded-full bg-chart-benchmark" />{{ t('insights.benchmark.inName', { name }) }}</span><strong>{{ money(row.benchmark) }}</strong></span>
                <span class="flex justify-between gap-4"><span class="flex items-center gap-1.5 text-muted"><span class="size-2 rounded-full bg-chart-muted" />{{ t('insights.paidIn') }}</span><strong>{{ money(row.paidIn) }}</strong></span>
              </div>
            </template>
          </template>
        </UChart>
        <div class="mt-1 flex justify-between pl-16 text-xs text-muted" aria-hidden="true">
          <span v-for="(tick, i) in ticks" :key="i">{{ tick }}</span>
        </div>
      </div>

      <p class="mt-3.5 border-t border-default px-6 pt-3 pb-2.5 text-[13px] text-muted">
        <template v-if="comparison.choice.kind === 'rate'">{{ t('insights.benchmark.footRate') }}</template>
        <template v-else-if="comparison.choice.index === 'msci_world'">{{ t('insights.benchmark.footMsci') }}</template>
        <template v-else>{{ t('insights.benchmark.footIndex') }}</template>
      </p>
    </template>

    <div v-else-if="comparison" class="px-6 pt-2 pb-4">
      <p class="text-sm text-muted">{{ t('insights.benchmark.noContributions') }}</p>
      <ULink :to="cashflowTab('transactions')" class="mt-2 inline-block text-sm font-bold text-primary">{{ t('insights.benchmark.goToCashflow') }}</ULink>
    </div>
  </section>
</template>
