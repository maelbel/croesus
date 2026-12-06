<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useToast } from '@nuxt/ui/composables'
import { usePulseStore } from '../stores/pulse'
import { useAppsStore } from '../stores/apps'
import { useBudgetStore } from '../stores/budget'
import { useCashflowStatsStore } from '../stores/cashflowStats'
import { useRecurringStore } from '../stores/recurring'
import { useEnvelopesStore } from '../stores/envelopes'
import { PULSE_LEVEL_STYLE, pulseEntries } from '../lib/pulse'
import { currentAndLastMonth, dueWithin } from '../lib/cashflowStats'
import { fillRatio } from '../lib/envelopeStatus'
import { errorMessage } from '../lib/errors'
import { formatCurrency, formatDate, formatDayMonth, formatMonth, formatShare, formatSignedCurrency } from '../lib/format'
import PageLoadingSkeleton from '../components/PageLoadingSkeleton.vue'
import { cashflowTab } from '../lib/cashflowTabs'

const NEXT_DAYS = 14

const { t } = useI18n()
const toast = useToast()
const pulseStore = usePulseStore()
const appsStore = useAppsStore()
const budgetStore = useBudgetStore()
const statsStore = useCashflowStatsStore()
const recurringStore = useRecurringStore()
const envelopesStore = useEnvelopesStore()

const showCashflow = computed(() => !appsStore.hiddenAppIds.has('cashflow'))
const showEnvelopes = computed(() => !appsStore.hiddenAppIds.has('envelopes'))

const failed = ref(false)

onMounted(async () => {
  try {
    await Promise.all([
      pulseStore.fetch(),
      ...(showCashflow.value
        ? [budgetStore.fetchLeftToSpend(), statsStore.fetchMonthly(), recurringStore.loaded ? Promise.resolve() : recurringStore.fetchAll()]
        : []),
    ])
  } catch (error) {
    failed.value = true
    toast.add({ title: t('pulse.loadFailed'), description: errorMessage(error), color: 'rust' })
  }
})

const entries = computed(() => pulseEntries(pulseStore.pulse?.items ?? []))
const today = computed(() => pulseStore.pulse?.today ?? null)

const leftToSpend = computed(() => budgetStore.leftToSpend)
const months = computed(() => currentAndLastMonth(statsStore.monthly))
const currency = computed(() => statsStore.monthly?.currency)

const nextBills = computed(() => (today.value ? dueWithin(recurringStore.items, today.value, NEXT_DAYS) : []))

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
      <p class="-mt-4 text-[15px] text-muted">
        <template v-if="today">{{ formatDate(today) }} · </template>
        {{ entries.length ? t('pulse.summary', { count: entries.length }, entries.length) : t('pulse.allClear') }}
      </p>

      <section v-if="showCashflow" :aria-label="t('pulse.glanceLabel')" class="grid grid-cols-1 gap-4 md:grid-cols-3">
        <RouterLink :to="cashflowTab('transactions')" class="neu-surface flex flex-col gap-1.5 p-5 hover:ring-1 hover:ring-primary/40">
          <span class="text-xs font-bold tracking-wider text-muted uppercase">{{ t('leftToSpend.title') }}</span>
          <template v-if="leftToSpend && leftToSpend.left !== null">
            <span class="font-heading text-[34px] leading-tight font-extrabold" :class="Number(leftToSpend.left) < 0 ? 'text-rust' : 'text-primary'">
              {{ formatCurrency(leftToSpend.left, leftToSpend.currency) }}
            </span>
            <span class="text-sm text-muted">
              {{ t('pulse.leftPerDay', { amount: formatCurrency(leftToSpend.per_day ?? 0, leftToSpend.currency), date: formatDate(leftToSpend.payday) }) }}
            </span>
          </template>
          <span v-else class="text-sm text-muted">{{ t('pulse.leftUnknown') }}</span>
        </RouterLink>

        <div class="neu-surface flex flex-col gap-1.5 p-5">
          <span class="text-xs font-bold tracking-wider text-muted uppercase">{{ t('pulse.spentThisMonth') }}</span>
          <template v-if="months.current">
            <span class="font-heading text-[34px] leading-tight font-extrabold">{{ formatCurrency(months.current.spending, currency) }}</span>
            <span v-if="months.last" class="text-sm text-muted">
              {{ t('pulse.spentLastMonth', { amount: formatCurrency(months.last.spending, currency), month: formatMonth(months.last.month) }) }}
            </span>
          </template>
        </div>

        <div class="neu-surface flex flex-col gap-1.5 p-5">
          <span class="text-xs font-bold tracking-wider text-muted uppercase">{{ t('pulse.savingsRateIn', { month: months.last ? formatMonth(months.last.month) : '' }) }}</span>
          <template v-if="months.last && months.last.savings_rate !== null">
            <span class="font-heading text-[34px] leading-tight font-extrabold" :class="Number(months.last.savings_rate) < 0 ? 'text-rust' : ''">
              {{ formatShare(Number(months.last.savings_rate)) }}
            </span>
            <span class="text-sm text-muted">
              {{ t('pulse.savingsKept', { net: formatSignedCurrency(Number(months.last.net), currency), income: formatCurrency(months.last.income, currency) }) }}
            </span>
          </template>
          <span v-else class="text-sm text-muted">{{ t('pulse.savingsUnknown') }}</span>
        </div>
      </section>

      <div class="flex flex-wrap items-start gap-5">
        <section aria-labelledby="pulse-needs" class="neu-surface min-w-0 flex-[999_1_560px] py-2">
          <div class="flex flex-wrap items-baseline justify-between gap-3 px-5 pt-3 pb-2">
            <h2 id="pulse-needs" class="text-lg font-extrabold">{{ t('pulse.needsYou') }}</h2>
            <span class="text-sm text-muted">{{ t('pulse.observations') }}</span>
          </div>
          <ul v-if="entries.length" class="flex flex-col">
            <li
              v-for="entry in entries"
              :key="entry.id"
              class="grid grid-cols-[40px_minmax(0,1fr)] items-center gap-x-4 gap-y-3 border-t border-default px-5 py-4 sm:grid-cols-[40px_minmax(0,1fr)_auto]"
            >
              <span class="flex size-10 flex-none items-center justify-center rounded-xl bg-accented" :class="PULSE_LEVEL_STYLE[entry.level].color">
                <UIcon :name="PULSE_LEVEL_STYLE[entry.level].icon" class="size-5" />
              </span>
              <div class="min-w-0">
                <p class="flex flex-wrap items-center gap-2 text-xs font-bold">
                  <span class="tracking-wider uppercase" :class="PULSE_LEVEL_STYLE[entry.level].color">{{ t(`pulse.level.${entry.level}`) }}</span>
                  <span class="text-muted">· {{ appLabel(entry.app) }}</span>
                </p>
                <p class="mt-1 font-bold">{{ entry.title }}</p>
                <p class="text-sm text-muted">{{ entry.detail }}</p>
              </div>
              <UButton :to="entry.to" color="neutral" variant="outline" size="md" class="col-start-2 justify-self-start sm:col-start-3">{{ entry.action }}</UButton>
            </li>
          </ul>
          <div v-else class="flex items-center gap-3 border-t border-default px-5 py-6 text-muted">
            <UIcon name="i-lucide-circle-check" class="size-5 text-primary" />
            {{ failed ? t('pulse.loadFailed') : t('pulse.nothingNeedsYou') }}
          </div>
        </section>

        <div class="flex min-w-0 flex-[1_1_340px] flex-col gap-5">
          <section v-if="showCashflow" aria-labelledby="pulse-next" class="neu-surface py-2">
            <div class="flex items-baseline justify-between gap-3 px-5 pt-3 pb-2">
              <h2 id="pulse-next" class="text-lg font-extrabold">{{ t('pulse.nextDays', { count: NEXT_DAYS }) }}</h2>
              <RouterLink :to="cashflowTab('upcoming')" class="text-sm font-bold text-primary">{{ t('pulse.allUpcoming') }}</RouterLink>
            </div>
            <ul v-if="nextBills.length">
              <li v-for="bill in nextBills" :key="bill.id" class="flex items-center gap-3 border-t border-default px-5 py-3">
                <span class="w-14 flex-none text-sm font-bold text-muted">{{ formatDayMonth(bill.next_date) }}</span>
                <span class="min-w-0 flex-1">
                  <span class="block truncate font-bold">{{ bill.payee_name }}</span>
                  <span class="block text-sm text-muted">{{ t(`recurring.kind.${bill.kind}`) }} · {{ t(`recurring.interval.${bill.interval}`) }}</span>
                </span>
                <span class="flex-none font-bold" :class="bill.kind === 'income' ? 'text-primary' : ''">
                  {{ formatSignedCurrency(bill.kind === 'income' ? Number(bill.amount) : -Number(bill.amount)) }}
                </span>
              </li>
            </ul>
            <p v-else class="border-t border-default px-5 py-4 text-sm text-muted">{{ t('pulse.nothingDue') }}</p>
          </section>

          <section v-if="showEnvelopes && trackedEnvelopes.length" aria-labelledby="pulse-envelopes" class="neu-surface py-2">
            <div class="flex items-baseline justify-between gap-3 px-5 pt-3 pb-1">
              <h2 id="pulse-envelopes" class="text-lg font-extrabold">{{ t('router.envelopes.title') }}</h2>
              <span class="text-sm text-muted">{{ t('pulse.thisMonth') }}</span>
            </div>
            <RouterLink
              v-for="envelope in trackedEnvelopes"
              :key="envelope.id"
              :to="{ name: 'envelope', params: { id: envelope.id } }"
              class="flex flex-col gap-2 px-5 py-3 hover:bg-elevated/50"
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
