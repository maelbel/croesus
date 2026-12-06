<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useToast } from '@nuxt/ui/composables'
import { useCashflowStore } from '../../../stores/cashflow'
import { usePayeesStore } from '../../../stores/payees'
import { usePageAction, useSecondaryPageAction } from '../../../composables/usePageAction'
import { useDeleteAction } from '../../../composables/useDeleteAction'
import { useCashAccounts } from '../../../composables/useCashAccounts'
import {
  TRANSACTION_FILTERS,
  addMonths,
  collapseTransfers,
  filterCounts,
  matchesFilter,
  matchesSearch,
  monthRange,
  monthTotals,
  type TransactionFilter,
} from '../../../lib/cashflow'
import { formatCurrency, formatMonthYear, formatShare, formatShortMonth, formatSignedCurrency } from '../../../lib/format'
import { errorMessage } from '../../../lib/errors'
import type { Transaction } from '../../../api/types'
import TransactionList from '../TransactionList.vue'
import TransferPairModal from '../TransferPairModal.vue'
import AllocationModal, { type AllocationKind } from '../AllocationModal.vue'
import TransactionFormModal from '../TransactionFormModal.vue'
import ImportSlideover from '../ImportSlideover.vue'
import LeftToSpendCard from '../LeftToSpendCard.vue'
import PageLoadingSkeleton from '../../PageLoadingSkeleton.vue'

// Cash flow's first section, one month at a time: "Left to spend", the month's totals, then its
// transactions by day with a search box and filter chips. Totals, chip counts and the list all come
// from the same loaded month, so a chip's count is always the number of rows it shows.
const { t } = useI18n()
const cashflowStore = useCashflowStore()
const payeesStore = usePayeesStore()
const remove = useDeleteAction('transaction')
const toast = useToast()
const accounts = useCashAccounts()

const pairing = ref<Transaction | null>(null)
const allocating = ref<{ transaction: Transaction; kind: AllocationKind } | null>(null)
const importOpen = ref(false)
const transactionForm = ref<InstanceType<typeof TransactionFormModal> | null>(null)

usePageAction(() => t('cashflow.importAction'), () => (importOpen.value = true))
useSecondaryPageAction(() => t('cashflow.addTitle'), () => transactionForm.value?.openCreate())

const now = new Date()
const currentMonth = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-01`
const month = ref(currentMonth)

const allAccounts = 'all'
const accountFilter = ref<number | typeof allAccounts>(allAccounts)
const accountOptions = computed(() => [
  { label: t('cashflow.allAccounts'), value: allAccounts },
  ...accounts.value.map((account) => ({ label: account.name, value: account.id })),
])

const search = ref('')
const filter = ref<TransactionFilter>('all')

// The API's largest page: a month's transactions fit in it.
const MONTH_LIMIT = 1000

function load() {
  return cashflowStore.fetchTransactions({
    account_id: accountFilter.value === allAccounts ? undefined : accountFilter.value,
    ...monthRange(month.value),
    limit: MONTH_LIMIT,
  })
}
watch([month, accountFilter], load, { immediate: true })

const monthTransactions = computed(() => cashflowStore.transactions)
// Totals only make sense in one currency: hidden when the listed accounts mix currencies.
const currency = computed(() => {
  const byId = new Map(accounts.value.map((account) => [account.id, account.currency]))
  const currencies = new Set(monthTransactions.value.map((tx) => byId.get(tx.account_id)))
  return currencies.size === 1 ? [...currencies][0] : undefined
})
const totals = computed(() => (currency.value ? monthTotals(monthTransactions.value) : null))

const cards = computed(() => {
  if (!totals.value) return []
  const money = (value: number) => formatSignedCurrency(value, currency.value)
  const name = formatShortMonth(month.value)
  return [
    { key: 'income', label: t('cashflow.monthIncome', { month: name }), value: money(totals.value.income), class: 'text-primary' },
    { key: 'spending', label: t('cashflow.monthSpending', { month: name }), value: money(-totals.value.spending), class: '' },
    {
      key: 'kept',
      label: t('cashflow.monthKept', { month: name }),
      value: money(totals.value.kept),
      class: totals.value.kept < 0 ? 'text-rust' : '',
      extra: totals.value.savingsRate !== null ? formatShare(totals.value.savingsRate) : null,
    },
    {
      key: 'moved',
      label: t('cashflow.monthMoved'),
      value: formatCurrency(totals.value.moved, currency.value),
      class: '',
      note: t('cashflow.monthMovedNote'),
    },
  ]
})

// A transfer between two listed accounts is shown once, on its money-out side.
const searched = computed(() =>
  collapseTransfers(monthTransactions.value).filter((transaction) =>
    matchesSearch(
      transaction,
      search.value,
      transaction.payee_id !== null ? payeesStore.byId.get(transaction.payee_id)?.name : undefined,
    ),
  ),
)
const counts = computed(() => filterCounts(searched.value))
const rows = computed(() => searched.value.filter((transaction) => matchesFilter(transaction, filter.value)))

const loading = computed(() => cashflowStore.loading && monthTransactions.value.length === 0)

async function unallocate(transaction: Transaction, kind: AllocationKind) {
  try {
    if (kind === 'contribution') await cashflowStore.setContribution(transaction, null)
    else await cashflowStore.setRepayment(transaction, null)
  } catch (error) {
    toast.add({ title: t('allocations.saveFailed'), description: errorMessage(error), color: 'rust' })
  }
}

async function unpair(transaction: Transaction) {
  try {
    await cashflowStore.unpairTransfer(transaction)
  } catch (error) {
    toast.add({ title: t('transfers.pairFailed'), description: errorMessage(error), color: 'rust' })
  }
}

async function categorize(transaction: Transaction, categoryId: number | null) {
  try {
    await cashflowStore.categorize([transaction.id], categoryId)
  } catch (error) {
    toast.add({ title: t('entities.transaction.saveError'), description: errorMessage(error), color: 'rust' })
  }
}

function removeTransaction(transaction: Transaction) {
  return remove(t('cashflow.deleteConfirm', { label: transaction.label_clean }), () =>
    cashflowStore.removeTransaction(transaction),
  )
}
</script>

<template>
  <div class="flex flex-col gap-6">
    <TransactionFormModal ref="transactionForm" :accounts="accounts" />
    <TransferPairModal :transaction="pairing" :accounts="accounts" @close="pairing = null" />
    <AllocationModal :transaction="allocating?.transaction ?? null" :kind="allocating?.kind ?? 'contribution'" @close="allocating = null" />
    <ImportSlideover v-model:open="importOpen" :accounts="accounts" />

    <LeftToSpendCard v-if="accounts.length" />

    <div class="flex flex-wrap items-center justify-between gap-3">
      <div class="flex items-center gap-1">
        <UButton
          icon="i-lucide-chevron-left"
          color="neutral"
          variant="ghost"
          :aria-label="t('cashflow.monthPrevious')"
          @click="month = addMonths(month, -1)"
        />
        <h2 class="min-w-44 text-center text-lg font-extrabold">{{ formatMonthYear(month) }}</h2>
        <UButton
          icon="i-lucide-chevron-right"
          color="neutral"
          variant="ghost"
          :aria-label="t('cashflow.monthNext')"
          :disabled="month >= currentMonth"
          @click="month = addMonths(month, 1)"
        />
      </div>
      <USelect v-model="accountFilter" :items="accountOptions" :aria-label="t('cashflow.fieldAccount')" class="w-48" />
    </div>

    <section
      v-if="cards.length"
      :aria-label="t('cashflow.monthTotals', { month: formatMonthYear(month) })"
      class="grid grid-cols-[repeat(auto-fit,minmax(200px,1fr))] gap-4"
    >
      <UCard v-for="card in cards" :key="card.key" :ui="{ root: 'rounded-2xl bg-elevated ring-0', body: 'px-5 py-[18px] sm:px-5 sm:py-[18px]' }">
        <p class="text-xs font-bold tracking-wider text-muted uppercase">{{ card.label }}</p>
        <p class="mt-1.5 text-[26px] leading-tight font-extrabold" :class="card.class">
          {{ card.value }}
          <span v-if="card.extra" class="text-[15px] text-muted">{{ card.extra }}</span>
        </p>
        <p v-if="card.note" class="text-[13px] text-muted">{{ card.note }}</p>
      </UCard>
    </section>

    <UCard
      :ui="{
        root: 'overflow-hidden rounded-2xl bg-elevated ring-0 divide-y divide-default',
        header: 'px-5 py-4 sm:px-5',
        body: 'p-0 sm:p-0',
      }"
    >
      <template #header>
        <div class="flex flex-wrap items-center gap-2.5">
          <UInput
            v-model="search"
            type="search"
            icon="i-lucide-search"
            size="lg"
            :placeholder="t('cashflow.searchPlaceholder')"
            :aria-label="t('cashflow.searchLabel')"
            class="min-w-0 flex-[1_1_220px]"
          />
          <div role="group" :aria-label="t('cashflow.filterLabel')" class="flex flex-wrap gap-1.5">
            <UButton
              v-for="option in TRANSACTION_FILTERS"
              :key="option"
              :color="filter === option ? 'primary' : 'neutral'"
              :variant="filter === option ? 'solid' : 'outline'"
              size="lg"
              class="rounded-full text-[13px] font-bold"
              :aria-pressed="filter === option"
              @click="filter = option"
            >
              {{ t(`cashflow.filter_${option}`) }}
              <span class="opacity-70">{{ counts[option] }}</span>
            </UButton>
          </div>
        </div>
      </template>

      <PageLoadingSkeleton v-if="loading" :rows="6" class="p-5" />
      <TransactionList
        v-else-if="rows.length"
        :transactions="rows"
        :lookup="monthTransactions"
        :accounts="accounts"
        :currency="currency"
        :show-account="accountFilter === allAccounts && accounts.length > 1"
        @edit="transactionForm?.openEdit($event)"
        @remove="removeTransaction"
        @categorize="categorize"
        @pair="pairing = $event"
        @unpair="unpair"
        @allocate="(transaction, kind) => (allocating = { transaction, kind })"
        @unallocate="unallocate"
      />
      <UEmpty
        v-else-if="monthTransactions.length === 0"
        icon="i-lucide-arrow-left-right"
        :title="t('cashflow.emptyMonthTitle', { month: formatMonthYear(month) })"
        :description="t('cashflow.emptyDescription')"
        variant="naked"
      />
      <p v-else class="px-5 py-10 text-center text-sm text-muted">
        {{ filter === 'uncategorized' && !search.trim() ? t('cashflow.emptyUncategorized') : t('cashflow.emptyFiltered') }}
      </p>
    </UCard>
  </div>
</template>
