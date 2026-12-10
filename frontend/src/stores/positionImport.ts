import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { api } from '../api/client'
import type {
  CsvDelimiter,
  PositionCsvLayout,
  PositionCsvLayoutDraft,
  PositionFileInspection,
  PositionImport,
  PositionImportPreview,
} from '../api/types'
import { errorMessage } from '../lib/errors'
import type { ImportStep } from '../lib/importFlow'
import { completePositionLayout, initialPositionDraft } from '../lib/positionImport'
import { i18n } from '../i18n'
import { useAssetsStore } from './assets'
import { useNetWorthStore } from './networth'
import { usePulseStore } from './pulse'
import { useValuationsStore } from './valuations'

// Importing a broker's positions file into an investment account, in the cash import's steps:
// File → Columns (CSV only) → Review → Saved. The file only lives here, in memory, and is sent
// again to confirm: nothing is kept server side before Save, and leaving the flow (reset) drops it.
// Holdings missing from the file are only removed when ticked in the review. Also the account's
// past imports, and undoing them.
export const usePositionImportStore = defineStore('positionImport', () => {
  const step = ref<ImportStep>('file')
  const file = ref<File | null>(null)
  const accountId = ref<number | null>(null)
  const inspection = ref<PositionFileInspection | null>(null)
  const draft = ref<PositionCsvLayoutDraft | null>(null)
  const rememberLayout = ref(true)
  /** The Columns step's live check: how the file reads with the layout so far. */
  const check = ref<PositionImportPreview | null>(null)
  /** The review: what saving will do, holding by holding. */
  const review = ref<PositionImportPreview | null>(null)
  /** Holdings missing from the file that the user ticked for removal. */
  const removeIds = ref<number[]>([])
  const saved = ref<PositionImport | null>(null)
  const error = ref<string | null>(null)
  const busy = ref(false)
  /** Each account's past imports, newest first. */
  const history = ref<Record<number, PositionImport[]>>({})

  const format = computed(() => inspection.value?.format ?? null)
  const layout = computed(() => (draft.value ? completePositionLayout(draft.value) : null))

  const base = (account: number) => `/accounts/${account}/position-imports`

  function fileForm(chosen: File, csvLayout?: PositionCsvLayout | null): FormData {
    const form = new FormData()
    form.append('file', chosen)
    if (csvLayout) form.append('csv_layout', JSON.stringify(csvLayout))
    return form
  }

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
    removeIds.value = []
    saved.value = null
    error.value = null
    busy.value = false
  }

  /** Start over for this account. */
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

  function inspect(account: number, chosen: File, delimiter?: CsvDelimiter | null) {
    const form = fileForm(chosen)
    if (delimiter) form.append('delimiter', delimiter)
    return api.postForm<PositionFileInspection>(`${base(account)}/inspect`, form)
  }

  function preview(account: number, chosen: File, csvLayout: PositionCsvLayout | null) {
    return api.postForm<PositionImportPreview>(`${base(account)}/preview`, fileForm(chosen, csvLayout))
  }

  /** Read the file: a CSV goes to its columns, an OFX file straight to the review. */
  async function read() {
    if (!file.value || accountId.value === null) return
    const [chosen, account] = [file.value, accountId.value]
    await run(
      () => inspect(account, chosen),
      (result) => {
        inspection.value = result
        draft.value = result.format === 'csv' ? initialPositionDraft(result) : null
        step.value = result.format === 'csv' ? 'columns' : 'review'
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
    removeIds.value = []
    if (!file.value || accountId.value === null) return
    const [chosen, account, current] = [file.value, accountId.value, layout.value]
    step.value = 'review'
    await run(
      () => preview(account, chosen, current),
      (result) => (review.value = result),
    )
  }

  /** Back from the review to the columns (a CSV file only). */
  function backToColumns() {
    if (format.value !== 'csv') return
    review.value = null
    step.value = 'columns'
  }

  function toggleRemove(assetId: number, remove: boolean) {
    const others = removeIds.value.filter((id) => id !== assetId)
    removeIds.value = remove ? [...others, assetId] : others
  }

  /** What an import changes beyond the holdings: the account's value, net worth and Pulse. */
  async function refreshAfterChange(account: number) {
    await Promise.all([
      useAssetsStore().fetchAll(),
      useValuationsStore().fetchAll(),
      useNetWorthStore().fetchAll(),
      usePulseStore().refresh(),
      fetchHistory(account),
    ])
  }

  async function save() {
    if (!file.value || accountId.value === null || !review.value) return
    const [chosen, account, current] = [file.value, accountId.value, layout.value]
    const form = fileForm(chosen, current)
    if (current && !rememberLayout.value) form.append('remember_layout', 'false')
    for (const id of removeIds.value) form.append('remove_ids', String(id))
    await run(
      async () => {
        const result = await api.postForm<PositionImport>(base(account), form)
        await refreshAfterChange(account)
        return result
      },
      (result) => {
        saved.value = result
        step.value = 'saved'
        file.value = null // saved: the file isn't needed any more
      },
    )
  }

  async function fetchHistory(account: number) {
    history.value = { ...history.value, [account]: await api.get<PositionImport[]>(base(account)) }
  }

  /** Put the account's holdings back as they were before this import. */
  async function undo(record: PositionImport) {
    await api.delete(`${base(record.account_id)}/${record.id}`)
    if (saved.value?.id === record.id) saved.value = { ...record, can_undo: false, undone_at: new Date().toISOString() }
    await refreshAfterChange(record.account_id)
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
    removeIds,
    saved,
    error,
    busy,
    history,
    format,
    layout,
    reset,
    start,
    read,
    recheck,
    resplit,
    loadReview,
    backToColumns,
    toggleRemove,
    save,
    fetchHistory,
    undo,
  }
})
