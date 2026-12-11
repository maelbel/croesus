import { computed, ref, type ComputedRef, type Ref } from 'vue'
import { api } from '../api/client'
import type { CsvDelimiter } from '../api/types'
import { i18n } from '../i18n'
import { errorMessage } from './errors'
import type { ImportStep } from './importFlow'

// The steps of importing a broker's file into an investment account (positions, operations), as
// the bank import draws them: File → Columns (CSV only) → Review → Saved. The file only lives here,
// in memory, and is sent again for each preview and to confirm: nothing is kept server side before
// Save. Only the latest answer to each request is kept, as the layout can change faster than the
// server replies. Each store adds what saving means for its file, its history and undo.

interface Inspection<Draft> {
  format: 'ofx' | 'csv'
  rows: string[][]
  column_count: number
  detected: Partial<Draft> | null
}

export interface FileImportConfig<Draft, Layout, InspectionT extends Inspection<Draft>> {
  /** The import's endpoints, under the account: `/accounts/{id}/position-imports`… */
  base: (accountId: number) => string
  initialDraft: (inspection: InspectionT) => Draft
  completeLayout: (draft: Draft) => Layout | null
  /** Called when the flow starts over, to clear what the store adds. */
  onReset?: () => void
  /** Called each time the review is read again, to clear choices made on the previous one. */
  onReview?: () => void
}

export interface FileImportFlow<Draft, Layout, InspectionT, Preview> {
  step: Ref<ImportStep>
  file: Ref<File | null>
  accountId: Ref<number | null>
  inspection: Ref<InspectionT | null>
  draft: Ref<Draft | null>
  rememberLayout: Ref<boolean>
  /** The Columns step's live check: how the file reads with the layout so far. */
  check: Ref<Preview | null>
  /** The review: what saving will do. */
  review: Ref<Preview | null>
  error: Ref<string | null>
  busy: Ref<boolean>
  format: ComputedRef<'ofx' | 'csv' | null>
  layout: ComputedRef<Layout | null>
  reset: () => void
  start: (accountId: number) => void
  run: <T>(request: () => Promise<T>, apply: (result: T) => void) => Promise<void>
  /** The file (and layout, for a CSV file) as the endpoints take them. */
  fileForm: (chosen: File, layout: Layout | null) => FormData
  read: () => Promise<void>
  recheck: () => Promise<void>
  resplit: () => Promise<void>
  loadReview: () => Promise<void>
  backToColumns: () => void
}

export function createFileImportFlow<Draft extends { delimiter: CsvDelimiter | null }, Layout, InspectionT extends Inspection<Draft>, Preview>(
  config: FileImportConfig<Draft, Layout, InspectionT>,
): FileImportFlow<Draft, Layout, InspectionT, Preview> {
  const step = ref<ImportStep>('file')
  const file = ref<File | null>(null)
  const accountId = ref<number | null>(null)
  const inspection = ref<InspectionT | null>(null) as Ref<InspectionT | null>
  const draft = ref<Draft | null>(null) as Ref<Draft | null>
  const rememberLayout = ref(true)
  const check = ref<Preview | null>(null) as Ref<Preview | null>
  const review = ref<Preview | null>(null) as Ref<Preview | null>
  const error = ref<string | null>(null)
  const busy = ref(false)

  const format = computed(() => inspection.value?.format ?? null)
  const layout = computed(() => (draft.value ? config.completeLayout(draft.value) : null))

  let latest = 0

  function reset() {
    latest++
    step.value = 'file'
    file.value = null
    accountId.value = null
    inspection.value = null
    draft.value = null
    rememberLayout.value = true
    check.value = null
    review.value = null
    error.value = null
    busy.value = false
    config.onReset?.()
  }

  function start(account: number) {
    reset()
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

  function fileForm(chosen: File, current: Layout | null): FormData {
    const form = new FormData()
    form.append('file', chosen)
    if (current) form.append('csv_layout', JSON.stringify(current))
    return form
  }

  function inspect(account: number, chosen: File, delimiter?: CsvDelimiter | null) {
    const form = fileForm(chosen, null)
    if (delimiter) form.append('delimiter', delimiter)
    return api.postForm<InspectionT>(`${config.base(account)}/inspect`, form)
  }

  function preview(account: number, chosen: File, current: Layout | null) {
    return api.postForm<Preview>(`${config.base(account)}/preview`, fileForm(chosen, current))
  }

  /** Read the file: a CSV goes to its columns, an OFX file straight to the review. */
  async function read() {
    if (!file.value || accountId.value === null) return
    const [chosen, account] = [file.value, accountId.value]
    await run(
      () => inspect(account, chosen),
      (result) => {
        inspection.value = result
        draft.value = result.format === 'csv' ? config.initialDraft(result) : null
        step.value = result.format === 'csv' ? 'columns' : 'review'
      },
    )
    if (step.value === 'review') await loadReview()
    else if (step.value === 'columns') await recheck()
  }

  async function recheck() {
    check.value = null
    if (!file.value || accountId.value === null || !layout.value) return
    const [chosen, account, current] = [file.value, accountId.value, layout.value]
    await run(
      () => preview(account, chosen, current),
      (result) => (check.value = result),
    )
  }

  /** A different separator splits the file differently: read its first rows again. */
  async function resplit() {
    if (!file.value || accountId.value === null || !inspection.value || !draft.value?.delimiter) return
    const result = await inspect(accountId.value, file.value, draft.value.delimiter)
    if (inspection.value) inspection.value = { ...inspection.value, rows: result.rows, column_count: result.column_count }
  }

  async function loadReview() {
    review.value = null
    config.onReview?.()
    if (!file.value || accountId.value === null) return
    const [chosen, account, current] = [file.value, accountId.value, layout.value]
    step.value = 'review'
    await run(
      () => preview(account, chosen, current),
      (result) => (review.value = result),
    )
  }

  function backToColumns() {
    if (format.value !== 'csv') return
    review.value = null
    step.value = 'columns'
  }

  return {
    step,
    file,
    accountId,
    inspection,
    draft,
    rememberLayout,
    check,
    review,
    error,
    busy,
    format,
    layout,
    reset,
    start,
    run,
    fileForm,
    read,
    recheck,
    resplit,
    loadReview,
    backToColumns,
  }
}
