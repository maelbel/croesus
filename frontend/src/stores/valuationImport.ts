import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { api } from '../api/client'
import type { CsvDelimiter, ValuationFileInspection, ValuationImport, ValuationImportPreview, ValuationLayout } from '../api/types'
import { i18n } from '../i18n'
import { errorMessage } from '../lib/errors'
import type { ImportStep } from '../lib/importFlow'
import {
  completeValuationLayout,
  initialValuationDraft,
  mappingFor,
  withSuggestions,
  type ValuationDraft,
} from '../lib/valuationImport'
import { useNetWorthStore } from './networth'
import { usePulseStore } from './pulse'
import { useValuationsStore } from './valuations'

// Importing valuation history from a spreadsheet (#174), in the import's steps: File → Columns →
// Review → Saved. Unlike the other imports it isn't tied to one account (lib/fileImportFlow.ts
// is), so it has its own small flow: the file goes into several of your accounts, each name in it
// mapped to one of them. The file only lives here, in memory, and is sent again for each preview
// and to save: nothing is kept server side before Save. Only the latest answer to each request is
// kept, as the layout can change faster than the server replies.
const BASE = '/valuation-imports'

export const useValuationImportStore = defineStore('valuationImport', () => {
  const step = ref<ImportStep>('file')
  const file = ref<File | null>(null)
  const inspection = ref<ValuationFileInspection | null>(null)
  const draft = ref<ValuationDraft | null>(null)
  const rememberLayout = ref(true)
  /** Also change the days that already have a different value (the review's switch). */
  const updateExisting = ref(true)
  /** The Columns step's live check: how the file reads with the layout so far. */
  const check = ref<ValuationImportPreview | null>(null)
  const review = ref<ValuationImportPreview | null>(null)
  const saved = ref<ValuationImport | null>(null)
  const history = ref<ValuationImport[]>([])
  const error = ref<string | null>(null)
  const busy = ref(false)

  const format = computed(() => inspection.value?.format ?? null)
  const accounts = computed(() => inspection.value?.accounts ?? [])
  const layout = computed(() => (draft.value ? completeValuationLayout(draft.value, format.value) : null))

  let latest = 0

  function reset() {
    latest++
    step.value = 'file'
    file.value = null
    inspection.value = null
    draft.value = null
    rememberLayout.value = true
    updateExisting.value = true
    check.value = null
    review.value = null
    saved.value = null
    error.value = null
    busy.value = false
  }

  /** Start over, with the file already chosen when there is one (from the Import page). */
  function start(chosen: File | null = null) {
    reset()
    file.value = chosen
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

  function form(chosen: File, current: ValuationLayout | null): FormData {
    const body = new FormData()
    body.append('file', chosen)
    if (current) body.append('layout', JSON.stringify(current))
    if (!updateExisting.value) body.append('update_existing', 'false')
    return body
  }

  function inspect(chosen: File, choice: { sheet?: string | null; delimiter?: CsvDelimiter | null } = {}) {
    const body = form(chosen, null)
    if (choice.sheet) body.append('sheet', choice.sheet)
    if (choice.delimiter) body.append('delimiter', choice.delimiter)
    return api.postForm<ValuationFileInspection>(`${BASE}/inspect`, body)
  }

  /** The names the file has, once read: those named like one of your accounts are suggested. */
  function suggest(labels: string[]) {
    if (!draft.value) return
    const next = withSuggestions(draft.value.accounts, labels, accounts.value)
    if (Object.keys(next).length !== Object.keys(draft.value.accounts).length) draft.value = { ...draft.value, accounts: next }
  }

  /** Read the file and guess how to read its columns. */
  async function read() {
    if (!file.value) return
    const chosen = file.value
    await run(
      () => inspect(chosen),
      (result) => {
        inspection.value = result
        draft.value = initialValuationDraft(result)
        step.value = 'columns'
      },
    )
    if (step.value === 'columns') await recheck()
  }

  async function recheck() {
    check.value = null
    if (!file.value || !layout.value) return
    const [chosen, current] = [file.value, layout.value]
    await run(
      () => api.postForm<ValuationImportPreview>(`${BASE}/preview`, form(chosen, current)),
      (result) => {
        check.value = result
        suggest(result.labels)
      },
    )
  }

  /** Another sheet (XLSX), or another separator (CSV), splits the file differently: read its
   * first rows again, and guess again for another sheet. */
  async function reinspect(choice: { sheet?: string | null; delimiter?: CsvDelimiter | null }) {
    if (!file.value || !inspection.value || !draft.value) return
    const chosen = file.value
    await run(
      () => inspect(chosen, choice),
      (result) => {
        inspection.value = result
        if (choice.sheet !== undefined && draft.value) {
          draft.value = { ...initialValuationDraft(result), accounts: draft.value.accounts }
        }
      },
    )
  }

  async function loadReview() {
    review.value = null
    if (!file.value || !layout.value) return
    const [chosen, current] = [file.value, layout.value]
    step.value = 'review'
    await run(
      () => api.postForm<ValuationImportPreview>(`${BASE}/preview`, form(chosen, current)),
      (result) => (review.value = result),
    )
  }

  function backToColumns() {
    review.value = null
    step.value = 'columns'
  }

  /** Map `label` (as the file names it) to one of your accounts, or null to skip it. */
  function mapAccount(label: string, accountId: number | null) {
    if (draft.value) draft.value = { ...draft.value, accounts: { ...draft.value.accounts, [label]: accountId } }
  }

  /** What an import changes: the accounts' values, net worth and Pulse. */
  async function refreshAfterChange() {
    await Promise.all([useValuationsStore().fetchAll(), useNetWorthStore().fetchAll(), usePulseStore().refresh(), fetchHistory()])
  }

  async function save() {
    if (!file.value || !layout.value || !review.value) return
    const current = { ...layout.value, accounts: mappingFor(layout.value.accounts, review.value.labels) }
    const body = form(file.value, current)
    if (!rememberLayout.value) body.append('remember_layout', 'false')
    await run(
      async () => {
        const result = await api.postForm<ValuationImport>(BASE, body)
        await refreshAfterChange()
        return result
      },
      (result) => {
        saved.value = result
        step.value = 'saved'
        file.value = null // saved: the file isn't needed any more
      },
    )
  }

  async function fetchHistory() {
    history.value = await api.get<ValuationImport[]>(BASE)
  }

  /** Put the values back as they were before this import. */
  async function undo(record: ValuationImport) {
    await api.delete(`${BASE}/${record.id}`)
    if (saved.value?.id === record.id) saved.value = { ...record, can_undo: false, undone_at: new Date().toISOString() }
    await refreshAfterChange()
  }

  return {
    step,
    file,
    inspection,
    draft,
    rememberLayout,
    updateExisting,
    check,
    review,
    saved,
    history,
    error,
    busy,
    format,
    accounts,
    layout,
    reset,
    start,
    read,
    recheck,
    reinspect,
    loadReview,
    backToColumns,
    mapAccount,
    save,
    fetchHistory,
    undo,
  }
})
