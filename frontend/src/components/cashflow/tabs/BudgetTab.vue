<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useToast } from '@nuxt/ui/composables'
import type { PlannedLine } from '../../../api/types'
import { useEnvelopeText } from '../../../composables/useEnvelopeText'
import { firstDay, monthKey, shiftMonth } from '../../../lib/budgetMonth'
import { cashflowTab } from '../../../lib/cashflowTabs'
import { errorMessage } from '../../../lib/errors'
import { formatMonth, formatMonthYear } from '../../../lib/format'
import { useBudgetMonthStore } from '../../../stores/budgetMonth'
import { useCategoriesStore } from '../../../stores/categories'
import { useEnvelopesStore } from '../../../stores/envelopes'
import BudgetLinesTable from '../budget/BudgetLinesTable.vue'
import BudgetPlanSummary from '../budget/BudgetPlanSummary.vue'
import ScheduledPaymentsList from '../budget/ScheduledPaymentsList.vue'

// Cash flow's Budget tab: where a month's money goes, planned month by month.
const { t } = useI18n()
const toast = useToast()
const store = useBudgetMonthStore()
const envelopesStore = useEnvelopesStore()
const categoriesStore = useCategoriesStore()
const { categoryNames } = useEnvelopeText()

const thisMonth = monthKey(new Date())
const failed = ref(false)
const busy = ref(false)

async function show(month: string) {
  failed.value = false
  try {
    await store.load(month)
  } catch {
    failed.value = true
  }
}

onMounted(() => {
  void show(store.month ?? thisMonth)
  // For the lines' categories; the plan shows without them.
  if (!envelopesStore.envelopes.length) void envelopesStore.fetchAll().catch(() => undefined)
  if (!categoriesStore.categories.length) void categoriesStore.fetchCategories().catch(() => undefined)
})

const plan = computed(() => store.plan)
const month = computed(() => store.month ?? thisMonth)
// Browsing stops at the next month: the furthest one that can be planned.
const canGoForward = computed(() => month.value < shiftMonth(thisMonth, 1))

function categoriesOf(envelopeId: number): string {
  const envelope = envelopesStore.envelopes.find((e) => e.id === envelopeId)
  return envelope ? categoryNames(envelope).join(', ') : ''
}

async function run(action: () => Promise<void>) {
  busy.value = true
  try {
    await action()
  } catch (error) {
    toast.add({ title: t('budget.saveFailed'), description: errorMessage(error), color: 'rust' })
  } finally {
    busy.value = false
  }
}

const planLine = (line: PlannedLine) => run(() => store.planLines([line]))
// "day 4 of 30": today, in the current month.
const dayOfMonth = computed(() => {
  const day = plan.value ? Number(plan.value.today.slice(8, 10)) : 0
  return { day, days: plan.value ? plan.value.days_left + day - 1 : 0 }
})
const lastMonthName = computed(() => formatMonth(firstDay(shiftMonth(month.value, -1))))
</script>

<template>
  <div class="flex flex-col gap-6">
    <div class="flex flex-wrap items-center justify-between gap-4">
      <p class="text-sm text-muted">
        {{ plan && !plan.editable ? t('budget.readOnly') : t('budget.intro') }}
      </p>
      <div role="group" :aria-label="t('budget.month')" class="flex items-center gap-1.5">
        <UButton
          icon="i-lucide-chevron-left"
          color="neutral"
          variant="outline"
          :aria-label="t('budget.previousMonth')"
          @click="show(shiftMonth(month, -1))"
        />
        <span class="min-w-[150px] text-center font-extrabold" aria-live="polite">{{ formatMonthYear(firstDay(month)) }}</span>
        <UButton
          icon="i-lucide-chevron-right"
          color="neutral"
          variant="outline"
          :aria-label="t('budget.nextMonth')"
          :disabled="!canGoForward"
          @click="show(shiftMonth(month, 1))"
        />
      </div>
    </div>

    <UAlert v-if="failed" color="rust" variant="subtle" icon="i-lucide-circle-alert" :title="t('budget.loadFailed')" />

    <template v-else-if="plan">
      <BudgetPlanSummary :plan="plan" :busy="busy" @rest-to-everything-else="run(store.restToEverythingElse)" />

      <section aria-labelledby="budget-lines-title" class="neu-surface flex flex-col overflow-hidden bg-default">
        <div class="flex flex-wrap items-center justify-between gap-3 px-5 pt-5 pb-3">
          <div>
            <h2 id="budget-lines-title" class="text-lg font-extrabold">{{ t('budget.spendingBudgets') }}</h2>
            <p class="text-[13px] text-muted">
              {{ t('budget.eachLine') }}
              <template v-if="plan.timing === 'current'">
                · {{ t('budget.dayOf', dayOfMonth) }}
              </template>
            </p>
          </div>
          <div v-if="plan.editable" class="flex flex-wrap gap-2">
            <UButton
              :label="t('budget.useLastSpending', { month: lastMonthName })"
              color="neutral"
              variant="outline"
              :disabled="busy"
              @click="run(store.useLastSpending)"
            />
            <UButton
              :label="t('budget.copyPrevious')"
              color="neutral"
              variant="outline"
              :disabled="busy"
              @click="run(store.copyPrevious)"
            />
            <UButton :label="t('budget.addBudget')" color="neutral" variant="soft" to="/envelopes" />
          </div>
        </div>
        <BudgetLinesTable :plan="plan" :categories="categoriesOf" @plan="planLine" />
        <p class="px-5 pt-3 pb-4 text-[13px] text-muted">{{ t('budget.paceNote') }}</p>
      </section>

      <div class="flex flex-wrap items-start gap-5">
        <ScheduledPaymentsList
          class="flex-[1_1_440px]"
          :title="t('budget.fixedBills')"
          :payments="plan.bills"
          :currency="plan.currency"
          :empty="t('budget.noBills')"
          :note="t('budget.billsNote')"
        >
          <template #link>
            <ULink :to="cashflowTab('upcoming')" class="text-[13px] font-bold text-primary">{{ t('budget.fromRecurring') }}</ULink>
          </template>
        </ScheduledPaymentsList>
        <ScheduledPaymentsList
          class="flex-[1_1_360px]"
          :title="t('budget.savings')"
          :payments="plan.savings"
          :currency="plan.currency"
          :empty="t('budget.noSavingsYet')"
          :note="t('budget.savingsNote')"
        >
          <template #link>
            <ULink to="/accounts" class="text-[13px] font-bold text-primary">{{ t('router.accounts.title') }}</ULink>
          </template>
        </ScheduledPaymentsList>
      </div>
    </template>
  </div>
</template>
