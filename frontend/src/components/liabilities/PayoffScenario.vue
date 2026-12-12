<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import type { Liability } from '../../api/types'
import { formatCurrency, formatMonthYear } from '../../lib/format'
import { payoffScenario, quickPicks } from '../../lib/liabilityMath'

// "What if I paid more each month?", as designed: an extra amount (quick picks, a field and a
// slider, kept in step) and what it changes — the debt-free date, the interest saved, the new
// monthly total. A what-if: nothing is saved, it starts at €0 for each loan.
const props = defineProps<{ liability: Liability; month: string; editable?: boolean }>()
const emit = defineEmits<{ edit: [] }>()

const { t } = useI18n()

const extra = ref(0)
watch(
  () => props.liability.id,
  () => (extra.value = 0),
)

const money = (value: number) => formatCurrency(value, props.liability.currency)
const picks = computed(() => quickPicks(props.liability))
const max = computed(() => picks.value[picks.value.length - 1]!)
const pickItems = computed(() => [
  { label: t('payoff.none'), value: 0 },
  ...picks.value.map((amount) => ({ label: `+${formatCurrency(amount, props.liability.currency).replace(/[.,]00(?!\d)/, '')}`, value: amount })),
])

const draft = computed({
  get: () => String(extra.value),
  set: (value: string) => {
    const amount = Number(value.replace(',', '.'))
    extra.value = Number.isFinite(amount) && amount >= 0 ? Math.round(amount * 100) / 100 : 0
  },
})

const scenario = computed(() => payoffScenario(props.liability, extra.value, props.month))
</script>

<template>
  <section aria-labelledby="payoff-title" class="neu-inset px-[18px] pt-[18px] pb-4">
    <div class="flex flex-wrap items-baseline justify-between gap-2">
      <h3 id="payoff-title" class="text-[15px] font-extrabold">{{ t('payoff.title') }}</h3>
      <span class="text-[13px] text-muted">{{ t('payoff.notSaved') }}</span>
    </div>

    <div v-if="scenario.kind === 'unknown'" class="mt-3 text-sm text-muted">
      <p>{{ t('payoff.unknown') }}</p>
      <UButton v-if="editable !== false" variant="link" class="mt-1 p-0 text-sm font-bold" @click="emit('edit')">{{ t('payoff.editLoan') }}</UButton>
    </div>

    <template v-else>
      <div class="mt-3.5 flex flex-wrap items-center gap-2">
        <UToggleGroup
          :aria-label="t('payoff.quickPicks')"
          :items="pickItems.map((item) => ({ ...item, class: 'min-h-9 rounded-full px-3.5 text-[13px] font-bold' }))"
          :model-value="extra"
          color="neutral"
          variant="outline"
          active-color="primary"
          active-variant="subtle"
          :ui="{ root: 'flex flex-wrap gap-2' }"
          @update:model-value="(value: unknown) => typeof value === 'number' && (extra = value)"
        />
        <label class="ml-auto flex items-center gap-1.5 text-[13px] text-muted">
          <UInput v-model="draft" inputmode="decimal" :aria-label="t('payoff.extraLabel')" class="w-28" :ui="{ base: 'font-bold' }">
            <template #leading><span class="text-sm text-muted">€</span></template>
          </UInput>
          {{ t('payoff.moreAMonth') }}
        </label>
      </div>
      <USlider v-model="extra" :min="0" :max="Math.max(max, extra)" :step="10" :aria-label="t('payoff.extraLabel')" :ui="{ track: 'bg-default' }" class="mt-[18px] px-1" />

      <p v-if="scenario.kind === 'never'" class="mt-4 text-sm text-warning">
        {{ t('payoff.never', { payment: money(Number(liability.monthly_payment) + extra), interest: money(scenario.interest) }) }}
        <span class="block text-[13px] text-muted">{{ t('payoff.neverFrom', { amount: money(scenario.needed) }) }}</span>
      </p>

      <div v-else class="mt-4 grid grid-cols-[repeat(auto-fit,minmax(150px,1fr))] gap-3">
        <div class="rounded-xl bg-default px-3.5 py-3">
          <p class="text-xs text-muted">{{ t('payoff.debtFree') }}</p>
          <p class="mt-0.5 text-lg font-extrabold">{{ formatMonthYear(scenario.debtFree) }}</p>
          <p class="text-xs font-bold" :class="extra ? 'text-primary' : 'text-muted'">
            <template v-if="scenario.neverBefore">{{ t('payoff.endsNow') }}</template>
            <template v-else-if="!extra">{{ t('payoff.asPlanned') }}</template>
            <template v-else-if="scenario.monthsEarlier">{{ t('payoff.earlier', { count: scenario.monthsEarlier }, scenario.monthsEarlier) }}</template>
            <template v-else>{{ t('payoff.sameMonth') }}</template>
          </p>
        </div>
        <div class="rounded-xl bg-default px-3.5 py-3">
          <p class="text-xs text-muted">{{ t('payoff.interestSaved') }}</p>
          <p class="mt-0.5 text-lg font-extrabold" :class="scenario.interestSaved > 0 ? 'text-primary' : ''">
            {{ Number(liability.interest_rate) === 0 ? t('payoff.noInterest') : money(scenario.interestSaved) }}
          </p>
          <p class="text-xs text-muted">{{ t('payoff.interestLeft', { amount: money(scenario.interestLeft) }) }}</p>
        </div>
        <div class="rounded-xl bg-default px-3.5 py-3">
          <p class="text-xs text-muted">{{ t('payoff.eachMonth') }}</p>
          <p class="mt-0.5 text-lg font-extrabold">{{ money(scenario.monthly) }}</p>
          <p class="text-xs text-muted">
            {{ extra ? t('payoff.onTop', { extra: money(extra), payment: money(Number(liability.monthly_payment)) }) : t('payoff.todaysPayment') }}
          </p>
        </div>
      </div>
    </template>
  </section>
</template>
