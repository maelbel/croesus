import { useI18n } from 'vue-i18n'
import { useToast } from '@nuxt/ui/composables'
import type { PositionImport } from '../api/types'
import { errorMessage } from '../lib/errors'
import { usePositionImportStore } from '../stores/positionImport'
import { useConfirm } from './useConfirm'

/** Undo a positions import, after the user confirms. A refusal (a more recent import first, or
 * past 30 days) is shown with the server's reason. */
export function usePositionImportUndo(): (record: PositionImport) => Promise<void> {
  const { t } = useI18n()
  const toast = useToast()
  const confirm = useConfirm()
  const flow = usePositionImportStore()

  return async function undo(record: PositionImport) {
    const question = t('positionImport.undoConfirm', { file: record.file_name })
    if (!(await confirm(question, { confirmLabel: t('positionImport.undoConfirmLabel'), confirmColor: 'rust' }))) return
    try {
      await flow.undo(record)
    } catch (error) {
      toast.add({ title: t('positionImport.undoError'), description: errorMessage(error), color: 'rust' })
    }
  }
}
