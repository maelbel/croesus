<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { useToast } from '@nuxt/ui/composables'
import type { TableColumn, TableRow } from '@nuxt/ui'
import { useAccountsStore } from '../stores/accounts'
import { useCurrencyStore } from '../stores/currency'
import { useValuationsStore } from '../stores/valuations'
import { useAssetsStore } from '../stores/assets'
import { useCashflowStore } from '../stores/cashflow'
import { isCashAccount } from '../lib/cashflow'
import { errorMessage } from '../lib/errors'
import { useCrudForm } from '../composables/useCrudForm'
import { useDeleteAction } from '../composables/useDeleteAction'
import { usePageTitle } from '../composables/usePageTitle'
import {
  ACCOUNT_TYPES,
  ASSET_CLASSES,
  CURRENCIES,
  accountTypeLabel,
  assetClassLabel,
  AUTO_VALUATION_NOTE,
  LEDGER_VALUATION_NOTE,
  type Account,
  type AccountCreate,
  type Asset,
  type Transaction,
  type AssetCreate,
  type AssetUpdate,
  type Valuation,
  type ValuationCreate,
  type ValuationUpdate,
} from '../api/types'
import { deltaColorClass, formatCurrency, formatDate, formatPercent, formatSignedCurrency } from '../lib/format'
import EllipsisMenu from '../components/EllipsisMenu.vue'
import PageLoadingSkeleton from '../components/PageLoadingSkeleton.vue'
import TransactionsTable from '../components/cashflow/TransactionsTable.vue'
import TransactionFormModal from '../components/cashflow/TransactionFormModal.vue'
import ImportSlideover from '../components/cashflow/ImportSlideover.vue'
import ReconciliationAlert from '../components/cashflow/ReconciliationAlert.vue'
import TransferPairModal from '../components/cashflow/TransferPairModal.vue'
import AllocationModal, { type AllocationKind } from '../components/cashflow/AllocationModal.vue'
import AccountContributions from '../components/AccountContributions.vue'
import RecurringList from '../components/cashflow/RecurringList.vue'
import { useRecurringStore } from '../stores/recurring'
import { useAppsStore } from '../stores/apps'
import { cashAccounts } from '../lib/cashflow'
import { usePayeesStore } from '../stores/payees'
import { useCategories } from '../composables/useCategories'

const props = defineProps<{ id: string }>()

const { t } = useI18n()
const router = useRouter()
const toast = useToast()
const accountsStore = useAccountsStore()
const currencyStore = useCurrencyStore()
const valuationsStore = useValuationsStore()
const assetsStore = useAssetsStore()
const cashflowStore = useCashflowStore()
useCategories()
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

const account = computed<Account | null>(
  () => accountsStore.accounts.find((a) => a.id === Number(props.id)) ?? null,
)

// Covers both a bad id in the URL and an account deleted (from another tab,
// or via this page's own delete button) while its page is still open.
watch(
  () => [account.value, accountsStore.loading] as const,
  ([found, loading]) => {
    if (!found && !loading) router.replace('/accounts')
  },
  { immediate: true },
)

usePageTitle(
  () => (account.value ? accountTypeLabel(account.value.type) : ''),
  () => account.value?.name ?? '',
)

const accountTypeOptions = computed(() =>
  ACCOUNT_TYPES.map((value) => ({ label: accountTypeLabel(value), value })),
)
const currencyOptions = computed(() => CURRENCIES.map((value) => ({ label: value, value })))

const accountValuations = computed(() => {
  if (!account.value) return []
  return [...(valuationsStore.byAccount.get(account.value.id) ?? [])].reverse()
})

const accountAssets = computed(() => (account.value ? assetsStore.forAccount(account.value.id) : []))
const hasHoldings = computed(() => accountAssets.value.length > 0)

const currentValue = computed(() => (account.value ? valuationsStore.currentValue(account.value.id) : 0))
const change30d = computed(() => (account.value ? valuationsStore.changeOverDays(account.value.id, 30) : null))

const emergencyRatio = computed(() => {
  const target = Number(account.value?.emergency_fund_target ?? 0)
  return target > 0 ? Math.min(1, currentValue.value / target) : 0
})

const totalMarketValue = computed(() => accountAssets.value.reduce((sum, asset) => sum + marketValue(asset), 0))

function assetClassOptions() {
  return ASSET_CLASSES.map((value) => ({ label: assetClassLabel(value), value }))
}

// Editable directly on the page (no modal) — kept in sync with whichever
// account this route currently points at.
const accountForm = useCrudForm<Account, AccountCreate>({
  entityKey: 'account',
  createDefaults: () => ({
    name: '',
    type: 'checking',
    currency: currencyStore.referenceCurrency,
    institution: null,
    opened_at: null,
    is_emergency_fund: false,
    emergency_fund_target: null,
    notes: null,
  }),
  toFormValues: (a) => ({
    name: a.name,
    type: a.type,
    currency: a.currency,
    institution: a.institution,
    opened_at: a.opened_at,
    is_emergency_fund: a.is_emergency_fund,
    emergency_fund_target: a.emergency_fund_target,
    notes: a.notes,
  }),
  create: (payload) => accountsStore.create(payload),
  update: (id, payload) => accountsStore.update(id, payload),
})

watch(
  account,
  (a) => {
    if (a) accountForm.openEdit(a)
  },
  { immediate: true },
)

// Starts collapsed to a read-only summary — most visits are to check the
// balance/history, not to change the account's own fields. "Edit" reveals
// the same fields in place (still no modal), "Save"/"Cancel" collapse it
// back so the page doesn't stay stuck in form mode after a successful save.
const editingDetails = ref(false)

async function saveAccountDetails() {
  if (await accountForm.submit()) editingDetails.value = false
}

function cancelEditDetails() {
  if (account.value) accountForm.openEdit(account.value)
  editingDetails.value = false
}

const deleteAccount = useDeleteAction('account')

async function removeAccount() {
  if (!account.value) return
  await deleteAccount(t('accounts.deleteConfirm', { name: account.value.name }), async () => {
    await accountsStore.remove(account.value!.id)
    router.push('/accounts')
  })
}

type ValuationFormValues = Omit<ValuationCreate, 'account_id'>

const valuationForm = useCrudForm<Valuation, ValuationFormValues, ValuationUpdate>({
  entityKey: 'valuation',
  createDefaults: () => ({
    date: new Date().toISOString().slice(0, 10),
    value: '',
    note: null,
  }),
  toFormValues: (valuation) => ({
    date: valuation.date,
    value: valuation.value,
    note: valuation.note,
  }),
  create: async (payload) => {
    const created = await valuationsStore.create({ ...payload, account_id: account.value!.id })
    await refreshLedgerIfCash()
    return created
  },
  update: async (id, payload) => {
    const updated = await valuationsStore.update(id, payload)
    await refreshLedgerIfCash()
    return updated
  },
})

const deleteValuation = useDeleteAction('valuation')

async function removeValuation(valuation: Valuation) {
  await deleteValuation(
    t('accountDetail.deleteValuationConfirm', { date: formatDate(valuation.date) }),
    async () => {
      await valuationsStore.remove(valuation.id)
      await refreshLedgerIfCash()
    },
  )
}

// --- Transactions (checking and savings accounts only) ---------------------------------------

const isCash = computed(() => (account.value ? isCashAccount(account.value.type) : false))
const reconciliation = computed(() => (account.value ? cashflowStore.reconciliations[account.value.id] : undefined))
const showReconciliation = computed(
  () => reconciliation.value?.status === 'mismatch' || reconciliation.value?.status === 'no_anchor',
)
const accountTransactions = computed(() =>
  cashflowStore.query.account_id === account.value?.id ? cashflowStore.transactions : [],
)
const importOpen = ref(false)
const transactionForm = ref<InstanceType<typeof TransactionFormModal> | null>(null)
const deleteTransaction = useDeleteAction('transaction')

/** A manual valuation moves the ledger's starting point: the server recomputes the derived
 * values, so reload them along with the reconciliation. */
async function refreshLedgerIfCash() {
  if (account.value && isCash.value) await cashflowStore.refreshAfterLedgerChange(account.value.id)
}

watch(
  () => (isCash.value ? account.value?.id : undefined),
  (accountId) => {
    if (accountId === undefined) return
    cashflowStore.fetchTransactions({ account_id: accountId })
    cashflowStore.fetchReconciliation(accountId)
  },
  { immediate: true },
)

// Bills and income expected on this account, from Cash flow (when it's on).
const recurringStore = useRecurringStore()
const appsStore = useAppsStore()
const accountRecurring = computed(() =>
  isCash.value && !appsStore.hiddenAppIds.has('cashflow')
    ? recurringStore.items.filter((item) => item.account_id === account.value?.id)
    : [],
)
watch(
  isCash,
  (cash) => {
    if (cash && !recurringStore.loaded && !appsStore.hiddenAppIds.has('cashflow')) recurringStore.fetchAll()
  },
  { immediate: true },
)

async function useFileBalance() {
  const r = reconciliation.value
  if (!account.value || !r?.file_balance || !r.file_balance_date) return
  try {
    await valuationsStore.create({ account_id: account.value.id, date: r.file_balance_date, value: r.file_balance, note: null })
    await refreshLedgerIfCash()
  } catch (error) {
    toast.add({ title: t('entities.valuation.saveError'), description: errorMessage(error), color: 'rust' })
  }
}

function removeTransaction(transaction: Transaction) {
  return deleteTransaction(t('cashflow.deleteConfirm', { label: transaction.label_clean }), () =>
    cashflowStore.removeTransaction(transaction),
  )
}

function valuationMenuItems(valuation: Valuation) {
  return [
    { label: t('common.edit'), icon: 'i-lucide-pencil', onSelect: () => valuationForm.openEdit(valuation) },
    { label: t('common.delete'), icon: 'i-lucide-trash-2', color: 'rust' as const, onSelect: () => removeValuation(valuation) },
  ]
}

type AssetFormValues = Omit<AssetCreate, 'account_id'>

const assetForm = useCrudForm<Asset, AssetFormValues, AssetUpdate>({
  entityKey: 'holding',
  createDefaults: () => ({
    name: '',
    symbol: null,
    asset_class: 'stock',
    quantity: '',
    unit_cost: '',
  }),
  toFormValues: (asset) => ({
    name: asset.name,
    symbol: asset.symbol,
    asset_class: asset.asset_class,
    quantity: asset.quantity,
    unit_cost: asset.unit_cost,
  }),
  create: (payload) => assetsStore.create({ ...payload, account_id: account.value!.id }),
  update: (id, payload) => assetsStore.update(id, payload),
})

const activeTab = ref<'history' | 'holdings' | 'transactions'>('history')

// A fresh id in the route (navigating from one account's page straight to
// another's) should reset both forms and land back on the History tab.
watch(
  () => props.id,
  () => {
    valuationForm.openCreate()
    assetForm.openCreate()
    activeTab.value = 'history'
    editingDetails.value = false
  },
)

function costBasis(asset: Asset) {
  return Number(asset.quantity) * Number(asset.unit_cost)
}

/** The live fetched price if one exists yet, otherwise the cost basis price (see ROADMAP.md — automatic
 * price fetching only covers assets with a symbol; everything else always falls back to unit_cost). */
function currentPrice(asset: Asset) {
  return asset.current_price !== null ? Number(asset.current_price) : Number(asset.unit_cost)
}

function marketValue(asset: Asset) {
  return Number(asset.quantity) * currentPrice(asset)
}

function unrealizedGain(asset: Asset): number | null {
  return asset.current_price !== null ? marketValue(asset) - costBasis(asset) : null
}

function weightPct(asset: Asset): number {
  return totalMarketValue.value > 0 ? marketValue(asset) / totalMarketValue.value : 0
}

const totalUnrealizedGain = computed(() => {
  const withPrice = accountAssets.value.filter((asset) => asset.current_price !== null)
  if (withPrice.length === 0) return null
  return withPrice.reduce((sum, asset) => sum + (unrealizedGain(asset) ?? 0), 0)
})

// Biggest holdings first by default — more useful than API/creation order.
const sortedAssets = computed(() => [...accountAssets.value].sort((a, b) => marketValue(b) - marketValue(a)))

const deleteAsset = useDeleteAction('holding')

async function removeAsset(asset: Asset) {
  await deleteAsset(t('accountDetail.removeHoldingConfirm', { name: asset.name }), () => assetsStore.remove(asset.id))
}

function assetMenuItems(asset: Asset) {
  return [
    { label: t('common.edit'), icon: 'i-lucide-pencil', onSelect: () => assetForm.openEdit(asset) },
    { label: t('common.remove'), icon: 'i-lucide-trash-2', color: 'rust' as const, onSelect: () => removeAsset(asset) },
  ]
}

async function refreshPrices() {
  const result = await assetsStore.refreshPrices()
  if (result.failed.length > 0) {
    toast.add({
      title: t('accountDetail.refreshFailedTitle', { symbols: result.failed.join(', ') }),
      description:
        result.updated.length > 0
          ? t('accountDetail.refreshFailedOthersUpdated', result.updated.length)
          : undefined,
      color: 'rust',
    })
  } else if (result.updated.length > 0) {
    toast.add({ title: t('accountDetail.refreshSuccessTitle', result.updated.length), color: 'primary' })
  }
}

const valuationColumns = computed<TableColumn<Valuation>[]>(() => [
  { accessorKey: 'date', header: t('accountDetail.fieldDate') },
  { accessorKey: 'value', header: t('accountDetail.fieldValue'), meta: { class: { th: 'text-right', td: 'text-right whitespace-nowrap' } } },
  { id: 'note', header: t('accountDetail.fieldNote') },
  { id: 'actions', header: '', meta: { class: { td: 'text-right whitespace-nowrap' } } },
])

const holdingsColumns = computed<TableColumn<Asset>[]>(() => [
  { accessorKey: 'name', header: t('accountDetail.columnHolding'), footer: '' },
  { accessorKey: 'quantity', header: t('accountDetail.columnQty'), meta: { class: { th: 'text-right', td: 'text-right whitespace-nowrap' } } },
  { id: 'price', header: t('accountDetail.columnPrice'), meta: { class: { th: 'text-right', td: 'text-right whitespace-nowrap' } } },
  { id: 'marketValue', header: t('accountDetail.columnValue'), meta: { class: { th: 'text-right', td: 'text-right whitespace-nowrap' } }, footer: '' },
  { id: 'actions', header: '', meta: { class: { td: 'text-right whitespace-nowrap' } } },
])

const detailTabs = computed(() => [
  { label: t('accountDetail.tabHistory'), value: 'history', slot: 'history' as const },
  ...(isCash.value ? [{ label: t('cashflow.tabTransactions'), value: 'transactions', slot: 'transactions' as const }] : []),
  { label: t('accountDetail.tabHoldings'), value: 'holdings', slot: 'holdings' as const },
])
</script>

<template>
  <div v-if="account" class="flex flex-col gap-8">
    <RouterLink to="/accounts" class="inline-flex w-fit items-center gap-1 text-sm text-muted hover:text-toned">
      <UIcon name="i-lucide-chevron-left" class="size-3.5" />
      {{ t('accountDetail.backToAccounts') }}
    </RouterLink>

    <section class="neu-surface flex flex-col gap-4 p-5">
      <div class="flex flex-col gap-1">
        <span class="text-xs tracking-wide text-muted uppercase">{{ t('accountDetail.currentValue') }}</span>
        <span class="font-heading text-[40px] leading-none font-extrabold">{{ formatCurrency(currentValue, account.currency) }}</span>
        <span v-if="change30d?.ratio != null" class="text-sm" :class="deltaColorClass(change30d.ratio)">
          {{ formatSignedCurrency(change30d.delta, account.currency) }} ({{ formatPercent(change30d.ratio) }}) · 30 d
        </span>
        <span v-else class="text-sm text-muted">{{ t('accountDetail.noComparisonYet') }}</span>
      </div>

      <div v-if="account.is_emergency_fund && account.emergency_fund_target" class="flex flex-col gap-1.5">
        <span class="stripe-track">
          <span class="stripe-fill" :style="{ width: `${emergencyRatio * 100}%` }" />
        </span>
        <span class="text-sm text-muted">
          {{ t('accountDetail.targetProgress', { current: formatCurrency(currentValue, account.currency), target: formatCurrency(account.emergency_fund_target, account.currency) }) }}
        </span>
      </div>
    </section>

    <section class="flex flex-col gap-4">
      <div class="flex items-center justify-between gap-4">
        <span class="text-xs tracking-wide text-muted uppercase">{{ t('accountDetail.detailsHeading') }}</span>
        <UButton
          v-if="!editingDetails"
          variant="ghost"
          color="neutral"
          size="xs"
          icon="i-lucide-pencil"
          @click="editingDetails = true"
        >
          {{ t('common.edit') }}
        </UButton>
      </div>

      <div class="neu-surface flex flex-col gap-4 p-5">
        <template v-if="!editingDetails">
          <dl class="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div class="flex flex-col gap-0.5">
              <dt class="text-xs text-muted">{{ t('accounts.fieldType') }}</dt>
              <dd class="text-[15px]">{{ accountTypeLabel(account.type) }}</dd>
            </div>
            <div class="flex flex-col gap-0.5">
              <dt class="text-xs text-muted">{{ t('accounts.fieldCurrency') }}</dt>
              <dd class="text-[15px]">{{ account.currency }}</dd>
            </div>
            <div v-if="account.institution" class="flex flex-col gap-0.5">
              <dt class="text-xs text-muted">{{ t('accounts.fieldInstitution') }}</dt>
              <dd class="text-[15px]">{{ account.institution }}</dd>
            </div>
            <div v-if="account.opened_at" class="flex flex-col gap-0.5">
              <dt class="text-xs text-muted">{{ t('accounts.fieldOpenedOn') }}</dt>
              <dd class="text-[15px]">{{ formatDate(account.opened_at) }}</dd>
            </div>
          </dl>
          <p v-if="account.notes" class="text-sm text-muted">{{ account.notes }}</p>
        </template>

        <template v-else>
          <div class="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <UFormField :label="t('accounts.fieldName')">
              <UInput v-model="accountForm.state.form.name" :placeholder="t('accounts.fieldNamePlaceholder')" class="w-full" />
            </UFormField>
            <UFormField :label="t('accounts.fieldType')">
              <USelect v-model="accountForm.state.form.type" :items="accountTypeOptions" class="w-full" />
            </UFormField>
            <UFormField :label="t('accounts.fieldCurrency')">
              <USelect v-model="accountForm.state.form.currency" :items="currencyOptions" class="w-full" />
            </UFormField>
            <UFormField :label="t('accounts.fieldInstitution')">
              <UInput v-model="accountForm.state.form.institution" :placeholder="t('accounts.fieldInstitutionPlaceholder')" class="w-full" />
            </UFormField>
            <UFormField :label="t('accounts.fieldOpenedOn')">
              <UInput v-model="accountForm.state.form.opened_at" type="date" class="w-full" />
            </UFormField>
          </div>
          <div class="flex flex-col gap-3">
            <UCheckbox v-model="accountForm.state.form.is_emergency_fund" :label="t('accounts.emergencyFundCheckbox')" />
            <UFormField v-if="accountForm.state.form.is_emergency_fund" :label="t('accounts.fieldEmergencyTarget')" class="max-w-xs">
              <UInput v-model="accountForm.state.form.emergency_fund_target" type="number" :placeholder="t('accounts.fieldEmergencyTargetPlaceholder')" class="w-full" />
            </UFormField>
          </div>
          <UFormField :label="t('accounts.fieldNotes')">
            <UTextarea v-model="accountForm.state.form.notes" :placeholder="t('accounts.fieldNotesPlaceholder')" class="w-full" />
          </UFormField>
          <div class="flex items-center gap-2.5">
            <UButton :loading="accountForm.state.submitting" @click="saveAccountDetails">
              {{ t('common.save') }}
            </UButton>
            <UButton variant="ghost" color="neutral" :disabled="accountForm.state.submitting" @click="cancelEditDetails">
              {{ t('common.cancel') }}
            </UButton>
          </div>
        </template>

        <div class="flex flex-wrap items-center justify-between gap-3 border-t border-default pt-4">
          <span class="text-sm text-muted">{{ t('accountDetail.deleteAccountHint') }}</span>
          <UButton color="rust" variant="outline" size="sm" class="flex-none" @click="removeAccount">
            {{ t('accountDetail.deleteAccount') }}
          </UButton>
        </div>
      </div>
    </section>

    <template v-if="isCash">
      <TransactionFormModal ref="transactionForm" :accounts="[account]" />
      <TransferPairModal :transaction="pairing" :accounts="cashAccounts(accountsStore.accounts)" @close="pairing = null" />
      <AllocationModal :transaction="allocating?.transaction ?? null" :kind="allocating?.kind ?? 'contribution'" @close="allocating = null" />
      <ImportSlideover v-model:open="importOpen" :accounts="[account]" :account-id="account.id" />
      <ReconciliationAlert
        v-if="showReconciliation && reconciliation"
        :reconciliation="reconciliation"
        :currency="account.currency"
        @use-file-balance="useFileBalance"
      />
    </template>

    <AccountContributions v-if="!isCash" :account="account" />

    <RecurringList v-if="accountRecurring.length" :items="accountRecurring" :accounts="[account]" />

    <UTabs v-model="activeTab" :items="detailTabs" class="w-full">
      <template #transactions>
        <div class="flex flex-col gap-3.5 pt-4">
          <div class="flex flex-wrap justify-end gap-2.5">
            <UButton variant="outline" color="neutral" size="sm" icon="i-lucide-plus" @click="transactionForm?.openCreate(account.id)">
              {{ t('cashflow.addTitle') }}
            </UButton>
            <UButton size="sm" icon="i-lucide-file-up" @click="importOpen = true">{{ t('cashflow.importAction') }}</UButton>
          </div>
          <TransactionsTable
            v-if="accountTransactions.length"
            :transactions="accountTransactions"
            :accounts="[account]"
            @edit="transactionForm?.openEdit($event)"
            @remove="removeTransaction"
            @categorize="(transaction, categoryId) => cashflowStore.categorize([transaction.id], categoryId)"
            @pair="pairing = $event"
            @unpair="(transaction) => cashflowStore.unpairTransfer(transaction)"
            @allocate="(transaction, kind) => (allocating = { transaction, kind })"
            @unallocate="unallocate"
          />
          <UEmpty
            v-else
            icon="i-lucide-arrow-left-right"
            :title="t('cashflow.emptyAccountTitle')"
            :description="t('cashflow.emptyAccountDescription')"
            class="neu-inset"
          />
        </div>
      </template>

      <template #history>
        <div class="flex flex-col gap-3.5 pt-4">
          <p v-if="hasHoldings" class="text-sm text-muted">
            {{ t('accountDetail.autoValueNote') }}
          </p>

          <UForm
            class="neu-inset flex flex-wrap items-end gap-3 p-4"
            @submit="valuationForm.submit()"
          >
            <UFormField :label="t('accountDetail.fieldDate')">
              <UInput v-model="valuationForm.state.form.date" type="date" />
            </UFormField>
            <UFormField :label="t('accountDetail.fieldValue')">
              <UInput v-model="valuationForm.state.form.value" type="number" :placeholder="t('accountDetail.fieldValuePlaceholder')" />
            </UFormField>
            <UFormField :label="t('accountDetail.fieldNote')" class="min-w-[140px] flex-1">
              <UInput v-model="valuationForm.state.form.note" :placeholder="t('accountDetail.fieldNotePlaceholder')" />
            </UFormField>
            <UButton type="submit" :loading="valuationForm.state.submitting">
              {{ valuationForm.state.isEditing ? t('common.save') : t('common.add') }}
            </UButton>
            <UButton
              v-if="valuationForm.state.isEditing"
              variant="ghost"
              color="neutral"
              @click="valuationForm.openCreate()"
            >
              {{ t('common.cancel') }}
            </UButton>
          </UForm>

          <UTable v-if="accountValuations.length > 0" :data="accountValuations" :columns="valuationColumns">
            <template #date-cell="{ row }: { row: TableRow<Valuation> }">
              <span class="text-sm whitespace-nowrap text-muted">{{ formatDate(row.original.date) }}</span>
            </template>
            <template #value-cell="{ row }: { row: TableRow<Valuation> }">
              <span class="text-[15px] font-semibold whitespace-nowrap">{{ formatCurrency(row.original.value, account.currency) }}</span>
            </template>
            <template #note-cell="{ row }: { row: TableRow<Valuation> }">
              <span class="text-sm text-muted">
                <UBadge v-if="row.original.note === AUTO_VALUATION_NOTE" variant="outline" size="sm" icon="i-lucide-refresh-cw">
                  {{ t('accountDetail.autoHoldingsBadge') }}
                </UBadge>
                <UBadge v-else-if="row.original.note === LEDGER_VALUATION_NOTE" variant="outline" size="sm" icon="i-lucide-arrow-left-right">
                  {{ t('accountDetail.ledgerBadge') }}
                </UBadge>
                <template v-else>{{ row.original.note }}</template>
              </span>
            </template>
            <template #actions-cell="{ row }: { row: TableRow<Valuation> }">
              <EllipsisMenu :items="valuationMenuItems(row.original)" size="xs" />
            </template>
          </UTable>
          <UEmpty
            v-else
            icon="i-lucide-line-chart"
            :title="t('accountDetail.emptyValuationsTitle')"
            :description="t('accountDetail.emptyValuationsDescription')"
            class="neu-inset"
          />
        </div>
      </template>

      <template #holdings>
        <div class="flex flex-col gap-3.5 pt-4">
          <UForm class="neu-inset flex flex-wrap items-end gap-3 p-4" @submit="assetForm.submit()">
            <UFormField :label="t('accountDetail.fieldHoldingName')">
              <UInput v-model="assetForm.state.form.name" :placeholder="t('accountDetail.fieldHoldingNamePlaceholder')" />
            </UFormField>
            <UFormField class="w-32">
              <template #label>
                <span class="inline-flex items-center gap-1">
                  {{ t('accountDetail.fieldSymbol') }}
                  <UTooltip :text="t('accountDetail.fieldSymbolTooltip')">
                    <UIcon name="i-lucide-info" class="text-muted" />
                  </UTooltip>
                </span>
              </template>
              <UInput v-model="assetForm.state.form.symbol" :placeholder="t('accountDetail.fieldSymbolPlaceholder')" class="w-full" />
            </UFormField>
            <UFormField :label="t('accountDetail.fieldClass')">
              <USelect v-model="assetForm.state.form.asset_class" :items="assetClassOptions()" class="w-36" />
            </UFormField>
            <div class="flex items-end gap-3">
              <UFormField :label="t('accountDetail.fieldQuantity')">
                <UInput v-model="assetForm.state.form.quantity" type="number" :placeholder="t('accountDetail.fieldQuantityPlaceholder')" class="w-24" />
              </UFormField>
              <UFormField :label="t('accountDetail.fieldUnitCost')">
                <UInput v-model="assetForm.state.form.unit_cost" type="number" :placeholder="t('accountDetail.fieldUnitCostPlaceholder')" class="w-28" />
              </UFormField>
            </div>
            <UButton type="submit" :loading="assetForm.state.submitting">
              {{ assetForm.state.isEditing ? t('common.save') : t('common.add') }}
            </UButton>
            <UButton
              v-if="assetForm.state.isEditing"
              variant="ghost"
              color="neutral"
              @click="assetForm.openCreate()"
            >
              {{ t('common.cancel') }}
            </UButton>
          </UForm>

          <UTable v-if="accountAssets.length > 0" :data="sortedAssets" :columns="holdingsColumns">
            <template #name-cell="{ row }: { row: TableRow<Asset> }">
              <div class="flex flex-col gap-0.5">
                <span class="text-[15px] font-semibold whitespace-nowrap">{{ row.original.name }}</span>
                <span class="text-sm text-muted">
                  {{ assetClassLabel(row.original.asset_class) }}
                  <template v-if="row.original.symbol"> · {{ row.original.symbol }}</template>
                </span>
                <span v-if="accountAssets.length > 1" class="text-xs text-muted">
                  {{ t('accountDetail.weightPct', { pct: Math.round(weightPct(row.original) * 100) }) }}
                </span>
              </div>
            </template>
            <template #name-footer>
              <span class="text-sm text-muted">
                {{ t('accountDetail.holdingsFooter', accountAssets.length) }}
                <template v-if="totalUnrealizedGain !== null">
                  ·
                  <span :class="deltaColorClass(totalUnrealizedGain)">{{ formatSignedCurrency(totalUnrealizedGain, account.currency) }}</span>
                  {{ t('accountDetail.unrealizedSuffix') }}
                </template>
              </span>
            </template>
            <template #quantity-cell="{ row }: { row: TableRow<Asset> }">
              <span class="whitespace-nowrap text-sm text-muted">{{ row.original.quantity }}</span>
            </template>
            <template #price-cell="{ row }: { row: TableRow<Asset> }">
              <UTooltip :text="row.original.price_updated_at ? t('accountDetail.livePriceAsOf', { date: formatDate(row.original.price_updated_at) }) : t('accountDetail.noLivePriceYet')">
                <span class="inline-flex items-center gap-1 whitespace-nowrap text-sm text-muted">
                  {{ formatCurrency(currentPrice(row.original), account.currency) }}
                  <UIcon v-if="row.original.current_price !== null" name="i-lucide-radio" class="text-primary" />
                </span>
              </UTooltip>
            </template>
            <template #marketValue-cell="{ row }: { row: TableRow<Asset> }">
              <div class="text-[15px] font-semibold">{{ formatCurrency(marketValue(row.original), account.currency) }}</div>
              <div v-if="unrealizedGain(row.original) !== null" class="text-xs" :class="deltaColorClass(unrealizedGain(row.original))">
                {{ formatSignedCurrency(unrealizedGain(row.original)!, account.currency) }}
              </div>
            </template>
            <template #marketValue-footer>
              <span class="text-sm font-semibold whitespace-nowrap">{{ formatCurrency(totalMarketValue, account.currency) }}</span>
            </template>
            <template #actions-header>
              <div v-if="accountAssets.some((asset) => asset.symbol)" class="flex justify-end">
                <UButton
                  variant="ghost"
                  color="neutral"
                  size="xs"
                  icon="i-lucide-refresh-cw"
                  :loading="assetsStore.refreshingPrices"
                  :disabled="assetsStore.refreshingPrices"
                  @click="refreshPrices"
                >
                  {{ assetsStore.refreshingPrices ? t('accountDetail.refreshing') : t('accountDetail.refresh') }}
                </UButton>
              </div>
            </template>
            <template #actions-cell="{ row }: { row: TableRow<Asset> }">
              <EllipsisMenu :items="assetMenuItems(row.original)" size="xs" />
            </template>
          </UTable>
          <UEmpty
            v-else
            icon="i-lucide-briefcase"
            :title="t('accountDetail.emptyHoldingsTitle')"
            :description="t('accountDetail.emptyHoldingsDescription')"
            class="neu-inset"
          />
        </div>
      </template>
    </UTabs>
  </div>

  <PageLoadingSkeleton v-else />
</template>
