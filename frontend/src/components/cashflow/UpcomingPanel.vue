<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useToast } from '@nuxt/ui/composables'
import type { TableColumn } from '@nuxt/ui'
import type { Account, ExpectedPayment } from '../../api/types'
import { useRecurringStore } from '../../stores/recurring'
import { errorMessage } from '../../lib/errors'
import { formatCurrency, formatDate, formatSignedCurrency } from '../../lib/format'
import { goesNegative, suggestionsFor } from '../../lib/recurring'
import ProjectionChart from './ProjectionChart.vue'
import RecurringSuggestions from './RecurringSuggestions.vue'
import SubscriptionsTable from './SubscriptionsTable.vue'
import PageLoadingSkeleton from '../PageLoadingSkeleton.vue'

const props = defineProps<{ accounts: Account[] }>()
const { t } = useI18n()
const toast = useToast()
const recurringStore = useRecurringStore()

// Checking accounts first: that's where bills and salaries usually land.
const ordered = computed(() => [...props.accounts].sort((a, b) => Number(b.type === 'checking') - Number(a.type === 'checking')))
const accountId = ref<number | undefined>(ordered.value[0]?.id)
const accountOptions = computed(() => ordered.value.map((account) => ({ label: account.name, value: account.id })))
const account = computed(() => props.accounts.find((a) => a.id === accountId.value))
const currency = computed(() => account.value?.currency)

const upcoming = computed(() => (accountId.value !== undefined ? recurringStore.upcoming[accountId.value] : undefined))
const suggestions = computed(() => suggestionsFor(recurringStore.items, accountId.value))
const loading = ref(false)

const expectedColumns = computed<TableColumn<ExpectedPayment>[]>(() => [
  { id: 'date', header: t('upcoming.columnDate'), meta: { class: { td: 'whitespace-nowrap text-muted font-bold' } } },
  { id: 'payee', header: t('upcoming.columnPayee') },
  { id: 'amount', header: t('upcoming.columnAmount'), meta: { class: { th: 'text-right', td: 'text-right whitespace-nowrap' } } },
])
const detecting = ref(false)

async function load() {
  if (accountId.value === undefined) return
  loading.value = true
  try {
    await Promise.all([recurringStore.loaded ? Promise.resolve() : recurringStore.fetchAll(), recurringStore.fetchUpcoming(accountId.value)])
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
      <section aria-labelledby="projection-title" class="neu-surface flex flex-col gap-4 bg-default p-5">
        <div>
          <h2 id="projection-title" class="text-xs font-bold tracking-wider text-muted uppercase">{{ t('upcoming.projectionTitle') }}</h2>
          <template v-if="upcoming.lowest">
            <p class="mt-2 font-heading text-[32px] leading-tight font-extrabold">
              {{ formatCurrency(upcoming.lowest.balance, currency) }}
              <span class="text-base font-bold" :class="goesNegative(upcoming) ? 'text-rust' : 'text-muted'">
                {{ t('upcoming.lowestOn', { date: formatDate(upcoming.lowest.date) }) }}
              </span>
            </p>
            <p class="mt-1 text-sm text-muted">
              {{
                t('upcoming.projectionExplained', {
                  balance: formatCurrency(upcoming.balance ?? 0, currency),
                  daily: formatCurrency(upcoming.daily_spending, currency),
                })
              }}
              <template v-if="upcoming.next_income">{{ t('upcoming.nextIncome', { date: formatDate(upcoming.next_income) }) }}</template>
            </p>
          </template>
          <p v-else class="mt-2 text-sm text-muted">{{ t('upcoming.noBalance') }}</p>
        </div>
        <ProjectionChart v-if="upcoming.projection.length" :upcoming="upcoming" :currency="currency" />
      </section>

      <div class="flex flex-wrap items-start gap-5">
        <section aria-labelledby="expected-title" class="neu-surface min-w-0 flex-[999_1_480px] bg-default py-2">
          <div class="flex flex-wrap items-baseline justify-between gap-3 px-5 pt-3 pb-2">
            <h2 id="expected-title" class="text-lg font-extrabold">{{ t('upcoming.expectedTitle') }}</h2>
            <span class="text-sm text-muted">{{ t('upcoming.expectedHint') }}</span>
          </div>
          <UTable v-if="upcoming.payments.length" :data="upcoming.payments" :columns="expectedColumns">
            <template #date-cell="{ row }">{{ formatDate(row.original.date) }}</template>
            <template #payee-cell="{ row }">
              <span class="block font-bold whitespace-normal">{{ row.original.payee_name }}</span>
              <span class="block text-xs text-muted">
                {{ t(`recurring.kind.${row.original.kind}`) }} · {{ t(`recurring.interval.${row.original.interval}`) }}
              </span>
            </template>
            <template #amount-cell="{ row }">
              <span class="font-extrabold" :class="row.original.kind === 'income' ? 'text-primary' : ''">
                {{ formatSignedCurrency(Number(row.original.amount), currency) }}
              </span>
            </template>
          </UTable>
          <p v-else class="border-t border-default px-5 py-4 text-sm text-muted">{{ t('upcoming.expectedEmpty') }}</p>
        </section>

        <div class="flex min-w-0 flex-[1_1_360px] flex-col gap-5">
          <RecurringSuggestions :suggestions="suggestions" :currency="currency" />
          <SubscriptionsTable v-if="recurringStore.subscriptions" :subscriptions="recurringStore.subscriptions" />
        </div>
      </div>
    </template>
  </div>
</template>
