<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { useToast } from '@nuxt/ui/composables'
import { usePulseStore } from '../stores/pulse'
import { useAppsStore } from '../stores/apps'
import { useBudgetStore } from '../stores/budget'
import { useCashflowStatsStore } from '../stores/cashflowStats'
import { useRecurringStore } from '../stores/recurring'
import { useEnvelopesStore } from '../stores/envelopes'
import { usePageTitle } from '../composables/usePageTitle'
import { usePageAction, useSecondaryPageAction } from '../composables/usePageAction'
import { useCashAccounts } from '../composables/useCashAccounts'
import { PULSE_LEVEL_STYLE, pulseEntries } from '../lib/pulse'
import { currentAndLastMonth, dueWithin } from '../lib/cashflowStats'
import { checkingFirst } from '../lib/cashflow'
import { belowBuffer } from '../lib/recurring'
import { fillRatio } from '../lib/envelopeStatus'
import { errorMessage } from '../lib/errors'
import { formatCurrency, formatDesignDay, formatMonth, formatShare, formatShortWeekday, formatSignedCurrency } from '../lib/format'
import PageLoadingSkeleton from '../components/PageLoadingSkeleton.vue'
import { cashflowTab } from '../lib/cashflowTabs'
import { importPage } from '../lib/importHub'

const NEXT_DAYS = 14

const { t } = useI18n()
const toast = useToast()
const router = useRouter()
const pulseStore = usePulseStore()
const appsStore = useAppsStore()
const budgetStore = useBudgetStore()
const statsStore = useCashflowStatsStore()
const recurringStore = useRecurringStore()
const envelopesStore = useEnvelopesStore()
const cashAccounts = useCashAccounts()

const showCashflow = computed(() => !appsStore.hiddenAppIds.has('cashflow'))
const showEnvelopes = computed(() => !appsStore.hiddenAppIds.has('envelopes'))

const failed = ref(false)

const entries = computed(() => pulseEntries(pulseStore.pulse?.items ?? []))
const today = computed(() => pulseStore.pulse?.today ?? null)

// As designed: today's date as the kicker, then what needs you, most urgent first.
usePageTitle(
  () => (today.value ? formatDesignDay(today.value) : t('router.pulse.kicker')),
  () => t('router.pulse.title'),
  () => (pulseStore.pulse ? (entries.value.length ? t('pulse.summary', { count: entries.value.length }, entries.value.length) : t('pulse.allClear')) : null),
)
if (showCashflow.value) {
  useSecondaryPageAction(() => t('pulse.seeUpcoming'), () => router.push(cashflowTab('upcoming')))
  usePageAction(() => t('pulse.importStatement'), () => router.push(importPage({ kind: 'bank' })), 'i-lucide-download')
}

onMounted(async () => {
  try {
    await Promise.all([
      pulseStore.fetch(),
      ...(showCashflow.value
        ? [
            budgetStore.fetchLeftToSpend(),
            statsStore.fetchMonthly(),
            recurringStore.loaded ? Promise.resolve() : recurringStore.fetchAll(),
            pulseStore.settings ? Promise.resolve() : pulseStore.fetchSettings(),
          ]
        : []),
    ])
  } catch (error) {
    failed.value = true
    toast.add({ title: t('pulse.loadFailed'), description: errorMessage(error), color: 'rust' })
  }
})

const leftToSpend = computed(() => budgetStore.leftToSpend)
const months = computed(() => currentAndLastMonth(statsStore.monthly))
const currency = computed(() => statsStore.monthly?.currency)

/** "day 3 of 30" in the running month. */
const dayOfMonth = computed(() => {
  if (!today.value) return null
  const [year, month, day] = today.value.split('-').map(Number)
  return { day, days: new Date(Date.UTC(year, month, 0)).getUTCDate() }
})

const nextBills = computed(() => (today.value ? dueWithin(recurringStore.items, today.value, NEXT_DAYS) : []))

// The projected low point of the account Upcoming opens on (checking first), loaded once the
// accounts are in — App.vue fetches them.
const projectedAccount = computed(() => checkingFirst(cashAccounts.value)[0])
const projection = computed(() => (projectedAccount.value ? recurringStore.upcoming[projectedAccount.value.id] : undefined))
watch(
  projectedAccount,
  (account) => {
    if (!account || !showCashflow.value || recurringStore.upcoming[account.id]) return
    recurringStore.fetchUpcoming(account.id).catch(() => {
      // Projected low is a footnote here; Upcoming reports its own load errors.
    })
  },
  { immediate: true },
)

// Red only once it dips below the low-balance buffer, the line Pulse itself warns at.
const lowIsTight = computed(() => (projection.value ? belowBuffer(projection.value, pulseStore.settings?.low_balance_buffer) : false))

// Envelopes filled by categories with a monthly target: the ones with spending to follow.
const trackedEnvelopes = computed(() => envelopesStore.envelopes.filter((e) => e.linked && Number(e.target_amount) > 0))

function envelopeNote(spent: number, target: number): { text: string; over: boolean } {
  return spent > target
    ? { text: t('pulse.envelopeOver', { amount: formatCurrency(spent - target) }), over: true }
    : { text: t('pulse.envelopeOf', { spent: formatCurrency(spent), target: formatCurrency(target) }), over: false }
}

function appLabel(app: string): string {
  return t(`router.${app}.title`)
}
</script>

<template>
  <div class="flex flex-col gap-7">
    <PageLoadingSkeleton v-if="pulseStore.loading && !pulseStore.pulse" :rows="6" />

    <template v-else-if="pulseStore.pulse">
      <section v-if="showCashflow" :aria-label="t('pulse.glanceLabel')" class="grid grid-cols-1 gap-4 md:grid-cols-3">
        <div class="neu-surface px-6 py-[22px]">
          <p class="text-xs font-bold tracking-[0.06em] text-muted uppercase">{{ t('leftToSpend.title') }}</p>
          <template v-if="leftToSpend && leftToSpend.left !== null">
            <p class="mt-2 font-heading text-4xl leading-[1.1] font-extrabold" :class="Number(leftToSpend.left) < 0 ? 'text-rust' : 'text-primary'">
              {{ formatCurrency(leftToSpend.left, leftToSpend.currency) }}
            </p>
            <p class="mt-1.5 text-sm text-muted">
              {{
                leftToSpend.payday_is_income
                  ? t('pulse.leftPerDayPayday', { amount: formatCurrency(leftToSpend.per_day ?? 0, leftToSpend.currency) })
                  : t('pulse.leftPerDay', { amount: formatCurrency(leftToSpend.per_day ?? 0, leftToSpend.currency), date: formatDesignDay(leftToSpend.payday, { short: true }) })
              }}
              <template v-if="Number(leftToSpend.bills_before_payday) > 0">
                · {{ t('pulse.afterBills', { amount: formatCurrency(leftToSpend.bills_before_payday, leftToSpend.currency) }) }}
              </template>
              ·
              <RouterLink :to="cashflowTab('transactions')" class="font-bold text-primary hover:underline">{{ t('pulse.details') }}</RouterLink>
            </p>
          </template>
          <p v-else class="mt-1.5 text-sm text-muted">{{ t('pulse.leftUnknown') }}</p>
        </div>

        <div class="neu-surface px-6 py-[22px]">
          <p class="text-xs font-bold tracking-[0.06em] text-muted uppercase">
            {{ months.current ? t('pulse.spentIn', { month: formatMonth(months.current.month) }) : t('pulse.spentThisMonth') }}
          </p>
          <template v-if="months.current">
            <p class="mt-2 font-heading text-4xl leading-[1.1] font-extrabold">{{ formatCurrency(months.current.spending, currency) }}</p>
            <p class="mt-1.5 text-sm text-muted">
              <template v-if="dayOfMonth">{{ t('pulse.dayOf', dayOfMonth) }}</template>
              <template v-if="dayOfMonth && months.last"> · </template>
              <template v-if="months.last">
                {{ t('pulse.spentLastMonth', { amount: formatCurrency(months.last.spending, currency), month: formatMonth(months.last.month) }) }}
              </template>
            </p>
          </template>
        </div>

        <div class="neu-surface px-6 py-[22px]">
          <p class="text-xs font-bold tracking-[0.06em] text-muted uppercase">{{ t('pulse.savingsRateIn', { month: months.last ? formatMonth(months.last.month) : '' }) }}</p>
          <template v-if="months.last && months.last.savings_rate !== null">
            <p class="mt-2 font-heading text-4xl leading-[1.1] font-extrabold" :class="Number(months.last.savings_rate) < 0 ? 'text-rust' : ''">
              {{ formatShare(Number(months.last.savings_rate)) }}
            </p>
            <p class="mt-1.5 text-sm text-muted">
              {{ t('pulse.savingsKept', { net: formatCurrency(months.last.net, currency), income: formatCurrency(months.last.income, currency) }) }}
            </p>
          </template>
          <p v-else class="mt-1.5 text-sm text-muted">{{ t('pulse.savingsUnknown') }}</p>
        </div>
      </section>

      <div class="flex flex-wrap items-start gap-5">
        <section aria-labelledby="pulse-needs" class="neu-surface min-w-0 flex-[999_1_560px] py-2">
          <div class="flex flex-wrap items-baseline justify-between gap-3 px-6 pt-4 pb-2">
            <h2 id="pulse-needs" class="text-lg font-extrabold">{{ t('pulse.needsYou') }}</h2>
            <span class="text-[13px] text-muted">{{ t('pulse.observations') }}</span>
          </div>
          <ul v-if="entries.length" class="flex flex-col">
            <li
              v-for="entry in entries"
              :key="entry.id"
              class="grid grid-cols-[40px_minmax(0,1fr)] gap-x-4 gap-y-3 border-t border-default px-6 py-[18px] sm:grid-cols-[40px_minmax(0,1fr)_auto]"
            >
              <span class="flex size-10 flex-none items-center justify-center rounded-xl bg-accented" :class="PULSE_LEVEL_STYLE[entry.level].color">
                <UIcon :name="PULSE_LEVEL_STYLE[entry.level].icon" class="size-5" />
              </span>
              <div class="min-w-0">
                <p class="flex flex-wrap items-center gap-2 text-xs font-bold">
                  <span class="tracking-[0.06em] uppercase" :class="PULSE_LEVEL_STYLE[entry.level].color">{{ t(`pulse.level.${entry.level}`) }}</span>
                  <span class="text-muted">·</span>
                  <span class="text-muted">{{ appLabel(entry.app) }}</span>
                </p>
                <p class="mt-1 font-bold">{{ entry.title }}</p>
                <p class="mt-0.5 text-sm text-muted">{{ entry.detail }}</p>
              </div>
              <UButton
                :to="entry.to"
                color="neutral"
                variant="soft"
                size="sm"
                class="col-start-2 min-h-11 self-center justify-self-start rounded-full bg-accented px-3.5 text-[13px] whitespace-nowrap text-default hover:bg-accented/70 sm:col-start-3"
              >
                {{ entry.action }}
              </UButton>
            </li>
          </ul>
          <div v-else class="flex items-center gap-3 border-t border-default px-6 py-6 text-muted">
            <UIcon name="i-lucide-circle-check" class="size-5 text-primary" />
            {{ failed ? t('pulse.loadFailed') : t('pulse.nothingNeedsYou') }}
          </div>
        </section>

        <div class="flex min-w-0 flex-[1_1_340px] flex-col gap-5">
          <section v-if="showCashflow" aria-labelledby="pulse-next" class="neu-surface py-2">
            <div class="flex items-baseline justify-between gap-3 px-6 pt-4 pb-2">
              <h2 id="pulse-next" class="text-lg font-extrabold">{{ t('pulse.nextDays', { count: NEXT_DAYS }) }}</h2>
              <RouterLink :to="cashflowTab('upcoming')" class="text-[13px] font-bold text-primary hover:underline">{{ t('pulse.allUpcoming') }}</RouterLink>
            </div>
            <ul v-if="nextBills.length">
              <li v-for="bill in nextBills" :key="bill.id" class="flex items-center gap-3.5 border-t border-default px-6 py-3">
                <span class="w-11 flex-none text-center leading-[1.15]">
                  <span class="block text-[11px] font-bold text-muted uppercase">{{ formatShortWeekday(bill.next_date) }}</span>
                  <span class="block text-lg font-extrabold">{{ Number(bill.next_date.slice(8, 10)) }}</span>
                </span>
                <span class="min-w-0 flex-1">
                  <span class="block truncate text-[15px] font-bold">{{ bill.payee_name }}</span>
                  <span class="block text-[13px] text-muted">{{ t(`recurring.kind.${bill.kind}`) }} · {{ t(`recurring.interval.${bill.interval}`) }}</span>
                </span>
                <span class="flex-none text-[15px] font-bold" :class="bill.kind === 'income' ? 'text-primary' : ''">
                  {{ formatSignedCurrency(bill.kind === 'income' ? Number(bill.amount) : -Number(bill.amount)) }}
                </span>
              </li>
            </ul>
            <p v-else class="border-t border-default px-6 py-4 text-sm text-muted">{{ t('pulse.nothingDue') }}</p>
            <div v-if="projection?.lowest" class="mx-6 mt-1 mb-3 flex justify-between gap-3 rounded-xl bg-accented px-3.5 py-3 text-sm">
              <span class="text-muted">{{ t('pulse.projectedLow') }}</span>
              <span class="font-extrabold" :class="lowIsTight ? 'text-rust' : ''">
                {{ t('pulse.projectedLowOn', { amount: formatCurrency(projection.lowest.balance, projectedAccount?.currency), date: formatDesignDay(projection.lowest.date, { short: true }) }) }}
              </span>
            </div>
          </section>

          <section v-if="showEnvelopes && trackedEnvelopes.length" aria-labelledby="pulse-envelopes" class="neu-surface pt-2 pb-3">
            <div class="flex items-baseline justify-between gap-3 px-6 pt-4 pb-1">
              <h2 id="pulse-envelopes" class="text-lg font-extrabold">{{ t('router.envelopes.title') }}</h2>
              <span class="text-[13px] text-muted">{{ t('pulse.filledByCategories') }}</span>
            </div>
            <RouterLink
              v-for="envelope in trackedEnvelopes"
              :key="envelope.id"
              :to="{ name: 'envelope', params: { id: envelope.id } }"
              class="flex flex-col gap-2 px-6 py-3 hover:bg-elevated/50"
            >
              <span class="flex justify-between gap-3 text-sm">
                <span class="font-bold">{{ envelope.name }}</span>
                <span
                  v-for="note in [envelopeNote(Number(envelope.spent_this_month ?? 0), Number(envelope.target_amount))]"
                  :key="note.text"
                  :class="note.over ? 'text-rust' : 'text-muted'"
                >
                  {{ note.text }}
                </span>
              </span>
              <span class="stripe-track">
                <span class="stripe-fill" :style="{ width: `${Math.min(1, 1 - fillRatio(envelope)) * 100}%` }" />
              </span>
            </RouterLink>
          </section>
        </div>
      </div>
    </template>
  </div>
</template>
