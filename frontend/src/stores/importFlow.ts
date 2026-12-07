import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import type { BankImport, CsvLayoutDraft, FileInspection, ImportPreview } from '../api/types'
import { completeLayout, initialDraft } from '../lib/csvLayout'
import { errorMessage } from '../lib/errors'
import type { ImportStep } from '../lib/importFlow'
import { useAssistantStore } from './assistant'
import { useCashflowStore } from './cashflow'
import { useValuationsStore } from './valuations'
import { i18n } from '../i18n'

// The import flow (Cash flow › Import): a bank file read for a preview, its columns matched when
// it's a CSV, reviewed, then saved. The file only lives here, in memory: nothing is sent to be
// kept before Save, and leaving the flow (reset) drops it. Only the latest answer to each kind of
// request is kept, as the layout can change faster than the server replies.
export const useImportFlowStore = defineStore('importFlow', () => {
  const cashflowStore = useCashflowStore()

  const step = ref<ImportStep>('file')
  const file = ref<File | null>(null)
  const accountId = ref<number | null>(null)
  const inspection = ref<FileInspection | null>(null)
  const draft = ref<CsvLayoutDraft | null>(null)
  const rememberLayout = ref(true)
  /** Without a starting balance, save the file's closing balance as one (offered in the review). */
  const useFileBalance = ref(true)
  /** The Columns step's live check: how the file reads with the layout so far. */
  const check = ref<ImportPreview | null>(null)
  /** The review: what saving will do, row by row. */
  const review = ref<ImportPreview | null>(null)
  const saved = ref<BankImport | null>(null)
  const error = ref<string | null>(null)
  const busy = ref(false)

  const format = computed(() => inspection.value?.format ?? null)
  const layout = computed(() => (draft.value ? completeLayout(draft.value) : null))

  let latest = 0

  function reset() {
    latest++
    step.value = 'file'
    file.value = null
    accountId.value = null
    inspection.value = null
    draft.value = null
    rememberLayout.value = true
    useFileBalance.value = true
    check.value = null
    review.value = null
    saved.value = null
    error.value = null
    busy.value = false
  }

  /** Start over with this file (and account, when known). */
  function start(chosen: File | null, account: number | null = null) {
    reset()
    file.value = chosen
    accountId.value = account
  }

  async function run<T>(request: () => Promise<T>, apply: (result: T) => void) {
    const mine = ++latest
    busy.value = true
    error.value = null
    try {
      const result = await request()
      if (mine === latest) apply(result)
    } catch (failure) {
      if (mine === latest) error.value = errorMessage(failure, i18n.global.t('importFlow.failed'))
    } finally {
      if (mine === latest) busy.value = false
    }
  }

  /** Read the file: a CSV goes to its columns, an OFX file straight to the review. */
  async function read() {
    if (!file.value || accountId.value === null) return
    const [chosen, account] = [file.value, accountId.value]
    await run(
      () => cashflowStore.inspectImport(account, chosen),
      (result) => {
        inspection.value = result
        if (result.format === 'csv') {
          draft.value = initialDraft(result)
          step.value = 'columns'
        } else {
          draft.value = null
          step.value = 'review'
        }
      },
    )
    if (step.value === 'review') await loadReview()
    else if (step.value === 'columns') await recheck()
  }

  /** The Columns step's live check, with the layout as it stands. */
  async function recheck() {
    check.value = null
    if (!file.value || accountId.value === null || !layout.value) return
    const [chosen, account, current] = [file.value, accountId.value, layout.value]
    await run(
      () => cashflowStore.previewImport(account, chosen, current),
      (result) => (check.value = result),
    )
  }

  /** A different separator splits the file differently: read its first rows again. */
  async function resplit() {
    if (!file.value || accountId.value === null || !inspection.value || !draft.value?.delimiter) return
    const [chosen, account, delimiter] = [file.value, accountId.value, draft.value.delimiter]
    const result = await cashflowStore.inspectImport(account, chosen, delimiter)
    if (inspection.value) inspection.value = { ...inspection.value, rows: result.rows, column_count: result.column_count }
  }

  async function loadReview() {
    review.value = null
    if (!file.value || accountId.value === null) return
    const [chosen, account, current] = [file.value, accountId.value, layout.value]
    step.value = 'review'
    await run(
      () => cashflowStore.previewImport(account, chosen, current, true),
      (result) => (review.value = result),
    )
  }

  /** Back from the review to the columns (a CSV file only). */
  function backToColumns() {
    if (format.value !== 'csv') return
    review.value = null
    step.value = 'columns'
  }

  async function save() {
    if (!file.value || accountId.value === null || !review.value) return
    const [chosen, account, current] = [file.value, accountId.value, layout.value]
    const { status, file_balance: balance, file_balance_date: day } = review.value.reconciliation
    const startingBalance = status === 'no_anchor' && balance !== null && day !== null && useFileBalance.value
    await run(
      async () => {
        const result = await cashflowStore.commitImport(account, chosen, current, rememberLayout.value)
        if (startingBalance) {
          await useValuationsStore().create({ account_id: account, date: day, value: balance, note: null })
          await cashflowStore.refreshAfterLedgerChange(account)
        }
        return result
      },
      (result) => {
        saved.value = result
        step.value = 'saved'
        file.value = null // saved: the file isn't needed any more
        // The Assistant's suggestions for what was just imported, if switched on. Not awaited: a
        // slow or unreachable model mustn't hold up the import.
        if (result.new_count > 0) void useAssistantStore().afterImport()
      },
    )
  }

  return {
    step,
    file,
    accountId,
    inspection,
    draft,
    rememberLayout,
    useFileBalance,
    check,
    review,
    saved,
    error,
    busy,
    format,
    layout,
    reset,
    start,
    read,
    recheck,
    resplit,
    loadReview,
    backToColumns,
    save,
  }
})
