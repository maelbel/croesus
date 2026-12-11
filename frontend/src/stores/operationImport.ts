import { defineStore } from 'pinia'
import { ref } from 'vue'
import { api } from '../api/client'
import type {
  InvestmentOperation,
  OperationCsvLayout,
  OperationCsvLayoutDraft,
  OperationFileInspection,
  OperationImport,
  OperationImportPreview,
  OperationPage,
  OperationType,
  IncomeCosts,
} from '../api/types'
import { createFileImportFlow } from '../lib/fileImportFlow'
import { completeOperationLayout, initialOperationDraft, withGuessesConfirmed, withTypeLabel } from '../lib/operationImport'
import { useAccountsStore } from './accounts'
import { useDerivedHoldingsStore } from './derivedHoldings'

/** How many operations a page of the account's list shows. */
export const OPERATIONS_PAGE = 20

export interface OperationsList {
  items: InvestmentOperation[]
  total: number
  types: OperationType[]
  loading: boolean
}

// Importing a broker's history file into an investment account's operations ledger
// (lib/fileImportFlow.ts's steps), the account's past imports and undo, and the ledger itself,
// a page at a time with a type filter.
export const useOperationImportStore = defineStore('operationImport', () => {
  const saved = ref<OperationImport | null>(null)
  /** Each account's past imports, newest first. */
  const history = ref<Record<number, OperationImport[]>>({})
  /** Each account's operations, as far as loaded. */
  const lists = ref<Record<number, OperationsList>>({})
  /** Each account's income and costs, from its operations. */
  const incomeCosts = ref<Record<number, IncomeCosts>>({})

  const base = (account: number) => `/accounts/${account}/operation-imports`
  const flow = createFileImportFlow<OperationCsvLayoutDraft, OperationCsvLayout, OperationFileInspection, OperationImportPreview>({
    base,
    initialDraft: initialOperationDraft,
    completeLayout: completeOperationLayout,
    onReset: () => (saved.value = null),
  })

  /** Map one of the broker's labels to a type (or ignore it): the live check reads it again. */
  function mapLabel(label: string, choice: OperationType | 'ignore') {
    if (flow.draft.value) flow.draft.value = withTypeLabel(flow.draft.value, label, choice)
  }

  /** What an import or undo changes: the ledger, and the holdings when they come from it. */
  async function refreshAfterChange(account: number) {
    const derived = useAccountsStore().accounts.find((a) => a.id === account)?.holdings_from_operations
    await Promise.all([
      fetchHistory(account),
      fetchOperations(account, lists.value[account]?.types ?? []),
      fetchIncomeCosts(account),
      derived ? useDerivedHoldingsStore().refreshHoldings() : null,
    ])
  }

  async function save() {
    if (!flow.file.value || flow.accountId.value === null || !flow.review.value) return
    const [chosen, account] = [flow.file.value, flow.accountId.value]
    // The guesses the review showed become the layout's own mapping, so the next file reads alike.
    const current = flow.draft.value ? completeOperationLayout(withGuessesConfirmed(flow.draft.value, flow.review.value.type_labels)) : null
    const form = flow.fileForm(chosen, current)
    if (current && !flow.rememberLayout.value) form.append('remember_layout', 'false')
    await flow.run(
      async () => {
        const result = await api.postForm<OperationImport>(base(account), form)
        await refreshAfterChange(account)
        return result
      },
      (result) => {
        saved.value = result
        flow.step.value = 'saved'
        flow.file.value = null // saved: the file isn't needed any more
      },
    )
  }

  async function fetchHistory(account: number) {
    history.value = { ...history.value, [account]: await api.get<OperationImport[]>(base(account)) }
  }

  /** Remove every operation the import added. */
  async function undo(record: OperationImport) {
    await api.delete(`${base(record.account_id)}/${record.id}`)
    if (saved.value?.id === record.id) saved.value = { ...record, can_undo: false, undone_at: new Date().toISOString() }
    await refreshAfterChange(record.account_id)
  }

  function operationsQuery(types: OperationType[], offset: number): string {
    const params = new URLSearchParams({ limit: String(OPERATIONS_PAGE), offset: String(offset) })
    for (const type of types) params.append('type', type)
    return params.toString()
  }

  /** The latest ledger request per account: an answer to an older one (another filter) is dropped. */
  const requests: Record<number, number> = {}

  /** The account's first page of operations, of these types (all when empty). */
  async function fetchOperations(account: number, types: OperationType[] = []) {
    const mine = (requests[account] = (requests[account] ?? 0) + 1)
    const previous = lists.value[account]
    lists.value = { ...lists.value, [account]: { items: previous?.items ?? [], total: previous?.total ?? 0, types: [...types], loading: true } }
    try {
      const page = await api.get<OperationPage>(`/accounts/${account}/operations?${operationsQuery(types, 0)}`)
      if (requests[account] !== mine) return
      lists.value = { ...lists.value, [account]: { items: page.items, total: page.total, types: [...types], loading: false } }
    } catch (failure) {
      if (requests[account] === mine) lists.value = { ...lists.value, [account]: { ...lists.value[account], loading: false } }
      throw failure
    }
  }

  /** The next page of the account's operations, with the same filter. */
  async function fetchMoreOperations(account: number) {
    const list = lists.value[account]
    if (!list || list.loading || list.items.length >= list.total) return
    const mine = (requests[account] = (requests[account] ?? 0) + 1)
    const types = [...list.types]
    lists.value = { ...lists.value, [account]: { ...list, loading: true } }
    try {
      const page = await api.get<OperationPage>(`/accounts/${account}/operations?${operationsQuery(types, list.items.length)}`)
      if (requests[account] !== mine) return
      const current = lists.value[account]
      lists.value = { ...lists.value, [account]: { items: [...current.items, ...page.items], total: page.total, types, loading: false } }
    } catch (failure) {
      if (requests[account] === mine) lists.value = { ...lists.value, [account]: { ...lists.value[account], loading: false } }
      throw failure
    }
  }

  async function fetchIncomeCosts(account: number) {
    incomeCosts.value = { ...incomeCosts.value, [account]: await api.get<IncomeCosts>(`/accounts/${account}/income-costs`) }
  }

  return { ...flow, saved, history, lists, incomeCosts, fetchIncomeCosts, mapLabel, save, fetchHistory, undo, fetchOperations, fetchMoreOperations }
})
