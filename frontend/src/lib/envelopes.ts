import type { Category, Envelope, Transaction } from '../api/types'

// The Envelopes page, as the Wealth › Envelopes artboard draws it. Pure helpers, so the rules are
// testable.

/** How full an envelope is, and what its note says. One filled from Cash flow measures this month's
 * spending against its monthly budget ("€30.00 left", "Over by €42.10"); one filled by hand
 * measures what's in it against its goal ("€760.00 to go", "Goal reached"). */
export interface EnvelopeFigures {
  used: number
  budget: number | null
  /** 0-1, for the bar. */
  ratio: number
  note: { key: 'left' | 'over' | 'toGo' | 'reached' | 'spent' | 'saved'; amount: number }
  over: boolean
}

export function envelopeFigures(envelope: Pick<Envelope, 'linked' | 'target_amount' | 'current_amount' | 'spent_this_month'>): EnvelopeFigures {
  const budget = envelope.target_amount !== null && Number(envelope.target_amount) > 0 ? Number(envelope.target_amount) : null
  if (envelope.linked) {
    const used = Number(envelope.spent_this_month ?? 0)
    if (budget === null) return { used, budget, ratio: 0, note: { key: 'spent', amount: used }, over: false }
    const over = used > budget
    return {
      used,
      budget,
      ratio: Math.min(1, Math.max(0, used / budget)),
      note: over ? { key: 'over', amount: used - budget } : { key: 'left', amount: budget - used },
      over,
    }
  }
  const used = Number(envelope.current_amount)
  if (budget === null) return { used, budget, ratio: 0, note: { key: 'saved', amount: used }, over: false }
  return {
    used,
    budget,
    ratio: Math.min(1, Math.max(0, used / budget)),
    note: used >= budget ? { key: 'reached', amount: used } : { key: 'toGo', amount: budget - used },
    over: false,
  }
}

/** The categories an envelope counts: those it's linked to and their subcategories. */
export function countedCategories(categoryIds: number[], categories: Pick<Category, 'id' | 'parent_id'>[]): Set<number> {
  const counted = new Set(categoryIds)
  for (const category of categories) if (category.parent_id !== null && counted.has(category.parent_id)) counted.add(category.id)
  return counted
}

/** What a transaction put in the envelope: a split one only its parts in the envelope's
 * categories (with `split` set), any other its whole amount. */
export function envelopePart(
  transaction: Pick<Transaction, 'amount' | 'splits'>,
  counted: Set<number>,
): { amount: number; split: boolean } {
  if (!transaction.splits.length) return { amount: Number(transaction.amount), split: false }
  const amount = transaction.splits
    .filter((part) => part.category_id !== null && counted.has(part.category_id))
    .reduce((sum, part) => sum + Number(part.amount), 0)
  return { amount: Math.round(amount * 100) / 100, split: true }
}

export interface HistoryBar {
  month: string
  spent: number
  /** 0-1 of the tallest of the bars and the budget. */
  height: number
  tone: 'over' | 'current' | 'past'
}

/** The last months' bars: this month highlighted, a month over budget in red, all on the scale of
 * the tallest bar or the budget, whichever is higher. */
export function historyBars(history: { month: string; spent: string }[], budget: number | null): HistoryBar[] {
  const top = Math.max(budget ?? 0, ...history.map((line) => Number(line.spent)), 0)
  return history.map((line, index) => {
    const spent = Number(line.spent)
    const over = budget !== null && spent > budget
    return {
      month: line.month,
      spent,
      height: top > 0 ? Math.max(0, spent) / top : 0,
      tone: over ? 'over' : index === history.length - 1 ? 'current' : 'past',
    }
  })
}
