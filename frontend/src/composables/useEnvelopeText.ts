import { useI18n } from 'vue-i18n'
import type { Envelope } from '../api/types'
import { categoryPath } from '../lib/categories'
import type { EnvelopeFigures } from '../lib/envelopes'
import { formatCurrency } from '../lib/format'
import { useCategoriesStore } from '../stores/categories'

/** How an envelope reads, in its list row and its details: its note ("€30.00 left") and where it's
 * filled from ("Filled from Food › Groceries" / "Filled by hand"). */
export function useEnvelopeText() {
  const { t, te } = useI18n()
  const categoriesStore = useCategoriesStore()

  function categoryNames(envelope: Pick<Envelope, 'category_ids'>): string[] {
    return envelope.category_ids
      .map((id) => categoriesStore.byId.get(id))
      .filter((category) => category !== undefined)
      .map((category) => categoryPath(category, categoriesStore.byId, t, te))
  }

  function noteText(figures: EnvelopeFigures): string {
    return t(`envelopes.note_${figures.note.key}`, { amount: formatCurrency(figures.note.amount) })
  }

  function sourceText(envelope: Pick<Envelope, 'linked' | 'category_ids'>): string {
    return envelope.linked ? t('envelopes.filledFrom', { categories: categoryNames(envelope).join(', ') }) : t('envelopes.filledByHand')
  }

  return { categoryNames, noteText, sourceText }
}
