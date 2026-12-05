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
const monthPace = computed(() => (data.value ? pace(data.value) : null))

const afford = ref('')
const affordResult = computed(() => {
  const amount = parseAmount(afford.value)
  if (amount === null || !data.value) return null
  return affordability(amount, data.value)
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
          <RouterLink to="/settings" class="font-bold text-primary">{{ t('leftToSpend.setBudget') }}</RouterLink>
        </p>
      </div>

      <dl v-if="data.left !== null" class="grid min-w-[260px] flex-1 grid-cols-1 gap-3 sm:max-w-md sm:grid-cols-2">
        <div class="neu-inset flex flex-col gap-0.5 p-3" :class="data.limited_by === 'budget' ? 'ring-1 ring-primary/60' : ''">
          <dt class="flex justify-between gap-2 text-xs text-muted">
            <span>{{ t('leftToSpend.budgetAllows') }}</span>
            <span v-if="data.limited_by === 'budget'" class="font-extrabold text-primary">{{ t('leftToSpend.used') }}</span>
          </dt>
          <dd class="text-lg font-extrabold">{{ data.budget_left !== null ? money(data.budget_left) : '—' }}</dd>
          <dd class="text-xs text-muted">
            {{
              data.budget_total !== null
                ? t('leftToSpend.budgetExplained', { budget: money(data.budget_total), spent: money(data.spent ?? 0) })
                : t('leftToSpend.noBudget')
            }}
          </dd>
        </div>
        <div class="neu-inset flex flex-col gap-0.5 p-3" :class="data.limited_by === 'cash' ? 'ring-1 ring-primary/60' : ''">
          <dt class="flex justify-between gap-2 text-xs text-muted">
            <span>{{ t('leftToSpend.cashAllows') }}</span>
            <span v-if="data.limited_by === 'cash'" class="font-extrabold text-primary">{{ t('leftToSpend.used') }}</span>
          </dt>
          <dd class="text-lg font-extrabold">{{ data.cash_left !== null ? money(data.cash_left) : '—' }}</dd>
          <dd class="text-xs text-muted">
            {{
              data.balance !== null
                ? t('leftToSpend.cashExplained', { balance: money(data.balance), bills: money(data.bills_before_payday) })
                : t('leftToSpend.noBalance')
            }}
          </dd>
        </div>
      </dl>
    </div>

    <div v-if="monthPace" class="flex flex-col gap-2">
      <div class="flex flex-wrap justify-between gap-2 text-[13px]">
        <span class="font-bold">{{ t('leftToSpend.paceUsed', { percent: percent(monthPace.used) }) }}</span>
        <span class="text-muted">{{ t('leftToSpend.paceElapsed', { percent: percent(monthPace.elapsed) }) }}</span>
      </div>
      <div
        role="img"
        :aria-label="t(monthPace.ahead ? 'leftToSpend.paceAhead' : 'leftToSpend.paceOnTrack', { used: percent(monthPace.used), elapsed: percent(monthPace.elapsed) })"
        class="relative h-3 rounded-full bg-elevated"
      >
        <div class="absolute inset-y-0 left-0 rounded-full" :class="monthPace.ahead ? 'bg-rust' : 'bg-primary'" :style="{ width: percent(monthPace.used) }" />
        <div class="absolute -inset-y-1 w-0.5 rounded bg-inverted" :style="{ left: percent(monthPace.elapsed) }" />
      </div>
      <p class="text-[13px] text-muted">{{ t(monthPace.ahead ? 'leftToSpend.paceAheadHint' : 'leftToSpend.paceOnTrackHint') }}</p>
    </div>

    <div class="flex flex-wrap items-start gap-5">
      <div v-if="data.lines.length" class="flex min-w-0 flex-[999_1_360px] flex-col gap-3">
        <div class="flex items-baseline justify-between gap-3">
          <h3 class="text-[15px] font-extrabold">{{ t('leftToSpend.byEnvelope') }}</h3>
          <RouterLink to="/envelopes" class="text-sm font-bold text-primary">{{ t('router.envelopes.title') }}</RouterLink>
        </div>
        <div v-for="line in data.lines" :key="line.envelope_id ?? 'else'" class="flex flex-col gap-1">
          <div class="flex justify-between gap-3 text-sm">
            <span class="font-bold">{{ line.envelope_id === null ? t('leftToSpend.everythingElse') : line.name }}</span>
            <span :class="Number(line.left) < 0 ? 'font-bold text-rust' : 'font-bold'">
              {{ t(Number(line.left) < 0 ? 'leftToSpend.lineOver' : 'leftToSpend.lineLeft', { amount: money(Math.abs(Number(line.left))) }) }}
            </span>
          </div>
          <div class="h-1.5 rounded-full bg-elevated" aria-hidden="true">
            <div
              class="h-full rounded-full"
              :class="Number(line.left) < 0 ? 'bg-rust' : 'bg-primary'"
              :style="{ width: Number(line.budget) > 0 ? percent(Number(line.spent) / Number(line.budget)) : '0%' }"
            />
          </div>
          <span class="text-xs text-muted">{{ t('leftToSpend.lineSpent', { spent: money(line.spent), budget: money(line.budget) }) }}</span>
        </div>
      </div>

      <div v-if="data.left !== null" class="neu-inset flex min-w-0 flex-[1_1_260px] flex-col gap-2 p-4">
        <label for="can-i-afford-it" class="text-sm font-extrabold">{{ t('leftToSpend.affordTitle') }}</label>
        <UInput id="can-i-afford-it" v-model="afford" inputmode="decimal" :placeholder="t('leftToSpend.affordPlaceholder')" class="w-full" />
        <p v-if="affordResult" role="status" class="text-sm" :class="affordResult.status === 'no' ? 'text-rust' : 'text-toned'">
          <template v-if="affordResult.status === 'yes'">
            {{ t('leftToSpend.affordYes', { remaining: money(affordResult.remaining), perDay: money(affordResult.perDay) }) }}
          </template>
          <template v-else-if="affordResult.status === 'no'">
            {{ t('leftToSpend.affordNo', { amount: money(affordResult.shortBy) }) }}
          </template>
        </p>
      </div>
    </div>
  </section>
</template>
