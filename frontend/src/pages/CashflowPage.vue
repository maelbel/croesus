<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute } from 'vue-router'
import { useAccountsStore } from '../stores/accounts'
import { useCashflowStore } from '../stores/cashflow'
import { usePageAction, useSecondaryPageAction } from '../composables/usePageAction'
import { useDeleteAction } from '../composables/useDeleteAction'
import { cashAccounts, collapseTransfers, totals } from '../lib/cashflow'
import { deltaColorClass, formatCurrency } from '../lib/format'
import type { Transaction } from '../api/types'
import TransactionsTable from '../components/cashflow/TransactionsTable.vue'
import TransferPairModal from '../components/cashflow/TransferPairModal.vue'
import AllocationModal, { type AllocationKind } from '../components/cashflow/AllocationModal.vue'
import PayeesList from '../components/cashflow/PayeesList.vue'
import { usePayeesStore } from '../stores/payees'
import TransactionFormModal from '../components/cashflow/TransactionFormModal.vue'
import ImportSlideover from '../components/cashflow/ImportSlideover.vue'
import ImportsList from '../components/cashflow/ImportsList.vue'
import PageLoadingSkeleton from '../components/PageLoadingSkeleton.vue'
import CashflowInbox from '../components/cashflow/CashflowInbox.vue'
import CategoriesManager from '../components/cashflow/CategoriesManager.vue'
import RulesManager from '../components/cashflow/RulesManager.vue'
import CategoryPicker from '../components/cashflow/CategoryPicker.vue'
import LeftToSpendCard from '../components/cashflow/LeftToSpendCard.vue'
import UpcomingPanel from '../components/cashflow/UpcomingPanel.vue'
import { useCategories } from '../composables/useCategories'
import { errorMessage } from '../lib/errors'
import { useToast } from '@nuxt/ui/composables'

const { t } = useI18n()
const accountsStore = useAccountsStore()
const cashflowStore = useCashflowStore()
const remove = useDeleteAction('transaction')
const toast = useToast()
useCategories({ withRules: true })
const payeesStore = usePayeesStore()
if (!payeesStore.loaded) payeesStore.fetchAll()
const pairing = ref<Transaction | null>(null)
const allocating = ref<{ transaction: Transaction; kind: AllocationKind } | null>(null)

async function unallocate(transaction: Transaction, kind: AllocationKind) {
  try {
    if (kind === 'contribution') await cashflowStore.setContribution(transaction, null)
    else await cashflowStore.setRepayment(transaction, null)
  } catch (error) {
    toast.add({ title: t('allocations.saveFailed'), description: errorMessage(error), color: 'rust' })
  }
}
// A transfer between two listed accounts is shown once, on its money-out side.
const rows = computed(() => collapseTransfers(cashflowStore.transactions))

const accounts = computed(() => cashAccounts(accountsStore.accounts))
const allAccounts = 'all'
const accountFilter = ref<number | typeof allAccounts>(allAccounts)
const search = ref('')
const dateFrom = ref('')
const dateTo = ref('')
const categoryFilter = ref<number | null>(null)
const route = useRoute()
const TABS = ['transactions', 'upcoming', 'inbox', 'payees', 'imports', 'categories'] as const
type Tab = (typeof TABS)[number]
// A link can open a tab directly (?tab=inbox), e.g. from a Pulse item.
const tabFromQuery = (value: unknown): Tab => (TABS as readonly unknown[]).includes(value) ? (value as Tab) : 'transactions'
const activeTab = ref<Tab>(tabFromQuery(route.query.tab))
watch(
  () => route.query.tab,
  (tab) => {
    if (tab) activeTab.value = tabFromQuery(tab)
  },
)
const importOpen = ref(false)
const transactionForm = ref<InstanceType<typeof TransactionFormModal> | null>(null)

const accountOptions = computed(() => [
  { label: t('cashflow.allAccounts'), value: allAccounts },
  ...accounts.value.map((account) => ({ label: account.name, value: account.id })),
])

function load() {
  return cashflowStore.fetchTransactions({
    account_id: accountFilter.value === allAccounts ? undefined : accountFilter.value,
    date_from: dateFrom.value || undefined,
    date_to: dateTo.value || undefined,
    search: search.value || undefined,
    category_id: categoryFilter.value ?? undefined,
  })
}

// Search waits for a pause in typing; the other filters apply at once.
let searchTimer: ReturnType<typeof setTimeout> | undefined
watch(search, () => {
  clearTimeout(searchTimer)
  searchTimer = setTimeout(load, 300)
})
watch([accountFilter, dateFrom, dateTo, categoryFilter], load)

onMounted(() => {
  load()
  cashflowStore.fetchImports()
})

const initialLoading = computed(() => cashflowStore.loading && cashflowStore.transactions.length === 0)
// Totals only make sense in one currency: hidden when the listed accounts mix currencies.
const summaryCurrency = computed(() => {
  const byId = new Map(accounts.value.map((account) => [account.id, account.currency]))
  const currencies = new Set(cashflowStore.transactions.map((tx) => byId.get(tx.account_id)))
  return currencies.size === 1 ? [...currencies][0] : undefined
})
const summary = computed(() => (summaryCurrency.value ? totals(cashflowStore.transactions) : null))

usePageAction(() => t('cashflow.importAction'), () => (importOpen.value = true))
useSecondaryPageAction(() => t('cashflow.addTitle'), () => transactionForm.value?.openCreate())

const tabs = computed(() => [
  { label: t('cashflow.tabTransactions'), value: 'transactions', slot: 'transactions' as const },
  { label: t('upcoming.tab'), value: 'upcoming', slot: 'upcoming' as const },
  { label: t('inbox.tab'), value: 'inbox', slot: 'inbox' as const },
  { label: t('payees.tab'), value: 'payees', slot: 'payees' as const },
  { label: t('cashflow.tabImports'), value: 'imports', slot: 'imports' as const },
  { label: t('categories.tab'), value: 'categories', slot: 'categories' as const },
])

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
  <div class="flex flex-col gap-7">
    <TransactionFormModal ref="transactionForm" :accounts="accounts" />
    <TransferPairModal :transaction="pairing" :accounts="accounts" @close="pairing = null" />
    <AllocationModal :transaction="allocating?.transaction ?? null" :kind="allocating?.kind ?? 'contribution'" @close="allocating = null" />
    <ImportSlideover v-model:open="importOpen" :accounts="accounts" />

    <UEmpty
      v-if="accounts.length === 0 && !accountsStore.loading"
      icon="i-lucide-wallet"
      :title="t('cashflow.noCashAccountsTitle')"
      :description="t('cashflow.noCashAccountsDescription')"
      :actions="[{ label: t('cashflow.goToAccounts'), to: '/accounts', color: 'neutral', variant: 'outline' }]"
      class="neu-inset"
    />

    <LeftToSpendCard v-if="accounts.length" />

    <UTabs
      v-if="accounts.length || accountsStore.loading"
      v-model="activeTab"
      :items="tabs"
      class="w-full"
      :ui="{ list: 'overflow-x-auto', trigger: 'flex-none sm:flex-1', label: 'whitespace-nowrap overflow-visible' }"
    >
      <template #transactions>
        <div class="flex flex-col gap-4 pt-4">
          <div class="neu-inset flex flex-wrap items-end gap-3 p-4">
            <UFormField :label="t('cashflow.fieldAccount')">
              <USelect v-model="accountFilter" :items="accountOptions" class="w-48" />
            </UFormField>
            <UFormField :label="t('cashflow.filterFrom')">
              <UInput v-model="dateFrom" type="date" class="w-40" />
            </UFormField>
            <UFormField :label="t('cashflow.filterTo')">
              <UInput v-model="dateTo" type="date" class="w-40" />
            </UFormField>
            <UFormField :label="t('cashflow.columnCategory')">
              <CategoryPicker v-model="categoryFilter" :none-label="t('categories.all')" />
            </UFormField>
            <UFormField :label="t('cashflow.filterSearch')" class="min-w-48 flex-1">
              <UInput v-model="search" icon="i-lucide-search" :placeholder="t('cashflow.filterSearchPlaceholder')" class="w-full" />
            </UFormField>
          </div>

          <div v-if="summary" class="flex flex-wrap gap-5 text-sm text-muted">
            <span>{{ t('cashflow.moneyIn') }} <b class="text-toned">{{ formatCurrency(summary.inflow, summaryCurrency) }}</b></span>
            <span>{{ t('cashflow.moneyOut') }} <b class="text-toned">{{ formatCurrency(summary.outflow, summaryCurrency) }}</b></span>
            <span>{{ t('cashflow.net') }} <b :class="deltaColorClass(summary.net)">{{ formatCurrency(summary.net, summaryCurrency) }}</b></span>
          </div>

          <PageLoadingSkeleton v-if="initialLoading" :rows="6" />
          <TransactionsTable
            v-else-if="cashflowStore.transactions.length"
            :transactions="rows"
            :lookup="cashflowStore.transactions"
            :accounts="accounts"
            show-account
            @edit="transactionForm?.openEdit($event)"
            @remove="removeTransaction"
            @categorize="categorize"
            @pair="pairing = $event"
            @unpair="unpair"
            @allocate="(transaction, kind) => (allocating = { transaction, kind })"
            @unallocate="unallocate"
          />
          <UEmpty
            v-else
            icon="i-lucide-arrow-left-right"
            :title="t('cashflow.emptyTitle')"
            :description="t('cashflow.emptyDescription')"
            class="neu-inset"
          />
        </div>
      </template>

      <template #upcoming>
        <div class="pt-4">
          <UpcomingPanel v-if="activeTab === 'upcoming'" :accounts="accounts" />
        </div>
      </template>

      <template #inbox>
        <div class="pt-4">
          <CashflowInbox v-if="activeTab === 'inbox'" :accounts="accounts" />
        </div>
      </template>

      <template #categories>
        <div class="flex flex-col gap-10 pt-4">
          <RulesManager :accounts="accounts" />
          <CategoriesManager />
        </div>
      </template>

      <template #payees>
        <div class="pt-4">
          <PayeesList v-if="activeTab === 'payees'" />
        </div>
      </template>

      <template #imports>
        <div class="pt-4">
          <ImportsList v-if="cashflowStore.imports.length" :imports="cashflowStore.imports" :accounts="accounts" />
          <UEmpty
            v-else
            icon="i-lucide-file-up"
            :title="t('cashflow.noImportsTitle')"
            :description="t('cashflow.noImportsDescription')"
            class="neu-inset"
          />
        </div>
      </template>
    </UTabs>
  </div>
</template>
