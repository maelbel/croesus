import { defineStore } from 'pinia'
import { ref } from 'vue'
import { api } from '../api/client'
import type {
  AccountContributions,
  BankImport,
  SavedCsvLayout,
  CsvDelimiter,
  CsvLayout,
  FileInspection,
  LinkedTransactions,
  ImportPreview,
  Reconciliation,
  SplitPart,
  Transaction,
  TransactionCreate,
  TransactionQuery,
  TransactionUpdate,
} from '../api/types'
import { transactionQueryString } from '../lib/cashflow'
import { useValuationsStore } from './valuations'
import { useNetWorthStore } from './networth'
import { useEnvelopesStore } from './envelopes'
import { useLiabilitiesStore } from './liabilities'
import { useRecurringStore } from './recurring'
import { useBudgetStore } from './budget'
import { useCashflowStatsStore } from './cashflowStats'
import { usePulseStore } from './pulse'

// The cash flow ledger. Every change here also changes cash accounts' derived valuations on the
// server (and so net worth), which is why each mutation reloads those stores afterwards.
export const useCashflowStore = defineStore('cashflow', () => {
  const transactions = ref<Transaction[]>([])
  const query = ref<TransactionQuery>({})
  const loading = ref(false)
  const imports = ref<BankImport[]>([])
  const csvLayouts = ref<SavedCsvLayout[]>([])
  const reconciliations = ref<Record<number, Reconciliation>>({})
  // Only the response to the most recently started fetch is applied (filters change fast).
  let fetchSeq = 0

  async function fetchTransactions(next: TransactionQuery = query.value) {
    query.value = next
    const seq = ++fetchSeq
    loading.value = true
    try {
      const result = await api.get<Transaction[]>(`/cashflow/transactions${transactionQueryString(next)}`)
      if (seq === fetchSeq) transactions.value = result
    } finally {
      if (seq === fetchSeq) loading.value = false
    }
  }

  async function fetchImports() {
    imports.value = await api.get<BankImport[]>('/cashflow/imports')
  }

  async function fetchCsvLayouts() {
    csvLayouts.value = await api.get<SavedCsvLayout[]>('/cashflow/csv-layouts')
  }

  /** Save how an account's CSV files are read: its next CSV file starts from this layout. */
  async function saveCsvLayout(accountId: number, layout: CsvLayout) {
    await api.put<SavedCsvLayout>(`/cashflow/csv-layouts/${accountId}`, layout)
    await fetchCsvLayouts()
  }

  async function fetchReconciliation(accountId: number) {
    reconciliations.value = {
      ...reconciliations.value,
      [accountId]: await api.get<Reconciliation>(`/cashflow/accounts/${accountId}/reconciliation`),
    }
  }

  /** Reload everything a ledger change affects: linked envelopes (they follow the spending in
   * their categories), recurring payments (new payments move their due dates) and left to spend. */
  async function refreshAfterLedgerChange(accountId?: number) {
    await Promise.all([
      fetchTransactions(),
      fetchImports(),
      useValuationsStore().fetchAll(),
      useNetWorthStore().fetchAll(),
      useEnvelopesStore().fetchAll(),
      useRecurringStore().refresh(),
      useBudgetStore().refresh(),
      useCashflowStatsStore().refresh(),
      usePulseStore().refresh(),
      ...(accountId !== undefined ? [fetchReconciliation(accountId)] : []),
    ])
  }

  /** Reload what a category change affects: the listed transactions, linked envelopes and left to
   * spend (transfers and repayments aren't spending either). */
  async function refreshAfterCategorizing() {
    await Promise.all([
      fetchTransactions(),
      useEnvelopesStore().fetchAll(),
      useBudgetStore().refresh(),
      useCashflowStatsStore().refresh(),
      usePulseStore().refresh(),
    ])
  }

  /** Mark two transactions as one transfer between your own accounts. */
  async function pairTransfer(transaction: Transaction, other: Transaction) {
    await api.post<Transaction[]>(`/cashflow/transactions/${transaction.id}/transfer`, {
      with_transaction_id: other.id,
    })
    await refreshAfterCategorizing()
  }

  /** Undo a transfer: both sides count as income and spending again. */
  async function unpairTransfer(transaction: Transaction) {
    await api.delete(`/cashflow/transactions/${transaction.id}/transfer`)
    await refreshAfterCategorizing()
  }

  /** Transactions on other accounts that could be the other side of `transaction`'s transfer:
   * the opposite amount, not already part of a transfer, closest dates first. */
  async function transferCandidates(transaction: Transaction) {
    const all = await api.get<Transaction[]>('/cashflow/transactions?limit=1000')
    const day = (value: string) => new Date(value).getTime()
    return all
      .filter(
        (t) =>
          t.account_id !== transaction.account_id &&
          t.transfer_with == null &&
          Number(t.amount) === -Number(transaction.amount),
      )
      .sort((a, b) => Math.abs(day(a.date) - day(transaction.date)) - Math.abs(day(b.date) - day(transaction.date)))
  }

  /** Make a debit a contribution to an investment account, or (null) not one any more. */
  async function setContribution(transaction: Transaction, accountId: number | null) {
    if (accountId === null) await api.delete(`/cashflow/transactions/${transaction.id}/contribution`)
    else await api.post(`/cashflow/transactions/${transaction.id}/contribution`, { account_id: accountId })
    await refreshAfterCategorizing()
  }

  /** Make a debit a repayment of a loan, or (null) not one any more. The loan's balance is
   * recomputed on the server, so liabilities and net worth are reloaded too. */
  async function setRepayment(transaction: Transaction, liabilityId: number | null) {
    if (liabilityId === null) await api.delete(`/cashflow/transactions/${transaction.id}/repayment`)
    else await api.post(`/cashflow/transactions/${transaction.id}/repayment`, { liability_id: liabilityId })
    await Promise.all([refreshAfterCategorizing(), useLiabilitiesStore().fetchAll(), useNetWorthStore().fetchAll()])
  }

  function fetchContributions(accountId: number) {
    return api.get<AccountContributions>(`/cashflow/accounts/${accountId}/contributions`)
  }

  function fetchRepayments(liabilityId: number) {
    return api.get<LinkedTransactions>(`/cashflow/liabilities/${liabilityId}/repayments`)
  }

  function fetchRepaymentSuggestions(liabilityId: number) {
    return api.get<Transaction[]>(`/cashflow/liabilities/${liabilityId}/repayment-suggestions`)
  }

  /** One transaction, wherever it is (e.g. to open a link to it on its own month). */
  function fetchTransaction(id: number) {
    return api.get<Transaction>(`/cashflow/transactions/${id}`)
  }

  /** Set (or clear, with null) the category of several transactions by hand. */
  async function categorize(transactionIds: number[], categoryId: number | null) {
    if (transactionIds.length === 0) return
    await api.post<Transaction[]>('/cashflow/transactions/categorize', {
      transaction_ids: transactionIds,
      category_id: categoryId,
    })
    await refreshAfterCategorizing()
  }

  /** Split a transaction across categories (its parts add up to its amount), or replace its split. */
  async function splitTransaction(id: number, parts: SplitPart[]) {
    await api.put<Transaction>(`/cashflow/transactions/${id}/split`, { parts })
    await refreshAfterCategorizing()
  }

  /** Undo a split: the transaction keeps its largest part's category. */
  async function removeSplit(id: number) {
    await api.delete(`/cashflow/transactions/${id}/split`)
    await refreshAfterCategorizing()
  }

  async function createTransaction(payload: TransactionCreate) {
    const created = await api.post<Transaction>('/cashflow/transactions', payload)
    await refreshAfterLedgerChange(payload.account_id)
    return created
  }

  async function updateTransaction(id: number, payload: TransactionUpdate) {
    const updated = await api.patch<Transaction>(`/cashflow/transactions/${id}`, payload)
    await refreshAfterLedgerChange(updated.account_id)
    return updated
  }

  async function removeTransaction(transaction: Transaction) {
    await api.delete(`/cashflow/transactions/${transaction.id}`)
    await refreshAfterLedgerChange(transaction.account_id)
  }

  function uploadForm(accountId: number, file: File): FormData {
    const form = new FormData()
    form.append('account_id', String(accountId))
    form.append('file', file)
    return form
  }

  function layoutForm(accountId: number, file: File, csvLayout?: CsvLayout | null): FormData {
    const form = uploadForm(accountId, file)
    if (csvLayout) form.append('csv_layout', JSON.stringify(csvLayout))
    return form
  }

  /** OFX or CSV; for CSV, its first rows, the guessed layout and the account's saved one. */
  function inspectImport(accountId: number, file: File, delimiter?: CsvDelimiter | null) {
    const form = uploadForm(accountId, file)
    if (delimiter) form.append('delimiter', delimiter)
    return api.postForm<FileInspection>('/cashflow/imports/inspect', form)
  }

  /** What importing the file would add; saves nothing. A CSV file needs its layout. */
  /** What importing the file would add; saves nothing. A CSV file needs its layout. With
   * `withOutcome`, each new row also says what saving does to it (its category and where that
   * comes from, a transfer, a repayment…): the server rehearses the save and undoes it. */
  function previewImport(accountId: number, file: File, csvLayout?: CsvLayout | null, withOutcome = false) {
    const form = layoutForm(accountId, file, csvLayout)
    if (withOutcome) form.append('with_outcome', 'true')
    return api.postForm<ImportPreview>('/cashflow/imports/preview', form)
  }

  /** Imports the file (the server re-reads it: nothing is kept between preview and confirm). A
   * CSV layout is remembered for the account's next file unless `rememberLayout` is false. */
  async function commitImport(accountId: number, file: File, csvLayout?: CsvLayout | null, rememberLayout = true) {
    const form = layoutForm(accountId, file, csvLayout)
    if (csvLayout && !rememberLayout) form.append('remember_layout', 'false')
    const created = await api.postForm<BankImport>('/cashflow/imports', form)
    await Promise.all([refreshAfterLedgerChange(accountId), ...(csvLayout && rememberLayout ? [fetchCsvLayouts()] : [])])
    return created
  }

  async function undoImport(bankImport: BankImport) {
    await api.delete(`/cashflow/imports/${bankImport.id}`)
    await refreshAfterLedgerChange(bankImport.account_id)
  }

  return {
    transactions,
    query,
    loading,
    imports,
    reconciliations,
    fetchTransactions,
    fetchImports,
    csvLayouts,
    fetchCsvLayouts,
    saveCsvLayout,
    fetchReconciliation,
    refreshAfterLedgerChange,
    refreshAfterCategorizing,
    fetchTransaction,
    categorize,
    splitTransaction,
    removeSplit,
    pairTransfer,
    unpairTransfer,
    transferCandidates,
    setContribution,
    setRepayment,
    fetchContributions,
    fetchRepayments,
    fetchRepaymentSuggestions,
    createTransaction,
    updateTransaction,
    removeTransaction,
    inspectImport,
    previewImport,
    commitImport,
    undoImport,
  }
})
