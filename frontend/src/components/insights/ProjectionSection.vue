<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useToast } from '@nuxt/ui/composables'
import type { ProjectionChoices, ProjectionInsight } from '../../api/types'
import { useInsightsStore } from '../../stores/insights'
import { useNetWorthStore } from '../../stores/networth'
import { useCashflowStatsStore } from '../../stores/cashflowStats'
import { HORIZONS, averageSaving, monthsToReach, project, projectionRows } from '../../lib/projection'
import { netWorthProjectionDefinition } from '../../lib/chartDefinitions'
import { addMonths } from '../../lib/cashflow'
import { errorMessage } from '../../lib/errors'
import { formatCurrency, formatCurrencyRounded, formatMonthYear } from '../../lib/format'
import { formatReturn } from '../../lib/benchmark'
import ShareChartButton from '../share/ShareChartButton.vue'

// Where net worth is heading, as designed: today's net worth, plus what you save each month, growing
// at a yearly return compounded monthly — over a horizon you pick, with a target you can set. The
// assumptions are stated and yours to change; a projection, not a forecast.
const props = defineProps<{ projection: ProjectionInsight; showCashflow: boolean }>()

const { t } = useI18n()
const toast = useToast()
const insightsStore = useInsightsStore()
const netWorthStore = useNetWorthStore()
const statsStore = useCashflowStatsStore()

onMounted(() => {
  if (!netWorthStore.current) netWorthStore.fetchAll().catch(() => undefined)
})

const money = (value: number | string) => formatCurrency(value)
const rounded = (value: number) => formatCurrencyRounded(value)

const now = new Date()
const month = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-01`

const horizon = ref<number>(10)
// The card the share action pictures (#176); its controls are left out of the picture.
const section = ref<HTMLElement | null>(null)
const today = computed(() => netWorthStore.current?.net_worth ?? null)

// --- Assumptions: yours when set, else the Cash flow average and the default return.
const cashflowAverage = computed(() => (props.showCashflow ? averageSaving(statsStore.monthly) : null))
const saving = computed(() => (props.projection.saving !== null ? Number(props.projection.saving) : (cashflowAverage.value ?? null)))
const rate = computed(() => Number(props.projection.rate ?? props.projection.default_rate))
const target = computed(() => (props.projection.target === null ? null : Number(props.projection.target)))

const values = computed(() =>
  today.value === null || saving.value === null ? [] : project(today.value, saving.value, rate.value, horizon.value * 12),
)
const reach = computed(() => {
  if (today.value === null || saving.value === null || target.value === null) return undefined
  const months = monthsToReach(today.value, saving.value, rate.value, target.value)
  return months === null ? null : { month: addMonths(month, months), years: Math.floor(months / 12), months: months % 12 }
})

// "6 years and 10 months", "6 years", "10 months".
const reachIn = computed(() => {
  if (!reach.value) return ''
  const years = reach.value.years ? t('insights.projection.years', { count: reach.value.years }, reach.value.years) : ''
  const months = reach.value.months ? t('insights.projection.months', { count: reach.value.months }, reach.value.months) : ''
  return years && months ? t('insights.projection.and', { years, months }) : years || months || t('insights.projection.already')
})

// --- Editing.
const editing = ref(false)
const savingDraft = ref('')
const rateDraft = ref('')
const targetDraft = ref('')
watch(
  () => props.projection,
  (p) => {
    targetDraft.value = p.target === null ? '' : String(Math.round(Number(p.target)))
    savingDraft.value = p.saving === null ? '' : String(Math.round(Number(p.saving)))
    rateDraft.value = (Number(p.rate ?? p.default_rate) * 100).toFixed(1)
  },
  { immediate: true },
)
const parse = (draft: string) => {
  const value = Number(draft.replace(/\s/g, '').replace(',', '.'))
  return draft.trim() === '' || !Number.isFinite(value) ? null : value
}

async function save(choices: Partial<ProjectionChoices>) {
  try {
    await insightsStore.saveProjection(choices)
  } catch (error) {
    toast.add({ title: t('insights.projection.saveFailed'), description: errorMessage(error), color: 'rust' })
  }
}
function saveTarget() {
  const value = parse(targetDraft.value)
  save({ target: value === null ? null : value.toFixed(2) })
}
function saveAssumptions() {
  const savingValue = parse(savingDraft.value)
  const rateValue = parse(rateDraft.value)
  save({
    saving: savingValue === null ? null : savingValue.toFixed(2),
    rate: rateValue === null ? null : (rateValue / 100).toFixed(4),
  }).then(() => (editing.value = false))
}
function useAverage() {
  save({ saving: null })
}

// --- Chart.
const rows = computed(() => (today.value === null ? [] : projectionRows(netWorthStore.history, today.value, month, values.value)))
const definition = computed(() => netWorthProjectionDefinition(rows.value, target.value, rounded, month))
const ticks = computed(() => {
  const years = [...new Set(rows.value.map((row) => row.date.slice(0, 4)))]
  const step = Math.ceil(years.length / 7)
  return years.filter((_, i) => i % step === 0 || i === years.length - 1)
})
const chartLabel = computed(() =>
  today.value === null || !values.value.length
    ? ''
    : t('insights.projection.aria', { today: money(today.value), years: horizon.value, value: money(values.value[values.value.length - 1]!) }),
)
function rowOn(date: string) {
  return rows.value.find((row) => row.date === date)
}
</script>

<template>
  <section ref="section" aria-labelledby="insights-proj" class="neu-surface min-w-0 flex-[1_1_100%] pt-[22px] pb-2">
    <div class="flex flex-wrap items-center justify-between gap-3 px-6">
      <h2 id="insights-proj" class="text-xs font-bold tracking-[0.06em] text-muted uppercase">{{ t('insights.projection.title') }}</h2>
      <div class="flex items-center gap-2" data-share-hide>
        <UToggleGroup
          :aria-label="t('insights.projection.horizon')"
          :items="HORIZONS.map((years) => ({ label: t('insights.projection.years', { count: years }, years), value: years, class: 'rounded-full px-3 py-1.5 text-[13px] font-bold' }))"
          :model-value="horizon"
          color="neutral"
          variant="link"
          active-color="neutral"
          active-variant="soft"
          :ui="{ root: 'flex gap-0.5 rounded-full bg-accented p-[3px]' }"
          @update:model-value="(value: unknown) => typeof value === 'number' && (horizon = value)"
        />
        <ShareChartButton :target="section" :name="t('insights.projection.title')" slug="projection" />
      </div>
    </div>

    <p v-if="today === null" class="px-6 pt-2 pb-4 text-sm text-muted">{{ t('insights.projection.noNetWorth') }}</p>

    <template v-else>
      <div class="flex flex-wrap items-end justify-between gap-6 px-6 pt-2">
        <div>
          <p v-if="values.length" class="font-heading text-[34px] leading-[1.1] font-extrabold">
            {{ rounded(values[values.length - 1]!) }}
            <span class="text-sm font-bold text-muted">{{ t('insights.projection.inYears', { count: horizon }, horizon) }}</span>
          </p>
          <p class="mt-1.5 text-sm text-muted">
            <template v-if="saving !== null">
              {{ t('insights.projection.fromToday', { today: money(today) }) }} ·
              <i18n-t keypath="insights.projection.assumptions" tag="span">
                <template #saving><strong class="text-default">{{ t('insights.projection.savingAMonth', { amount: rounded(saving) }) }}</strong></template>
                <template #rate><strong class="text-default">{{ t('insights.projection.rateAYear', { rate: formatReturn(rate) }) }}</strong></template>
              </i18n-t>
            </template>
            <template v-else>{{ t('insights.projection.noSaving') }}</template>
          </p>
        </div>
        <form class="neu-inset flex flex-wrap items-center gap-2.5 px-3.5 py-3" data-share-hide @submit.prevent="saveTarget">
          <label for="insights-target" class="text-[13px] text-muted">{{ t('insights.projection.reach') }}</label>
          <UInput id="insights-target" v-model="targetDraft" inputmode="numeric" :placeholder="t('insights.projection.targetPlaceholder')" class="w-32" @blur="saveTarget">
            <template #leading><span class="text-sm text-muted">€</span></template>
          </UInput>
          <span v-if="reach" class="text-sm">
            <strong class="text-primary">{{ formatMonthYear(reach.month) }}</strong>
            <span class="text-muted"> · {{ reachIn }}</span>
          </span>
          <span v-else-if="reach === null" class="text-sm text-warning">{{ t('insights.projection.outOfReach') }}</span>
        </form>
      </div>

      <div v-if="editing || saving === null" data-share-hide class="mx-6 mt-4 flex flex-wrap items-center gap-3 text-[13px] text-muted">
        <form class="flex flex-wrap items-center gap-3" @submit.prevent="saveAssumptions">
          <label class="flex items-center gap-1.5">
            {{ t('insights.projection.saving') }}
            <UInput v-model="savingDraft" inputmode="decimal" :placeholder="cashflowAverage === null ? '' : String(Math.round(cashflowAverage))" class="w-28">
              <template #leading><span class="text-sm text-muted">€</span></template>
            </UInput>
            {{ t('insights.projection.aMonth') }}
          </label>
          <label class="flex items-center gap-1.5">
            {{ t('insights.projection.return') }}
            <UInput v-model="rateDraft" inputmode="decimal" class="w-20" />
            {{ t('insights.projection.percentAYear') }}
          </label>
          <UButton type="submit" size="sm">{{ t('insights.projection.apply') }}</UButton>
        </form>
        <UButton v-if="showCashflow && projection.saving !== null && cashflowAverage !== null" variant="link" size="sm" class="font-bold" @click="useAverage">
          {{ t('insights.projection.useAverage', { amount: rounded(cashflowAverage) }) }}
        </UButton>
      </div>

      <div class="flex flex-wrap gap-5 px-6 pt-[18px] text-[13px] text-muted" aria-hidden="true">
        <span class="flex items-center gap-2"><span class="w-4 border-t-[3px] border-primary" />{{ t('insights.projection.netWorth') }}</span>
        <span v-if="values.length" class="flex items-center gap-2"><span class="w-4 border-t-[3px] border-dashed border-primary" />{{ t('insights.projection.projection') }}</span>
        <span v-if="target !== null" class="flex items-center gap-2"><span class="w-4 border-t-2 border-dashed border-warning" />{{ t('insights.projection.yourTarget') }}</span>
      </div>

      <div v-if="rows.length >= 2" class="px-6 pt-2">
        <UChart :definition="definition" :height="260" :aria-label="chartLabel">
          <template #tooltip="{ primaryPoint }">
            <template v-for="row in [rowOn(primaryPoint.datum.date)]" :key="row?.date">
              <div v-if="row" class="flex min-w-44 flex-col gap-1 p-1 text-[13px]">
                <span class="font-extrabold">{{ formatMonthYear(row.date) }}</span>
                <span v-if="row.actual !== null" class="flex justify-between gap-4"><span class="text-muted">{{ t('insights.projection.netWorth') }}</span><strong>{{ rounded(row.actual) }}</strong></span>
                <span v-else-if="row.projected !== null" class="flex justify-between gap-4"><span class="text-muted">{{ t('insights.projection.projection') }}</span><strong>{{ rounded(row.projected) }}</strong></span>
              </div>
            </template>
          </template>
        </UChart>
        <div class="mt-1 flex justify-between pl-16 text-xs text-muted" aria-hidden="true">
          <span v-for="tick in ticks" :key="tick">{{ tick }}</span>
        </div>
      </div>

      <p class="mt-3.5 border-t border-default px-6 pt-3 pb-2.5 text-[13px] text-muted">
        {{ projection.saving === null && showCashflow ? t('insights.projection.savingFromCashflow') : t('insights.projection.savingYours') }} ·
        {{ projection.rate === null ? t('insights.projection.returnDefault') : t('insights.projection.returnYours') }}
        <UButton v-if="!editing && saving !== null" data-share-hide variant="link" size="xs" class="p-0 text-[13px] font-bold" @click="editing = true">{{ t('insights.projection.change') }}</UButton>
        · {{ t('insights.projection.notAForecast') }}
      </p>
    </template>
  </section>
</template>
