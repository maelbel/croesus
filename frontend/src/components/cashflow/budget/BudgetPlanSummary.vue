<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import type { BudgetMonth } from '../../../api/types'
import { restStatus } from '../../../lib/budgetMonth'
import { formatCurrency, formatMonth } from '../../../lib/format'

// "Where the month's money goes": income − fixed bills − savings = free to spend, and what's not
// planned yet once the spending budgets take their share.
const props = defineProps<{ plan: BudgetMonth; busy: boolean }>()
const emit = defineEmits<{ restToEverythingElse: [] }>()

const { t } = useI18n()
const money = (value: string | number) => formatCurrency(value, props.plan.currency)
const names = (payments: { payee_name: string }[]) => [...new Set(payments.map((p) => p.payee_name))].join(' + ')

const tiles = computed(() => [
  {
    key: 'income',
    label: t('budget.income'),
    amount: props.plan.expected_income,
    detail: names(props.plan.income) || t('budget.noIncome'),
  },
  {
    key: 'bills',
    label: t('budget.fixedBills'),
    amount: props.plan.fixed_bills,
    detail: t('budget.recurringCount', { count: props.plan.bills.length }, props.plan.bills.length),
  },
  {
    key: 'savings',
    label: t('budget.savings'),
    amount: props.plan.planned_savings,
    detail: names(props.plan.savings) || t('budget.noSavings'),
  },
])

const rest = computed(() => restStatus(props.plan.not_planned))
const restAmount = computed(() => money(Math.abs(Number(props.plan.not_planned))))
const restClasses = {
  rest: 'border-warning/50 bg-warning/5',
  overPlanned: 'border-rust/50 bg-rust/5',
  balanced: 'border-primary/50 bg-primary/5',
}
const restText = { rest: 'text-warning', overPlanned: 'text-rust', balanced: 'text-primary' }
</script>

<template>
  <section aria-labelledby="budget-plan-title" class="neu-surface flex flex-col gap-4 bg-default p-5">
    <h2 id="budget-plan-title" class="text-xs font-bold tracking-wider text-muted uppercase">
      {{ t('budget.whereMoneyGoes', { month: formatMonth(plan.month) }) }}
    </h2>
    <div class="flex flex-wrap items-stretch gap-2.5">
      <template v-for="tile in tiles" :key="tile.key">
        <div class="neu-inset flex-[1_1_150px] p-3.5">
          <p class="text-xs text-muted">{{ tile.label }}</p>
          <p class="text-[22px] font-extrabold" :class="tile.key === 'income' ? 'text-primary' : ''">{{ money(tile.amount) }}</p>
          <p class="truncate text-xs text-muted">{{ tile.detail }}</p>
        </div>
        <span aria-hidden="true" class="self-center text-[22px] font-extrabold text-muted">{{ tile.key === 'savings' ? '=' : '−' }}</span>
      </template>
      <div class="flex-[1_1_170px] rounded-xl border border-primary/50 bg-primary/5 p-3.5">
        <p class="text-xs text-muted">{{ t('budget.free') }}</p>
        <p class="text-[22px] font-extrabold" :class="Number(plan.free) < 0 ? 'text-rust' : ''">{{ money(plan.free) }}</p>
        <p class="text-xs text-muted">{{ t('budget.freeHint') }}</p>
      </div>
    </div>

    <div role="status" class="flex flex-wrap items-center gap-3 rounded-xl border border-dashed p-3.5" :class="restClasses[rest]">
      <p class="flex-[1_1_280px] text-[15px]">
        <strong :class="restText[rest]">{{ t(`budget.rest.${rest}`, { amount: restAmount }) }}</strong>
        {{ ' ' }}
        <span class="text-toned">{{ t(`budget.rest.${rest}Hint`) }}</span>
      </p>
      <UButton
        v-if="rest === 'rest' && plan.editable"
        :label="t('budget.restToEverythingElse')"
        :loading="busy"
        @click="emit('restToEverythingElse')"
      />
    </div>
  </section>
</template>
