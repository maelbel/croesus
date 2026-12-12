<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'
import { useToast } from '@nuxt/ui/composables'
import { useCashflowStore } from '../../../stores/cashflow'
import { usePayeesStore } from '../../../stores/payees'
import { useAssistantStore } from '../../../stores/assistant'
import { useMediaQuery } from '../../../composables/useIsMobile'
import { usePageAction, useSecondaryPageAction } from '../../../composables/usePageAction'
import { useDeleteAction } from '../../../composables/useDeleteAction'
import { useCashAccounts } from '../../../composables/useCashAccounts'
import {
  TRANSACTION_FILTERS,
  addMonths,
  collapseTransfers,
  filterCounts,
  isTransactionFilter,
  matchesFilter,
  matchesSearch,
  monthRange,
  monthTotals,
  type TransactionFilter,
} from '../../../lib/cashflow'
import { formatCurrency, formatMonthYear, formatShare, formatShortMonth, formatSignedCurrency } from '../../../lib/format'
import { errorMessage } from '../../../lib/errors'
import { importPage } from '../../../lib/importHub'
import type { Transaction } from '../../../api/types'
import TransactionList from '../TransactionList.vue'
import TransactionPanel from '../TransactionPanel.vue'
import TransferPairModal from '../TransferPairModal.vue'
import AllocationModal, { type AllocationKind } from '../AllocationModal.vue'
import TransactionFormModal from '../TransactionFormModal.vue'
import LeftToSpendCard from '../LeftToSpendCard.vue'
import PageLoadingSkeleton from '../../PageLoadingSkeleton.vue'

// Cash flow's first section, one month at a time: "Left to spend", the month's totals, then its
// transactions by day with a search box and filter chips. Totals, chip counts and the list all come
// from the same loaded month, so a chip's count is always the number of rows it shows. Choosing a
// row opens it in the detail panel: beside the list on wide screens, in a slide-over otherwise.
// A link can open the Uncategorized filter (?filter=uncategorized) or one transaction, on its own
// month, with a category the Assistant proposes for it (?transaction=…&category=…).
const { t } = useI18n()
const cashflowStore = useCashflowStore()
const payeesStore = usePayeesStore()
const assistant = useAssistantStore()
const route = useRoute()
const router = useRouter()
const remove = useDeleteAction('transaction')
const toast = useToast()
const accounts = useCashAccounts()

const pairing = ref<Transaction | null>(null)
const allocating = ref<{ transaction: Transaction; kind: AllocationKind } | null>(null)
const transactionForm = ref<InstanceType<typeof TransactionFormModal> | null>(null)

usePageAction(() => t('cashflow.importAction'), () => router.push(importPage({ kind: 'bank' })))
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

// --- The open transaction ---

const wide = useMediaQuery('(min-width: 1024px)')
const selectedId = ref<number | null>(null)
// Kept while it's in the month even when a filter hides it (e.g. just categorized under Uncategorized).
const selected = computed(() => monthTransactions.value.find((transaction) => transaction.id === selectedId.value) ?? null)
// On a wide screen the panel is always there: it opens the first row until one is chosen.
watch(
  [rows, wide],
  () => {
    if (wide.value && !selected.value && rows.value.length) selectedId.value = rows.value[0].id
  },
  { immediate: true },
)
const slideoverOpen = computed({
  get: () => !wide.value && selected.value !== null,
  set: (open) => {
    if (!open) selectedId.value = null
  },
})

/** Open what a link points at: a filter, or one transaction on its own month. */
async function openFromLink() {
  const linked = route.query.filter
  if (isTransactionFilter(linked)) filter.value = linked
  if (typeof route.query.search === 'string') search.value = route.query.search
  // ?account=… (from an account's details): that account's transactions.
  const accountId = Number(route.query.account)
  if (accounts.value.some((account) => account.id === accountId)) accountFilter.value = accountId
  const transactionId = Number(route.query.transaction)
  if (!transactionId) return
  try {
    const transaction = await cashflowStore.fetchTransaction(transactionId)
    month.value = `${transaction.date.slice(0, 7)}-01`
    selectedId.value = transactionId
    const categoryId = Number(route.query.category)
    if (categoryId && transaction.category_id === null) assistant.proposeCategory(transactionId, categoryId)
  } catch {
    // Deleted since the link was made: the month stays as it is.
  }
}
onMounted(() => {
  assistant.ensureSettings().catch(() => undefined)
  openFromLink()
})
watch(() => route.query, openFromLink)

// --- Suggestions from the Assistant, for what's still uncategorized ---

const suggesting = ref(false)
async function suggestCategories() {
  suggesting.value = true
  try {
    const found = await assistant.suggestCategories(rows.value.slice(0, 30).map((transaction) => transaction.id))
    if (!found.length) toast.add({ title: t('cashflow.noSuggestions'), color: 'neutral' })
    else if (!selected.value || selected.value.category_id !== null) selectedId.value = found[0].transaction_id
  } catch (error) {
    toast.add({ title: t('cashflow.suggestFailed'), description: errorMessage(error), color: 'rust' })
  } finally {
    suggesting.value = false
  }
}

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

function removeTransaction(transaction: Transaction) {
  return remove(t('cashflow.deleteConfirm', { label: transaction.label_clean }), async () => {
    await cashflowStore.removeTransaction(transaction)
    if (selectedId.value === transaction.id) selectedId.value = null
  })
}
</script>

<template>
  <!-- Line height 1.5, as in the design (the app's body uses 1.62). -->
  <div class="flex flex-col gap-6">
    <TransactionFormModal ref="transactionForm" :accounts="accounts" />
    <TransferPairModal :transaction="pairing" :accounts="accounts" @close="pairing = null" />
    <AllocationModal :transaction="allocating?.transaction ?? null" :kind="allocating?.kind ?? 'contribution'" @close="allocating = null" />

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

    <div class="flex items-start gap-5">
      <UCard
        class="min-w-0 flex-1"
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
              :ui="{ base: 'min-h-11' }"
            />
            <UToggleGroup
              :aria-label="t('cashflow.filterLabel')"
              :items="TRANSACTION_FILTERS.map((option) => ({ value: option, class: 'min-h-11 rounded-full py-0 text-[13px] font-bold' }))"
              :model-value="filter"
              color="neutral"
              variant="outline"
              active-color="primary"
              active-variant="solid"
              size="lg"
              :ui="{ root: 'flex flex-wrap gap-1.5' }"
              @update:model-value="(value: unknown) => value && (filter = value as (typeof TRANSACTION_FILTERS)[number])"
            >
              <template #default="{ item }">
                {{ t(`cashflow.filter_${item.value}`) }}
                <span class="opacity-70">{{ counts[item.value as (typeof TRANSACTION_FILTERS)[number]] }}</span>
              </template>
            </UToggleGroup>
            <UButton
              v-if="filter === 'uncategorized' && assistant.suggestsCategories && rows.length"
              icon="i-lucide-sparkles"
              color="neutral"
              variant="outline"
              size="lg"
              class="min-h-11 rounded-full py-0 text-[13px] font-bold"
              :loading="suggesting"
              @click="suggestCategories"
            >
              {{ t('cashflow.suggestCategories') }}
            </UButton>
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
          :selected-id="selectedId"
          @select="selectedId = $event.id"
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

      <UCard
        v-if="wide && selected"
        as="aside"
        :aria-label="t('panel.title')"
        class="sticky top-6 w-[340px] flex-none"
        :ui="{ root: 'rounded-2xl bg-elevated ring-0', body: 'p-6 sm:p-6' }"
      >
        <TransactionPanel
          :transaction="selected"
          :accounts="accounts"
          :lookup="monthTransactions"
          @edit="transactionForm?.openEdit($event)"
          @remove="removeTransaction"
          @pair="pairing = $event"
          @unpair="unpair"
          @allocate="(transaction, kind) => (allocating = { transaction, kind })"
          @unallocate="unallocate"
        />
      </UCard>
    </div>

    <USlideover v-model:open="slideoverOpen" :title="t('panel.title')" side="right" :ui="{ content: 'bg-elevated' }">
      <template #body>
        <TransactionPanel
          v-if="selected"
          :transaction="selected"
          :accounts="accounts"
          :lookup="monthTransactions"
          @edit="transactionForm?.openEdit($event)"
          @remove="removeTransaction"
          @pair="pairing = $event"
          @unpair="unpair"
          @allocate="(transaction, kind) => (allocating = { transaction, kind })"
          @unallocate="unallocate"
        />
      </template>
    </USlideover>
  </div>
</template>
