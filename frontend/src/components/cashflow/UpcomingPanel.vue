<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useToast } from '@nuxt/ui/composables'
import { accountTypeLabel, type Account } from '../../api/types'
import { useRecurringStore } from '../../stores/recurring'
import { usePulseStore } from '../../stores/pulse'
import { usePageTitle } from '../../composables/usePageTitle'
import { CASHFLOW_TAB_LABELS } from '../../lib/cashflowTabs'
import { errorMessage } from '../../lib/errors'
import { formatCurrency, formatDayHeading, formatShortMonth, formatSignedCurrency } from '../../lib/format'
import { belowBuffer, suggestionsFor } from '../../lib/recurring'
import { checkingFirst } from '../../lib/cashflow'
import ProjectionChart from './ProjectionChart.vue'
import RecurringSuggestions from './RecurringSuggestions.vue'
import SubscriptionsTable from './SubscriptionsTable.vue'
import PageLoadingSkeleton from '../PageLoadingSkeleton.vue'

const props = defineProps<{ accounts: Account[] }>()
const { t } = useI18n()
const toast = useToast()
const recurringStore = useRecurringStore()
const pulseStore = usePulseStore()

const ordered = computed(() => checkingFirst(props.accounts))
const accountId = ref<number | undefined>(ordered.value[0]?.id)
const accountOptions = computed(() => ordered.value.map((account) => ({ label: account.name, value: account.id })))
const account = computed(() => props.accounts.find((a) => a.id === accountId.value))
const currency = computed(() => account.value?.currency)

// As designed: the account being projected is the page's kicker ("Compte courant · Checking").
usePageTitle(
  () => (account.value ? `${account.value.name} · ${accountTypeLabel(account.value.type)}` : t('router.cashflow.kicker')),
  () => t(CASHFLOW_TAB_LABELS.upcoming),
)

const upcoming = computed(() => (accountId.value !== undefined ? recurringStore.upcoming[accountId.value] : undefined))
const suggestions = computed(() => suggestionsFor(recurringStore.items, accountId.value))
const loading = ref(false)

const detecting = ref(false)

async function load() {
  if (accountId.value === undefined) return
  loading.value = true
  try {
    await Promise.all([
      recurringStore.loaded ? Promise.resolve() : recurringStore.fetchAll(),
      recurringStore.fetchUpcoming(accountId.value),
      pulseStore.settings ? Promise.resolve() : pulseStore.fetchSettings(),
    ])
  } catch (error) {
    toast.add({ title: t('upcoming.loadFailed'), description: errorMessage(error), color: 'rust' })
  } finally {
    loading.value = false
  }
}

async function detect() {
  detecting.value = true
  try {
    const found = await recurringStore.detect()
    toast.add({ title: t('recurring.detected', { count: found.length }, found.length), color: 'primary' })
  } catch (error) {
    toast.add({ title: t('recurring.saveFailed'), description: errorMessage(error), color: 'rust' })
  } finally {
    detecting.value = false
  }
}

onMounted(load)
watch(accountId, load)
</script>

<template>
  <div class="flex flex-col gap-5">
    <div class="flex flex-wrap items-end justify-between gap-3">
      <UFormField :label="t('cashflow.fieldAccount')">
        <USelect v-model="accountId" :items="accountOptions" class="w-56" />
      </UFormField>
      <UButton color="neutral" variant="outline" icon="i-lucide-scan-search" :loading="detecting" @click="detect">
        {{ t('recurring.detect') }}
      </UButton>
    </div>

    <PageLoadingSkeleton v-if="loading && !upcoming" :rows="5" />

    <template v-else-if="upcoming">
      <section aria-labelledby="projection-title" class="neu-surface bg-default p-6">
        <div class="flex flex-wrap items-end justify-between gap-4">
          <div>
            <h2 id="projection-title" class="text-xs font-bold tracking-[0.06em] text-muted uppercase">{{ t('upcoming.projectionTitle') }}</h2>
            <template v-if="upcoming.lowest">
              <p class="mt-2 font-heading text-4xl leading-[1.1] font-extrabold">
                {{ formatCurrency(upcoming.lowest.balance, currency) }}
                <!-- Red once it dips below the low-balance buffer, the line Pulse warns at. -->
                <span class="text-base font-bold" :class="belowBuffer(upcoming, pulseStore.settings?.low_balance_buffer) ? 'text-rust' : 'text-muted'">
                  {{ t('upcoming.lowestOn', { date: formatDayHeading(upcoming.lowest.date) }) }}
                </span>
              </p>
              <p class="mt-1.5 text-sm text-muted">
                {{
                  t('upcoming.projectionExplained', {
                    balance: formatCurrency(upcoming.balance ?? 0, currency),
                    daily: formatCurrency(upcoming.daily_spending, currency),
                  })
                }}
                <template v-if="upcoming.next_income">{{ t('upcoming.nextIncome', { date: formatDayHeading(upcoming.next_income) }) }}</template>
              </p>
            </template>
            <p v-else class="mt-2 text-sm text-muted">{{ t('upcoming.noBalance') }}</p>
          </div>
          <div v-if="upcoming.projection.length" class="flex flex-wrap gap-4 text-[13px] text-muted" aria-hidden="true">
            <span class="flex items-center gap-1.5"><span class="h-[3px] w-4 rounded-sm bg-primary" />{{ t('upcoming.legendProjected') }}</span>
            <span v-if="upcoming.lowest" class="flex items-center gap-1.5"><span class="size-2.5 rounded-full bg-rust" />{{ t('upcoming.legendLowest') }}</span>
          </div>
        </div>
        <ProjectionChart v-if="upcoming.projection.length" class="mt-6" :upcoming="upcoming" :currency="currency" />
      </section>

      <div class="flex flex-wrap items-start gap-5">
        <section aria-labelledby="expected-title" class="neu-surface min-w-0 flex-[999_1_520px] bg-default py-2">
          <div class="flex flex-wrap items-baseline justify-between gap-3 px-6 pt-4 pb-2">
            <h2 id="expected-title" class="text-lg font-extrabold">{{ t('upcoming.expectedTitle') }}</h2>
            <span class="text-[13px] text-muted">{{ t('upcoming.expectedHint') }}</span>
          </div>
          <!-- As designed: the month over the day, the payee and its rhythm, then the signed amount. -->
          <ul v-if="upcoming.payments.length">
            <li
              v-for="payment in upcoming.payments"
              :key="`${payment.recurring_id}:${payment.date}`"
              class="flex items-center gap-3.5 border-t border-default px-6 py-3"
            >
              <span class="w-11 flex-none text-center leading-[1.15]">
                <span class="block text-[11px] font-bold text-muted uppercase">{{ formatShortMonth(payment.date) }}</span>
                <span class="block text-lg font-extrabold">{{ Number(payment.date.slice(8, 10)) }}</span>
              </span>
              <span class="min-w-0 flex-1">
                <span class="block truncate text-[15px] font-bold">{{ payment.payee_name }}</span>
                <span class="block text-[13px] text-muted">{{ t(`recurring.kind.${payment.kind}`) }} · {{ t(`recurring.interval.${payment.interval}`) }}</span>
              </span>
              <span class="flex-none text-[15px] font-extrabold whitespace-nowrap" :class="payment.kind === 'income' ? 'text-primary' : ''">
                {{ formatSignedCurrency(Number(payment.amount), currency) }}
              </span>
            </li>
          </ul>
          <p v-else class="border-t border-default px-6 py-4 text-sm text-muted">{{ t('upcoming.expectedEmpty') }}</p>
        </section>

        <div class="flex min-w-0 flex-[1_1_400px] flex-col gap-5">
          <RecurringSuggestions :suggestions="suggestions" :currency="currency" />
          <SubscriptionsTable v-if="recurringStore.subscriptions" :subscriptions="recurringStore.subscriptions" />
        </div>
      </div>
    </template>
  </div>
</template>
