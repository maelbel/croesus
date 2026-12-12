import { computed, watch, type ComputedRef } from 'vue'
import { useI18n } from 'vue-i18n'
import type { RouteLocationRaw } from 'vue-router'
import type { Transaction } from '../api/types'
import { envelopeForCategory, envelopesForCategories } from '../lib/cashflow'
import { cashflowTab } from '../lib/cashflowTabs'
import { formatCurrency, formatDate } from '../lib/format'
import { importPage } from '../lib/importHub'
import { useAccountsStore } from '../stores/accounts'
import { useCashflowStore } from '../stores/cashflow'
import { useCategoriesStore } from '../stores/categories'
import { useEnvelopesStore } from '../stores/envelopes'
import { useLiabilitiesStore } from '../stores/liabilities'
import { usePayeesStore } from '../stores/payees'
import { useRecurringStore } from '../stores/recurring'

export interface TransactionLink {
  key: string
  icon: string
  label: string
  meta: string
  to: RouteLocationRaw
}

/** Where else a transaction shows up ("Linked in other apps" in its panel): the envelope its
 * category fills, its payee, its recurring payment, what it contributes to or repays, the other
 * side of a transfer, and the import it came from. Each one links to its own page. */
export function useTransactionLinks(
  transaction: () => Transaction | null,
  /** Every loaded transaction, to find the other side of a transfer. */
  lookup: () => Transaction[],
): ComputedRef<TransactionLink[]> {
  const { t } = useI18n()
  const accountsStore = useAccountsStore()
  const cashflowStore = useCashflowStore()
  const categoriesStore = useCategoriesStore()
  const envelopesStore = useEnvelopesStore()
  const liabilitiesStore = useLiabilitiesStore()
  const payeesStore = usePayeesStore()
  const recurringStore = useRecurringStore()

  // Recurring payments load with the Upcoming tab: fetch them the first time one is needed here.
  watch(
    () => transaction()?.recurring_of,
    (recurringId) => {
      if (recurringId != null && !recurringStore.loaded) recurringStore.fetchAll().catch(() => undefined)
    },
    { immediate: true },
  )

  const parentOf = (categoryId: number) => categoriesStore.byId.get(categoryId)?.parent_id ?? null
  const accountName = (id: number) => accountsStore.accounts.find((account) => account.id === id)?.name ?? '…'

  return computed(() => {
    const tx = transaction()
    if (!tx) return []
    const links: TransactionLink[] = []

    // A split transaction's parts may fill several envelopes.
    const categories = tx.splits.length ? tx.splits.map((part) => part.category_id) : [tx.category_id]
    for (const envelope of envelopesForCategories(categories, parentOf, envelopesStore.envelopes)) {
      // A split's share in this envelope: its parts whose category the envelope fills.
      const share = tx.splits
        .filter((part) => envelopeForCategory(part.category_id, parentOf, [envelope]) !== undefined)
        .reduce((sum, part) => sum + Math.abs(Math.round(Number(part.amount) * 100)), 0)
      const left = formatCurrency(envelope.current_amount)
      links.push({
        key: `envelope-${envelope.id}`,
        icon: 'i-lucide-mail',
        label: t('panel.links.envelope', { name: envelope.name }),
        meta: !envelope.linked
          ? t('panel.links.envelopeMeta')
          : tx.splits.length
            ? t('panel.links.envelopeShare', { left, part: formatCurrency(share / 100) })
            : t('panel.links.envelopeLeft', { amount: left }),
        to: { name: 'envelope', params: { id: envelope.id } },
      })
    }

    const payee = tx.payee_id !== null ? payeesStore.byId.get(tx.payee_id) : undefined
    if (payee) {
      links.push({
        key: 'payee',
        icon: 'i-lucide-user',
        label: payee.name,
        meta: t('panel.links.payeeMeta', { count: payee.transaction_count }, payee.transaction_count),
        to: { name: 'payee', params: { id: payee.id } },
      })
    }

    const recurring = tx.recurring_of != null ? recurringStore.items.find((item) => item.id === tx.recurring_of) : undefined
    if (recurring) {
      links.push({
        key: 'recurring',
        icon: 'i-lucide-repeat',
        label: `${recurring.payee_name} · ${t(`recurring.interval.${recurring.interval}`)}`,
        meta: t('panel.links.recurringMeta', { date: formatDate(recurring.next_date) }),
        to: cashflowTab('upcoming'),
      })
    }

    if (tx.contribution_to != null) {
      links.push({
        key: 'contribution',
        icon: 'i-lucide-trending-up',
        label: accountName(tx.contribution_to),
        meta: t('allocations.contributionBadge'),
        to: { name: 'account', params: { id: tx.contribution_to } },
      })
    }

    if (tx.repayment_of != null) {
      const liability = liabilitiesStore.liabilities.find((item) => item.id === tx.repayment_of)
      links.push({
        key: 'repayment',
        icon: 'i-lucide-landmark',
        label: liability?.name ?? '…',
        meta: t('allocations.repaymentBadge'),
        to: { name: 'liability', params: { id: tx.repayment_of } },
      })
    }

    if (tx.transfer_with != null) {
      const other = lookup().find((item) => item.id === tx.transfer_with)
      if (other) {
        links.push({
          key: 'transfer',
          icon: 'i-lucide-arrow-left-right',
          label: accountName(other.account_id),
          meta: t('panel.links.transferMeta', { amount: formatCurrency(other.amount) }),
          to: { name: 'account', params: { id: other.account_id } },
        })
      }
    }

    const bankImport = tx.import_id !== null ? cashflowStore.imports.find((item) => item.id === tx.import_id) : undefined
    if (bankImport) {
      links.push({
        key: 'import',
        icon: 'i-lucide-file-down',
        label: bankImport.file_name,
        meta: t('panel.links.importMeta', { date: formatDate(bankImport.imported_at), format: bankImport.format.toUpperCase() }),
        to: importPage({ account: bankImport.account_id, kind: 'bank' }),
      })
    }
    return links
  })
}
