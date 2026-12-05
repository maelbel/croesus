<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useBudgetStore } from '../../stores/budget'
import { formatCurrency, formatDate } from '../../lib/format'
import { affordability, pace, parseAmount } from '../../lib/recurring'

const { t } = useI18n()
const budgetStore = useBudgetStore()
const failed = ref(false)

onMounted(async () => {
  try {
    await budgetStore.fetchLeftToSpend()
  } catch {
    failed.value = true
  }
})

const data = computed(() => budgetStore.leftToSpend)
const currency = computed(() => data.value?.currency)
const money = (value: string | number) => formatCurrency(value, currency.value)
const percent = (ratio: number) => `${Math.round(Math.min(ratio, 1) * 100)}%`
// UProgress takes 0-100; an overspent budget fills the bar.
const toProgress = (ratio: number) => Math.round(Math.min(Math.max(ratio, 0), 1) * 100)
const monthPace = computed(() => (data.value ? pace(data.value) : null))

const sides = computed(() => {
  const d = data.value
  if (!d) return []
  return [
    {
      key: 'budget' as const,
      label: t('leftToSpend.budgetAllows'),
      amount: d.budget_left,
      detail:
        d.budget_total !== null
          ? t('leftToSpend.budgetExplained', { budget: money(d.budget_total), spent: money(d.spent ?? 0) })
          : t('leftToSpend.noBudget'),
    },
    {
      key: 'cash' as const,
      label: t('leftToSpend.cashAllows'),
      amount: d.cash_left,
      detail:
        d.balance !== null
          ? t('leftToSpend.cashExplained', { balance: money(d.balance), bills: money(d.bills_before_payday) })
          : t('leftToSpend.noBalance'),
    },
  ]
})

const afford = ref('')
const affordResult = computed(() => {
  const amount = parseAmount(afford.value)
  if (amount === null || !data.value) return null
  return affordability(amount, data.value)
})
const affordMessage = computed(() => {
  const result = affordResult.value
  if (result?.status === 'yes') return t('leftToSpend.affordYes', { remaining: money(result.remaining), perDay: money(result.perDay) })
  if (result?.status === 'no') return t('leftToSpend.affordNo', { amount: money(result.shortBy) })
  return null
})
</script>

<template>
  <section v-if="data && !failed" aria-labelledby="left-to-spend-title" class="neu-surface flex flex-col gap-5 bg-default p-5">
    <div class="flex flex-wrap items-start justify-between gap-6">
      <div class="flex min-w-0 flex-col gap-1">
        <h2 id="left-to-spend-title" class="text-xs font-bold tracking-wider text-muted uppercase">{{ t('leftToSpend.title') }}</h2>
        <template v-if="data.left !== null">
          <p class="font-heading text-[40px] leading-tight font-extrabold" :class="Number(data.left) < 0 ? 'text-rust' : ''">
            {{ money(data.left) }}
          </p>
          <p class="text-[15px] text-toned">
            {{ t(data.payday_is_income ? 'leftToSpend.untilPayday' : 'leftToSpend.untilMonthEnd', { date: formatDate(data.payday) }) }}
            ·
            <strong class="text-default">{{ t('leftToSpend.perDay', { amount: money(data.per_day ?? 0) }) }}</strong>
            {{ t('leftToSpend.forDays', { count: data.days_until_payday }, data.days_until_payday) }}
          </p>
        </template>
        <p v-else class="max-w-prose text-sm text-muted">
          {{ t('leftToSpend.nothingYet') }}
          <ULink to="/settings" class="font-bold text-primary">{{ t('leftToSpend.setBudget') }}</ULink>
        </p>
      </div>

      <div v-if="data.left !== null" class="grid min-w-[260px] flex-1 grid-cols-1 gap-3 sm:max-w-md sm:grid-cols-2">
        <div
          v-for="side in sides"
          :key="side.key"
          class="neu-inset flex flex-col gap-1 p-3"
          :class="data.limited_by === side.key ? 'ring-1 ring-primary/60' : ''"
        >
          <div class="flex items-start justify-between gap-2">
            <span class="text-xs text-muted">{{ side.label }}</span>
            <UBadge v-if="data.limited_by === side.key" :label="t('leftToSpend.used')" color="primary" variant="subtle" size="sm" class="flex-none" />
          </div>
          <span class="text-lg font-extrabold">{{ side.amount !== null ? money(side.amount) : '—' }}</span>
          <span class="text-xs text-muted">{{ side.detail }}</span>
        </div>
      </div>
    </div>

    <div v-if="monthPace" class="flex flex-col gap-2">
      <div class="flex flex-wrap justify-between gap-2 text-[13px]">
        <span class="font-bold">{{ t('leftToSpend.paceUsed', { percent: percent(monthPace.used) }) }}</span>
        <span class="text-muted">{{ t('leftToSpend.paceElapsed', { percent: percent(monthPace.elapsed) }) }}</span>
      </div>
      <!-- The mark shows where even spending would be; UProgress has no marker of its own. -->
      <div class="relative">
        <UProgress
          :model-value="toProgress(monthPace.used)"
          :color="monthPace.ahead ? 'rust' : 'primary'"
          size="md"
          :aria-label="t(monthPace.ahead ? 'leftToSpend.paceAhead' : 'leftToSpend.paceOnTrack', { used: percent(monthPace.used), elapsed: percent(monthPace.elapsed) })"
        />
        <span aria-hidden="true" class="absolute -inset-y-1 w-0.5 rounded bg-inverted" :style="{ left: percent(monthPace.elapsed) }" />
      </div>
      <p class="text-[13px] text-muted">{{ t(monthPace.ahead ? 'leftToSpend.paceAheadHint' : 'leftToSpend.paceOnTrackHint') }}</p>
    </div>

    <div class="flex flex-wrap items-start gap-5">
      <div v-if="data.lines.length" class="flex min-w-0 flex-[999_1_360px] flex-col gap-3">
        <div class="flex items-baseline justify-between gap-3">
          <h3 class="text-[15px] font-extrabold">{{ t('leftToSpend.byEnvelope') }}</h3>
          <ULink to="/envelopes" class="text-sm font-bold text-primary">{{ t('router.envelopes.title') }}</ULink>
        </div>
        <div v-for="line in data.lines" :key="line.envelope_id ?? 'else'" class="flex flex-col gap-1.5">
          <div class="flex justify-between gap-3 text-sm">
            <span class="font-bold">{{ line.envelope_id === null ? t('leftToSpend.everythingElse') : line.name }}</span>
            <span class="font-bold" :class="Number(line.left) < 0 ? 'text-rust' : ''">
              {{ t(Number(line.left) < 0 ? 'leftToSpend.lineOver' : 'leftToSpend.lineLeft', { amount: money(Math.abs(Number(line.left))) }) }}
            </span>
          </div>
          <UProgress
            :model-value="Number(line.budget) > 0 ? toProgress(Number(line.spent) / Number(line.budget)) : 0"
            :color="Number(line.left) < 0 ? 'rust' : 'primary'"
            size="sm"
            :aria-label="t('leftToSpend.lineSpent', { spent: money(line.spent), budget: money(line.budget) })"
          />
          <span class="text-xs text-muted">{{ t('leftToSpend.lineSpent', { spent: money(line.spent), budget: money(line.budget) }) }}</span>
        </div>
      </div>

      <div v-if="data.left !== null" class="neu-inset flex min-w-0 flex-[1_1_260px] flex-col gap-3 p-4">
        <UFormField :label="t('leftToSpend.affordTitle')" :ui="{ label: 'font-extrabold' }">
          <UInput v-model="afford" inputmode="decimal" :placeholder="t('leftToSpend.affordPlaceholder')" class="w-full" />
        </UFormField>
        <UAlert
          v-if="affordMessage"
          role="status"
          :color="affordResult?.status === 'no' ? 'rust' : 'primary'"
          variant="subtle"
          :icon="affordResult?.status === 'no' ? 'i-lucide-circle-x' : 'i-lucide-circle-check'"
          :title="affordMessage"
        />
      </div>
    </div>
  </section>
</template>
