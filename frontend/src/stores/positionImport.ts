import { defineStore } from 'pinia'
import { ref } from 'vue'
import { api } from '../api/client'
import type {
  PositionCsvLayout,
  PositionCsvLayoutDraft,
  PositionFileInspection,
  PositionImport,
  PositionImportPreview,
} from '../api/types'
import { createFileImportFlow } from '../lib/fileImportFlow'
import { completePositionLayout, initialPositionDraft } from '../lib/positionImport'
import { useAssetsStore } from './assets'
import { useNetWorthStore } from './networth'
import { usePulseStore } from './pulse'
import { useValuationsStore } from './valuations'

// Importing a broker's positions file into an investment account (lib/fileImportFlow.ts's steps).
// Holdings missing from the file are only removed when ticked in the review. Also the account's
// past imports, and undoing them.
export const usePositionImportStore = defineStore('positionImport', () => {
  /** Holdings missing from the file that the user ticked for removal. */
  const removeIds = ref<number[]>([])
  const saved = ref<PositionImport | null>(null)
  /** Each account's past imports, newest first. */
  const history = ref<Record<number, PositionImport[]>>({})

  const base = (account: number) => `/accounts/${account}/position-imports`
  const flow = createFileImportFlow<PositionCsvLayoutDraft, PositionCsvLayout, PositionFileInspection, PositionImportPreview>({
    base,
    initialDraft: initialPositionDraft,
    completeLayout: completePositionLayout,
    onReset: () => {
      removeIds.value = []
      saved.value = null
    },
    onReview: () => (removeIds.value = []),
  })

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
    if (!flow.file.value || flow.accountId.value === null || !flow.review.value) return
    const [chosen, account, current] = [flow.file.value, flow.accountId.value, flow.layout.value]
    const form = flow.fileForm(chosen, current)
    if (current && !flow.rememberLayout.value) form.append('remember_layout', 'false')
    for (const id of removeIds.value) form.append('remove_ids', String(id))
    await flow.run(
      async () => {
        const result = await api.postForm<PositionImport>(base(account), form)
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
    history.value = { ...history.value, [account]: await api.get<PositionImport[]>(base(account)) }
  }

  /** Put the account's holdings back as they were before this import. */
  async function undo(record: PositionImport) {
    await api.delete(`${base(record.account_id)}/${record.id}`)
    if (saved.value?.id === record.id) saved.value = { ...record, can_undo: false, undone_at: new Date().toISOString() }
    await refreshAfterChange(record.account_id)
  }

  return { ...flow, removeIds, saved, history, toggleRemove, save, fetchHistory, undo }
})
