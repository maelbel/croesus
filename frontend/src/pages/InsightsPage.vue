<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useToast } from '@nuxt/ui/composables'
import { api } from '../api/client'
import { accountTypeLabel, type LinkedTransactions } from '../api/types'
import { useInsightsStore } from '../stores/insights'
import { useAppsStore } from '../stores/apps'
import { useAccountsStore } from '../stores/accounts'
import { useValuationsStore } from '../stores/valuations'
import { useFxRatesStore } from '../stores/fxRates'
import { useLiabilitiesStore } from '../stores/liabilities'
import { useNetWorthStore } from '../stores/networth'
import { useCashflowStatsStore } from '../stores/cashflowStats'
import { useScopeStore } from '../stores/scope'
import { usePageTitle } from '../composables/usePageTitle'
import { averageSavingsRate, localToday, monthsCovered } from '../lib/cashflowStats'
import { ceilingTone, investmentBars, savingsRateBars } from '../lib/insights'
import { debtFreeMonth, paidRatio, paymentsLeft } from '../lib/liabilityMath'
import { errorMessage } from '../lib/errors'
import { formatAxisDate, formatCurrency, formatDate, formatDesignDay, formatShare, formatShortMonth, formatSignedCurrency } from '../lib/format'
import PageLoadingSkeleton from '../components/PageLoadingSkeleton.vue'
import BenchmarkSection from '../components/insights/BenchmarkSection.vue'
import ChecksSection from '../components/insights/ChecksSection.vue'
import WrappersSection from '../components/insights/WrappersSection.vue'
import ProjectionSection from '../components/insights/ProjectionSection.vue'

// Insights, as designed: contributions vs performance and the tax-wrapper ceilings come from
// GET /insights; the savings rate, the emergency fund and the debt payoff reuse the figures the
// Cash flow and Liabilities apps already serve, so every page agrees.
const { t } = useI18n()
const toast = useToast()
const insightsStore = useInsightsStore()
const appsStore = useAppsStore()
const accountsStore = useAccountsStore()
const valuationsStore = useValuationsStore()
const fxRatesStore = useFxRatesStore()
const liabilitiesStore = useLiabilitiesStore()
const netWorthStore = useNetWorthStore()
const statsStore = useCashflowStatsStore()
const scopeStore = useScopeStore()

usePageTitle(
  () => t('router.insights.kicker'),
  () => t('router.insights.title'),
  () => t('insights.notAdvice'),
)

const showCashflow = computed(() => !appsStore.hiddenAppIds.has('cashflow'))
const showLiabilities = computed(() => !appsStore.hiddenAppIds.has('liabilities'))

// The latest repayment of each of your loans, by loan id, from the repayments linked in your
// ledger; another member's shared loan has none you can see.
const lastRepayment = ref<Record<number, string | null>>({})

async function loadRepayments() {
  const entries = await Promise.all(
    liabilitiesStore.liabilities.map(async (loan) => {
      const linked = await api.get<LinkedTransactions>(`/cashflow/liabilities/${loan.id}/repayments`)
      return [loan.id, linked.transactions[0]?.date ?? null] as const
    }),
  )
  lastRepayment.value = Object.fromEntries(entries)
}

onMounted(async () => {
  try {
    await Promise.all([
      insightsStore.fetch(),
      ...(showCashflow.value ? [statsStore.fetchMonthly()] : []),
    ])
  } catch (error) {
    toast.add({ title: t('insights.loadFailed'), description: errorMessage(error), color: 'rust' })
  }
})

// Mine / Household (#206): the server works the figures out over the scope's accounts.
watch(
  () => scopeStore.scope,
  () => insightsStore.fetch().catch((error) => toast.add({ title: t('insights.loadFailed'), description: errorMessage(error), color: 'rust' })),
)
// Tax wrappers, their ceilings and the emergency fund are each person's own: Household leaves them out.
const perPersonHidden = computed(() => insightsStore.insights?.ceilings === null)

// The loans may still be loading (App.vue fetches them): their repayments follow once they're in.
watch(
  () => liabilitiesStore.liabilities.map((loan) => loan.id).join(','),
  (ids) => {
    if (ids && showCashflow.value && showLiabilities.value) loadRepayments().catch(() => undefined)
  },
  { immediate: true },
)

// Contributions vs performance
const investments = computed(() => insightsStore.insights?.investments ?? null)
const bars = computed(() => investmentBars(investments.value?.accounts ?? []))

// Savings rate
const rateBars = computed(() => savingsRateBars(statsStore.monthly))
const averageRate = computed(() => averageSavingsRate(statsStore.monthly))
const rateAria = computed(() =>
  t('insights.savingsRateAria', {
    months: rateBars.value.map((bar) => `${formatShortMonth(bar.month)} ${bar.rate === null ? '—' : formatShare(bar.rate)}`).join(', '),
  }),
)

// Tax-wrapper ceilings
const ceilings = computed(() => insightsStore.insights?.ceilings ?? [])
function ceilingNote(c: (typeof ceilings.value)[number]): string {
  if (c.basis === 'contributions') {
    return c.opened_at && c.five_years
      ? t(localToday() >= c.five_years ? 'insights.peaPastFive' : 'insights.peaBeforeFive', {
          opened: formatDesignDay(c.opened_at, { short: true }) + ' ' + c.opened_at.slice(0, 4),
          fiveYears: formatDesignDay(c.five_years, { short: true }) + ' ' + c.five_years.slice(0, 4),
        })
      : t('insights.peaNote')
  }
  const left = t('insights.ceilingLeft', { amount: formatCurrency(c.left) })
  return c.balance !== null && Number(c.balance) > Number(c.used)
    ? `${left} · ${t('insights.balanceWithInterest', { amount: formatCurrency(c.balance) })}`
    : left
}
// The wrapper's kind after its name ("Épargne · LDDS"), unless the name already says it.
function ceilingKind(c: (typeof ceilings.value)[number]): string | null {
  const kind = c.savings_kind ? t(`accounts.savingsKinds.${c.savings_kind}`) : accountTypeLabel(c.account_type)
  return kind.toLowerCase() === c.account_name.toLowerCase() ? null : kind
}

// Emergency fund
const emergencyAccounts = computed(() => accountsStore.accounts.filter((a) => a.is_emergency_fund))
const emergencyValue = computed(() =>
  emergencyAccounts.value.reduce((sum, a) => sum + fxRatesStore.convert(valuationsStore.currentValue(a.id), a.currency), 0),
)
const usualSpending = computed(() => statsStore.monthly?.average_spending ?? null)
const emergencyMonths = computed(() => monthsCovered(emergencyValue.value, usualSpending.value))

// Debt payoff
const thisMonth = computed(() => `${localToday().slice(0, 7)}-01`)
const loans = computed(() =>
  liabilitiesStore.visibleLiabilities
    .filter((loan) => Number(loan.remaining_amount) > 0)
    .map((loan) => {
      const free = debtFreeMonth(loan, thisMonth.value)
      const left = paymentsLeft(loan)
      const last = lastRepayment.value[loan.id] ?? null
      const paid = paidRatio(loan)
      return {
        loan,
        paid,
        meta: [
          loan.monthly_payment ? t('insights.perMonth', { amount: formatCurrency(loan.monthly_payment, loan.currency) }) : null,
          loan.interest_rate ? `${Number(loan.interest_rate).toFixed(2)}%` : null,
        ]
          .filter(Boolean)
          .join(' · '),
        paidLine: last
          ? t('insights.paidLast', { share: formatShare(paid), date: formatDesignDay(last, { short: true }) })
          : t('insights.paid', { share: formatShare(paid) }),
        freeLine: free
          ? left !== null
            ? t('insights.debtFreeLeft', { month: formatAxisDate(free, { span: 'months', edge: true }), count: left }, left)
            : t('insights.debtFree', { month: formatAxisDate(free, { span: 'months', edge: true }) })
          : t('insights.debtFreeUnknown'),
      }
    }),
)
const totalDebt = computed(() => netWorthStore.current?.total_liabilities ?? null)
</script>

<template>
  <div class="flex flex-col gap-5">
    <PageLoadingSkeleton v-if="insightsStore.loading && !insightsStore.insights" :rows="6" />

    <div v-else-if="insightsStore.insights" class="flex flex-wrap gap-5">
      <ChecksSection :checks="insightsStore.insights.checks ?? []" />

      <section aria-labelledby="insights-cvp" class="neu-surface min-w-0 flex-[2_1_640px] px-6 py-[22px]">
        <div class="flex flex-wrap items-center justify-between gap-3">
          <h2 id="insights-cvp" class="text-xs font-bold tracking-[0.06em] text-muted uppercase">{{ t('insights.cvpTitle') }}</h2>
          <div class="flex gap-4 text-[13px] text-muted" aria-hidden="true">
            <span class="flex items-center gap-1.5"><span class="size-2.5 rounded-[3px] bg-chart-muted" />{{ t('insights.paidIn') }}</span>
            <span class="flex items-center gap-1.5"><span class="size-2.5 rounded-[3px] bg-primary" />{{ t('insights.market') }}</span>
          </div>
        </div>
        <template v-if="investments && investments.counted > 0">
          <p class="mt-1.5 font-heading text-[34px] leading-[1.1] font-extrabold">
            {{ formatCurrency(investments.value, investments.currency) }}
            <span class="text-sm font-bold" :class="Number(investments.market) < 0 ? 'text-rust' : 'text-primary'">
              {{ t('insights.fromTheMarket', { amount: formatSignedCurrency(Number(investments.market), investments.currency) }) }}
            </span>
          </p>
          <p class="mt-1 text-sm text-muted">
            {{ t('insights.paidInAcross', { amount: formatCurrency(investments.paid_in, investments.currency), count: investments.counted }, investments.counted) }}
          </p>
          <p v-if="investments.operations" class="mt-1 text-sm text-muted" data-insight="operations">
            {{
              t('insights.operationsSince', {
                date: formatDate(investments.operations.since),
                income: formatSignedCurrency(Number(investments.operations.income), investments.currency),
                gains: formatSignedCurrency(Number(investments.operations.realized_gains), investments.currency),
                fees: formatSignedCurrency(-Number(investments.operations.fees), investments.currency),
              })
            }}
          </p>
        </template>
        <p v-else class="mt-1.5 text-sm text-muted">{{ t('insights.noContributions') }}</p>
        <div v-if="bars.length" class="mt-5 flex flex-col gap-3.5">
          <RouterLink
            v-for="bar in bars"
            :key="bar.account.account_id"
            :to="{ name: 'account', params: { id: bar.account.account_id } }"
            class="grid grid-cols-[minmax(120px,180px)_minmax(0,1fr)_minmax(112px,auto)] items-center gap-3.5 text-sm"
          >
            <span class="flex min-w-0 flex-col">
              <span class="truncate font-bold">{{ bar.account.account_name }}</span>
              <span class="text-xs text-muted">{{ accountTypeLabel(bar.account.account_type) }}</span>
            </span>
            <UProgressGroup :items="bar.segments" :max="bar.max" :ui="{ base: 'h-2.5' }" aria-hidden="true" />
            <span class="flex flex-col items-end">
              <span class="font-bold">{{ bar.account.value === null ? '—' : formatCurrency(bar.account.value, bar.account.currency) }}</span>
              <span v-if="bar.market !== null" class="text-xs font-bold" :class="bar.down ? 'text-rust' : 'text-primary'">
                {{ formatSignedCurrency(bar.market, bar.account.currency) }}
              </span>
              <span v-else class="text-xs whitespace-nowrap text-muted">{{ t('insights.notLinked') }}</span>
            </span>
          </RouterLink>
        </div>
      </section>

      <section v-if="showCashflow" aria-labelledby="insights-rate" class="neu-surface min-w-0 flex-[1_1_320px] px-6 py-[22px]">
        <h2 id="insights-rate" class="text-xs font-bold tracking-[0.06em] text-muted uppercase">{{ t('insights.savingsRateTitle') }}</h2>
        <p class="mt-1.5 font-heading text-[34px] leading-[1.1] font-extrabold">
          {{ averageRate === null ? '—' : formatShare(averageRate) }}
          <span class="text-sm font-bold text-muted">{{ t('insights.onAverage') }}</span>
        </p>
        <p class="mt-1 text-sm text-muted">{{ t('insights.transfersExcluded') }}</p>
        <div v-if="rateBars.length" role="img" :aria-label="rateAria" class="mt-5 flex h-[132px] items-end gap-2.5">
          <div v-for="bar in rateBars" :key="bar.month" class="flex h-full flex-1 flex-col items-center justify-end gap-1.5">
            <span class="text-xs font-bold" :class="bar.latest ? 'text-default' : 'text-muted'">{{ bar.rate === null ? '—' : formatShare(bar.rate) }}</span>
            <span class="w-full max-w-7 rounded-[6px_6px_2px_2px]" :class="bar.latest ? 'bg-primary' : 'bg-chart-muted'" :style="{ height: bar.height }" />
            <span class="text-xs text-muted">{{ formatShortMonth(bar.month) }}</span>
          </div>
        </div>
      </section>

      <BenchmarkSection />

      <ProjectionSection v-if="insightsStore.insights.projection" :projection="insightsStore.insights.projection" :show-cashflow="showCashflow" />

      <section v-if="perPersonHidden" aria-labelledby="insights-per-person" class="neu-surface min-w-0 flex-[1_1_100%] px-6 py-[22px]" data-insight="per-person">
        <h2 id="insights-per-person" class="text-xs font-bold tracking-[0.06em] text-muted uppercase">{{ t('insights.perPerson.title') }}</h2>
        <p class="mt-1.5 text-sm text-muted">
          {{ t('insights.perPerson.body') }}
          <UButton variant="link" class="p-0 align-baseline" :label="t('insights.perPerson.switch')" @click="scopeStore.choose('mine')" />
        </p>
      </section>

      <section v-if="!perPersonHidden" aria-labelledby="insights-ceilings" class="neu-surface min-w-0 flex-[2_1_640px] px-6 py-[22px]">
        <div class="flex flex-wrap items-baseline justify-between gap-3">
          <h2 id="insights-ceilings" class="text-xs font-bold tracking-[0.06em] text-muted uppercase">{{ t('insights.ceilingsTitle') }}</h2>
          <span class="text-[13px] text-muted">{{ t('insights.ceilingsHint') }}</span>
        </div>
        <div v-if="ceilings.length" class="mt-[18px] flex flex-col gap-[18px]">
          <div v-for="c in ceilings" :key="c.account_id">
            <div class="flex flex-wrap items-baseline justify-between gap-2 text-sm">
              <span><strong class="font-bold">{{ c.account_name }}</strong> <span v-if="ceilingKind(c)" class="text-muted">· {{ ceilingKind(c) }}</span></span>
              <span class="font-bold">
                {{ formatCurrency(c.used) }} <span class="font-normal text-muted">{{ t('insights.ofCeiling', { ceiling: formatCurrency(c.ceiling).replace(/[.,]00(?=\D*$)/, '') }) }}</span>
              </span>
            </div>
            <div class="mt-2 h-2 overflow-hidden rounded-full bg-accented">
              <div class="h-2 rounded-full" :class="ceilingTone(c) === 'near' ? 'bg-warning' : 'bg-primary'" :style="{ width: `${Math.min(1, Number(c.ratio)) * 100}%` }" />
            </div>
            <p class="mt-1.5 text-[13px]" :class="ceilingTone(c) === 'near' ? 'text-warning' : 'text-muted'">{{ ceilingNote(c) }}</p>
          </div>
        </div>
        <p v-else class="mt-[18px] text-sm text-muted">{{ t('insights.noCeilings') }}</p>
      </section>

      <section v-if="showCashflow && !perPersonHidden" aria-labelledby="insights-emergency" class="neu-surface min-w-0 flex-[1_1_320px] px-6 py-[22px]">
        <h2 id="insights-emergency" class="text-xs font-bold tracking-[0.06em] text-muted uppercase">{{ t('insights.emergencyTitle') }}</h2>
        <template v-if="emergencyAccounts.length">
          <p class="mt-1.5 font-heading text-[34px] leading-[1.1] font-extrabold">
            {{ emergencyMonths === null ? '—' : t('dashboardGrid.monthsCount', { count: emergencyMonths.toFixed(1) }, Math.round(emergencyMonths)) }}
          </p>
          <p class="mt-1 text-sm text-muted">
            {{ t('insights.emergencyNote', { amount: formatCurrency(emergencyValue), accounts: emergencyAccounts.map((a) => a.name).join(', ') }) }}
          </p>
          <div v-if="usualSpending" class="mt-[18px] flex justify-between gap-3 rounded-xl bg-accented px-3.5 py-3 text-sm">
            <span class="text-muted">{{ t('insights.usualSpending') }}</span>
            <span class="font-extrabold">{{ t('insights.perMonth', { amount: formatCurrency(usualSpending, statsStore.monthly?.currency) }) }}</span>
          </div>
          <p class="mt-2.5 text-[13px] text-muted">{{ usualSpending ? t('insights.usualSpendingHow') : t('dashboardGrid.emergencyMonthsNoSpending') }}</p>
        </template>
        <p v-else class="mt-1.5 text-sm text-muted">{{ t('insights.noEmergencyFund') }}</p>
      </section>

      <WrappersSection v-if="insightsStore.insights.wrappers" :wrappers="insightsStore.insights.wrappers" />

      <section v-if="showLiabilities" aria-labelledby="insights-debt" class="neu-surface min-w-0 flex-[1_1_100%] py-2">
        <div class="flex flex-wrap items-baseline justify-between gap-3 px-6 pt-3.5 pb-2">
          <h2 id="insights-debt" class="text-xs font-bold tracking-[0.06em] text-muted uppercase">{{ t('insights.debtTitle') }}</h2>
          <span v-if="loans.length && totalDebt !== null" class="text-[13px] text-muted">{{ t('insights.debtHint', { amount: formatCurrency(totalDebt) }) }}</span>
        </div>
        <ul v-if="loans.length">
          <li v-for="item in loans" :key="item.loan.id">
            <RouterLink
              :to="{ name: 'liability', params: { id: item.loan.id } }"
              class="grid grid-cols-1 items-center gap-x-5 gap-y-2 border-t border-default px-6 py-4 hover:bg-elevated/50 sm:grid-cols-[minmax(160px,1.2fr)_minmax(0,2fr)_220px]"
            >
              <span class="flex min-w-0 flex-col">
                <span class="truncate text-[15px] font-bold">{{ item.loan.name }}</span>
                <span class="text-[13px] text-muted">{{ item.meta }}</span>
              </span>
              <span class="flex min-w-0 flex-col gap-1.5">
                <span class="block h-2 overflow-hidden rounded-full bg-accented"><span class="block h-2 rounded-full bg-primary" :style="{ width: `${item.paid * 100}%` }" /></span>
                <span class="text-xs text-muted">{{ item.paidLine }}</span>
              </span>
              <span class="flex flex-col sm:items-end">
                <span class="text-[15px] font-extrabold">{{ formatCurrency(item.loan.remaining_amount, item.loan.currency) }}</span>
                <span class="text-[13px] text-muted">{{ item.freeLine }}</span>
              </span>
            </RouterLink>
          </li>
        </ul>
        <p v-else class="border-t border-default px-6 py-4 text-sm text-muted">{{ t('insights.noDebt') }}</p>
      </section>
    </div>
  </div>
</template>
