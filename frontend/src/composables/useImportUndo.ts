import { useI18n } from 'vue-i18n'
import { useToast } from '@nuxt/ui/composables'
import { errorMessage } from '../lib/errors'
import { useConfirm } from './useConfirm'

/** Undo an import (a bank file, a broker's positions or operations) with `undo`, after the user
 * confirms. A refusal (a more recent import first, or past 30 days) is shown with the server's
 * reason. `question` (already translated) says what undoing that import does. */
export function useImportUndo<Record>(
  undo: (record: Record) => Promise<void>,
  question: (record: Record) => string,
): (record: Record) => Promise<void> {
  const { t } = useI18n()
  const toast = useToast()
  const confirm = useConfirm()

  return async function confirmUndo(record: Record) {
    if (!(await confirm(question(record), { confirmLabel: t('importFlow.undoImport'), confirmColor: 'rust' }))) return
    try {
      await undo(record)
    } catch (error) {
      toast.add({ title: t('importFlow.undoFailed'), description: errorMessage(error), color: 'rust' })
    }
  }
}
