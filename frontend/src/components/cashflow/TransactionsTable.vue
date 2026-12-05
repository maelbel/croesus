<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import type { TableColumn, TableRow } from '@nuxt/ui'
import type { Account, Transaction } from '../../api/types'
import { deltaColorClass, formatCurrency, formatDate } from '../../lib/format'
import EllipsisMenu from '../EllipsisMenu.vue'
import CategoryPicker from './CategoryPicker.vue'
import { usePayeesStore } from '../../stores/payees'
import { useAccountsStore } from '../../stores/accounts'
import { useLiabilitiesStore } from '../../stores/liabilities'
import type { AllocationKind } from './AllocationModal.vue'

const props = withDefaults(
  defineProps<{
    transactions: Transaction[]
    accounts: Account[]
    /** Show which account each row belongs to (the Cash flow page lists several). */
    showAccount?: boolean
    /** Every loaded transaction, to name the other account of a transfer whose other side
     * isn't a listed row (e.g. collapsed). */
    lookup?: Transaction[]
    /** Show the row menu (edit, transfer, delete). */
    actions?: boolean
  }>(),
  { showAccount: false, lookup: () => [], actions: true },
)

const emit = defineEmits<{
  edit: [transaction: Transaction]
  remove: [transaction: Transaction]
  categorize: [transaction: Transaction, categoryId: number | null]
  pair: [transaction: Transaction]
  unpair: [transaction: Transaction]
  allocate: [transaction: Transaction, kind: AllocationKind]
  unallocate: [transaction: Transaction, kind: AllocationKind]
}>()

const { t } = useI18n()

const accountsById = computed(() => new Map(props.accounts.map((account) => [account.id, account])))
const payeesStore = usePayeesStore()
const accountsStore = useAccountsStore()
const liabilitiesStore = useLiabilitiesStore()

/** "Contribution to PEA" / "Repayment of Prêt auto", when the debit is one. */
function allocation(transaction: Transaction): string | null {
  if (transaction.contribution_to != null) {
    const name = accountsStore.accounts.find((a) => a.id === transaction.contribution_to)?.name ?? '…'
    return t('allocations.contributionTo', { name })
  }
  if (transaction.repayment_of != null) {
    const name = liabilitiesStore.liabilities.find((l) => l.id === transaction.repayment_of)?.name ?? '…'
    return t('allocations.repaymentOf', { name })
  }
  return null
}

function allocationItems(transaction: Transaction) {
  if (Number(transaction.amount) >= 0 || transaction.transfer_with != null) return []
  return [
    transaction.contribution_to == null
      ? { label: t('allocations.markContribution'), icon: 'i-lucide-piggy-bank', onSelect: () => emit('allocate', transaction, 'contribution') }
      : { label: t('allocations.unmarkContribution'), icon: 'i-lucide-unlink', onSelect: () => emit('unallocate', transaction, 'contribution') },
    transaction.repayment_of == null
      ? { label: t('allocations.markRepayment'), icon: 'i-lucide-landmark', onSelect: () => emit('allocate', transaction, 'repayment') }
      : { label: t('allocations.unmarkRepayment'), icon: 'i-lucide-unlink', onSelect: () => emit('unallocate', transaction, 'repayment') },
  ]
}
const transactionsById = computed(
  () => new Map([...props.lookup, ...props.transactions].map((transaction) => [transaction.id, transaction])),
)

/** "Checking → Livret A" for a transfer, from the money-out side to the money-in side. */
function transferRoute(transaction: Transaction): string | null {
  if (transaction.transfer_with == null) return null
  const other = transactionsById.value.get(transaction.transfer_with)
  const name = (id?: number) => (id !== undefined ? accountsById.value.get(id)?.name : undefined) ?? '…'
  const [from, to] = Number(transaction.amount) < 0 ? [transaction.account_id, other?.account_id] : [other?.account_id, transaction.account_id]
  return `${name(from)} → ${name(to)}`
}

const columns = computed<TableColumn<Transaction>[]>(() => [
  { accessorKey: 'date', header: t('cashflow.columnDate') },
  { id: 'label', header: t('cashflow.columnLabel') },
  ...(props.showAccount ? [{ id: 'account', header: t('cashflow.columnAccount') }] : []),
  { id: 'category', header: t('cashflow.columnCategory') },
  { id: 'amount', header: t('cashflow.columnAmount'), meta: { class: { th: 'text-right', td: 'text-right whitespace-nowrap' } } },
  ...(props.actions ? [{ id: 'actions', header: '', meta: { class: { td: 'text-right whitespace-nowrap' } } }] : []),
])

function menuItems(transaction: Transaction) {
  return [
    { label: t('common.edit'), icon: 'i-lucide-pencil', onSelect: () => emit('edit', transaction) },
    transaction.transfer_with == null
      ? { label: t('transfers.markAsTransfer'), icon: 'i-lucide-arrow-left-right', onSelect: () => emit('pair', transaction) }
      : { label: t('transfers.notATransfer'), icon: 'i-lucide-unlink', onSelect: () => emit('unpair', transaction) },
    ...allocationItems(transaction),
    { label: t('common.delete'), icon: 'i-lucide-trash-2', color: 'rust' as const, onSelect: () => emit('remove', transaction) },
  ]
}
</script>

<template>
  <UTable :data="transactions" :columns="columns">
    <template #date-cell="{ row }: { row: TableRow<Transaction> }">
      <span class="text-sm whitespace-nowrap text-muted">{{ formatDate(row.original.date) }}</span>
    </template>
    <template #label-cell="{ row }: { row: TableRow<Transaction> }">
      <!-- Bank text is untrusted: always rendered as plain text, never as HTML. -->
      <div class="flex min-w-0 flex-col gap-0.5">
        <span class="truncate text-[15px] font-semibold" :title="row.original.label">{{ row.original.label_clean }}</span>
        <span v-if="transferRoute(row.original)" class="inline-flex items-center gap-1 truncate text-sm text-muted">
          <UIcon name="i-lucide-arrow-left-right" class="flex-none" />{{ t('transfers.route', { route: transferRoute(row.original) }) }}
        </span>
        <RouterLink
          v-else-if="row.original.payee_id !== null && payeesStore.byId.get(row.original.payee_id)"
          :to="{ name: 'payee', params: { id: row.original.payee_id } }"
          class="truncate text-sm text-muted hover:text-toned"
        >
          {{ payeesStore.byId.get(row.original.payee_id)?.name }}
        </RouterLink>
        <span v-if="allocation(row.original)" class="truncate text-sm text-muted">{{ allocation(row.original) }}</span>
        <span v-if="row.original.note" class="truncate text-sm text-muted">{{ row.original.note }}</span>
      </div>
    </template>
    <template #account-cell="{ row }: { row: TableRow<Transaction> }">
      <span class="text-sm whitespace-nowrap text-muted">{{ accountsById.get(row.original.account_id)?.name ?? '—' }}</span>
    </template>
    <template #category-cell="{ row }: { row: TableRow<Transaction> }">
      <!-- A transfer is neither income nor spending: it needs no category. -->
      <UBadge v-if="row.original.transfer_with !== null" variant="outline" color="neutral" size="sm">{{ t('transfers.badge') }}</UBadge>
      <UBadge v-else-if="row.original.contribution_to !== null" variant="outline" color="neutral" size="sm">{{ t('allocations.contributionBadge') }}</UBadge>
      <span v-else class="inline-flex items-center gap-1">
        <CategoryPicker
          :model-value="row.original.category_id"
          size="xs"
          @update:model-value="emit('categorize', row.original, $event)"
        />
        <UTooltip v-if="row.original.category_source === 'rule'" :text="t('categories.setByRule')">
          <UIcon name="i-lucide-wand-sparkles" class="text-muted" />
        </UTooltip>
      </span>
    </template>
    <template #amount-cell="{ row }: { row: TableRow<Transaction> }">
      <span class="text-[15px] font-semibold" :class="deltaColorClass(Number(row.original.amount))">
        {{ formatCurrency(row.original.amount, accountsById.get(row.original.account_id)?.currency) }}
      </span>
    </template>
    <template #actions-cell="{ row }: { row: TableRow<Transaction> }">
      <EllipsisMenu :items="menuItems(row.original)" size="xs" />
    </template>
  </UTable>
</template>
