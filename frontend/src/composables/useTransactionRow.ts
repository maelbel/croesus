import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import type { Account, Transaction } from '../api/types'
import type { AllocationKind } from '../components/cashflow/AllocationModal.vue'
import { useAccountsStore } from '../stores/accounts'
import { useLiabilitiesStore } from '../stores/liabilities'

/** What a transaction row can ask its page to do (its ⋯ menu). */
export interface TransactionRowActions {
  edit: (transaction: Transaction) => void
  remove: (transaction: Transaction) => void
  pair: (transaction: Transaction) => void
  unpair: (transaction: Transaction) => void
  allocate: (transaction: Transaction, kind: AllocationKind) => void
  unallocate: (transaction: Transaction, kind: AllocationKind) => void
}

/** What a transaction row shows besides its own fields, and its ⋯ menu: shared by the
 * transactions table (account and payee pages) and Cash flow's list. */
export function useTransactionRow(
  accounts: () => Account[],
  /** Every loaded transaction, to name the other account of a transfer whose other side isn't listed. */
  lookup: () => Transaction[],
  /** Leave out when the rows have no ⋯ menu. */
  actions?: TransactionRowActions,
) {
  const { t } = useI18n()
  const accountsStore = useAccountsStore()
  const liabilitiesStore = useLiabilitiesStore()

  const accountsById = computed(() => new Map(accounts().map((account) => [account.id, account])))
  const transactionsById = computed(() => new Map(lookup().map((transaction) => [transaction.id, transaction])))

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

  /** "Checking → Livret A" for a transfer, from the money-out side to the money-in side. */
  function transferRoute(transaction: Transaction): string | null {
    if (transaction.transfer_with == null) return null
    const other = transactionsById.value.get(transaction.transfer_with)
    const name = (id?: number) => (id !== undefined ? accountsById.value.get(id)?.name : undefined) ?? '…'
    const [from, to] =
      Number(transaction.amount) < 0 ? [transaction.account_id, other?.account_id] : [other?.account_id, transaction.account_id]
    return `${name(from)} → ${name(to)}`
  }

  function allocationItems(transaction: Transaction, actions: TransactionRowActions) {
    if (Number(transaction.amount) >= 0 || transaction.transfer_with != null) return []
    return [
      transaction.contribution_to == null
        ? { label: t('allocations.markContribution'), icon: 'i-lucide-piggy-bank', onSelect: () => actions.allocate(transaction, 'contribution') }
        : { label: t('allocations.unmarkContribution'), icon: 'i-lucide-unlink', onSelect: () => actions.unallocate(transaction, 'contribution') },
      transaction.repayment_of == null
        ? { label: t('allocations.markRepayment'), icon: 'i-lucide-landmark', onSelect: () => actions.allocate(transaction, 'repayment') }
        : { label: t('allocations.unmarkRepayment'), icon: 'i-lucide-unlink', onSelect: () => actions.unallocate(transaction, 'repayment') },
    ]
  }

  function menuItems(transaction: Transaction) {
    if (!actions) return []
    return [
      { label: t('common.edit'), icon: 'i-lucide-pencil', onSelect: () => actions.edit(transaction) },
      transaction.transfer_with == null
        ? { label: t('transfers.markAsTransfer'), icon: 'i-lucide-arrow-left-right', onSelect: () => actions.pair(transaction) }
        : { label: t('transfers.notATransfer'), icon: 'i-lucide-unlink', onSelect: () => actions.unpair(transaction) },
      ...allocationItems(transaction, actions),
      { label: t('common.delete'), icon: 'i-lucide-trash-2', color: 'rust' as const, onSelect: () => actions.remove(transaction) },
    ]
  }

  return { accountsById, allocation, transferRoute, menuItems }
}
