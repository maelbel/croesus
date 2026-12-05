<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useAccountsStore } from '../stores/accounts'
import { useCashflowStore } from '../stores/cashflow'
import { usePageAction, useSecondaryPageAction } from '../composables/usePageAction'
import { useDeleteAction } from '../composables/useDeleteAction'
import { cashAccounts, totals } from '../lib/cashflow'
import { deltaColorClass, formatCurrency } from '../lib/format'
import type { Transaction } from '../api/types'
import TransactionsTable from '../components/cashflow/TransactionsTable.vue'
import TransactionFormModal from '../components/cashflow/TransactionFormModal.vue'
import ImportSlideover from '../components/cashflow/ImportSlideover.vue'
import ImportsList from '../components/cashflow/ImportsList.vue'
import PageLoadingSkeleton from '../components/PageLoadingSkeleton.vue'

const { t } = useI18n()
const accountsStore = useAccountsStore()
const cashflowStore = useCashflowStore()
const remove = useDeleteAction('transaction')

const accounts = computed(() => cashAccounts(accountsStore.accounts))
const allAccounts = 'all'
const accountFilter = ref<number | typeof allAccounts>(allAccounts)
const search = ref('')
const dateFrom = ref('')
const dateTo = ref('')
const activeTab = ref<'transactions' | 'imports'>('transactions')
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
  })
}

// Search waits for a pause in typing; the other filters apply at once.
let searchTimer: ReturnType<typeof setTimeout> | undefined
watch(search, () => {
  clearTimeout(searchTimer)
  searchTimer = setTimeout(load, 300)
})
watch([accountFilter, dateFrom, dateTo], load)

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
  { label: t('cashflow.tabImports'), value: 'imports', slot: 'imports' as const },
])

function removeTransaction(transaction: Transaction) {
  return remove(t('cashflow.deleteConfirm', { label: transaction.label_clean }), () =>
    cashflowStore.removeTransaction(transaction),
  )
}
</script>

<template>
  <div class="flex flex-col gap-7">
    <TransactionFormModal ref="transactionForm" :accounts="accounts" />
    <ImportSlideover v-model:open="importOpen" :accounts="accounts" />

    <UEmpty
      v-if="accounts.length === 0 && !accountsStore.loading"
      icon="i-lucide-wallet"
      :title="t('cashflow.noCashAccountsTitle')"
      :description="t('cashflow.noCashAccountsDescription')"
      :actions="[{ label: t('cashflow.goToAccounts'), to: '/accounts', color: 'neutral', variant: 'outline' }]"
      class="neu-inset"
    />

    <UTabs v-else v-model="activeTab" :items="tabs" class="w-full">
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
            :transactions="cashflowStore.transactions"
            :accounts="accounts"
            show-account
            @edit="transactionForm?.openEdit($event)"
            @remove="removeTransaction"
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
