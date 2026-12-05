import { defineStore } from 'pinia'
import { ref } from 'vue'
import { api } from '../api/client'
import type {
  BankImport,
  ImportPreview,
  Reconciliation,
  Transaction,
  TransactionCreate,
  TransactionQuery,
  TransactionUpdate,
} from '../api/types'
import { transactionQueryString } from '../lib/cashflow'
import { useValuationsStore } from './valuations'
import { useNetWorthStore } from './networth'

// The cash flow ledger. Every change here also changes cash accounts' derived valuations on the
// server (and so net worth), which is why each mutation reloads those stores afterwards.
export const useCashflowStore = defineStore('cashflow', () => {
  const transactions = ref<Transaction[]>([])
  const query = ref<TransactionQuery>({})
  const loading = ref(false)
  const imports = ref<BankImport[]>([])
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

  async function fetchReconciliation(accountId: number) {
    reconciliations.value = {
      ...reconciliations.value,
      [accountId]: await api.get<Reconciliation>(`/cashflow/accounts/${accountId}/reconciliation`),
    }
  }

  /** Reload everything a ledger change affects. */
  async function refreshAfterLedgerChange(accountId?: number) {
    await Promise.all([
      fetchTransactions(),
      fetchImports(),
      useValuationsStore().fetchAll(),
      useNetWorthStore().fetchAll(),
      ...(accountId !== undefined ? [fetchReconciliation(accountId)] : []),
    ])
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

  /** What importing the file would add; saves nothing. */
  function previewImport(accountId: number, file: File) {
    return api.postForm<ImportPreview>('/cashflow/imports/preview', uploadForm(accountId, file))
  }

  /** Imports the file (the server re-reads it: nothing is kept between preview and confirm). */
  async function commitImport(accountId: number, file: File) {
    const created = await api.postForm<BankImport>('/cashflow/imports', uploadForm(accountId, file))
    await refreshAfterLedgerChange(accountId)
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
    fetchReconciliation,
    refreshAfterLedgerChange,
    createTransaction,
    updateTransaction,
    removeTransaction,
    previewImport,
    commitImport,
    undoImport,
  }
})
