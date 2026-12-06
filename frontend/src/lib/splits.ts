import type { SplitPart, Transaction } from '../api/types'

/** One row of the split editor: a category and an amount as typed (always positive; the
 * transaction's sign is applied when saving). */
export interface SplitDraft {
  categoryId: number | null
  amount: string
}

/** An amount as typed ("18,90", "18.9", "€ 1 180,00") in cents, or null when it isn't one. */
export function toCents(typed: string): number | null {
  const text = typed.replace(/[\s€$£+\-−]/g, '').replace(',', '.')
  if (!/^\d+(\.\d{0,2})?$/.test(text)) return null
  return Math.round(Number(text) * 100)
}

/** The transaction's amount in cents, without its sign. */
function totalCents(transaction: Pick<Transaction, 'amount'>): number {
  return Math.abs(Math.round(Number(transaction.amount) * 100))
}

/** What's left to give a part (negative when the parts go over), in cents. Rows not filled in
 * yet count as zero. */
export function leftToSplit(transaction: Pick<Transaction, 'amount'>, drafts: SplitDraft[]): number {
  return totalCents(transaction) - drafts.reduce((sum, draft) => sum + (toCents(draft.amount) ?? 0), 0)
}

/** Whether the rows make a split the API accepts: at least two, each a non-zero amount, adding
 * up to the transaction's amount to the cent. */
export function canSaveSplit(transaction: Pick<Transaction, 'amount'>, drafts: SplitDraft[]): boolean {
  return (
    drafts.length >= 2 &&
    drafts.every((draft) => (toCents(draft.amount) ?? 0) > 0) &&
    leftToSplit(transaction, drafts) === 0
  )
}

/** The rows as the API's parts, signed as the transaction is. */
export function toSplitParts(transaction: Pick<Transaction, 'amount'>, drafts: SplitDraft[]): SplitPart[] {
  const sign = Number(transaction.amount) < 0 ? -1 : 1
  return drafts.map((draft) => ({
    category_id: draft.categoryId,
    amount: ((sign * (toCents(draft.amount) ?? 0)) / 100).toFixed(2),
  }))
}

/** The rows the editor opens with: the transaction's parts, or else its whole amount in its own
 * category and an empty row to split it into. */
export function startingDrafts(transaction: Pick<Transaction, 'amount' | 'category_id' | 'splits'>): SplitDraft[] {
  const unsigned = (amount: string) => Math.abs(Number(amount)).toFixed(2)
  if (transaction.splits.length) {
    return transaction.splits.map((part) => ({ categoryId: part.category_id, amount: unsigned(part.amount) }))
  }
  return [
    { categoryId: transaction.category_id, amount: unsigned(transaction.amount) },
    { categoryId: null, amount: '' },
  ]
}
