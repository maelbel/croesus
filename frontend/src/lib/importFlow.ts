import type { ImportPreviewRow } from '../api/types'

// The import flow's steps, as the Import artboards draw them: File chosen → Columns (CSV only) →
// Review → Saved.
export const IMPORT_STEPS = ['file', 'columns', 'review', 'saved'] as const
export type ImportStep = (typeof IMPORT_STEPS)[number]

export interface StepView {
  step: ImportStep
  number: number
  state: 'done' | 'current' | 'todo'
  /** The Columns step of an OFX file: shown as done, "not needed for OFX". */
  notNeeded: boolean
}

/** The step bar for the current step. An OFX file has no Columns step: once past the file, it
 * shows as done, "not needed for OFX". */
export function stepBar(current: ImportStep, format: 'ofx' | 'csv' | null): StepView[] {
  const index = IMPORT_STEPS.indexOf(current)
  return IMPORT_STEPS.map((step, i) => {
    const notNeeded = step === 'columns' && format === 'ofx' && index > 0
    return {
      step,
      number: i + 1,
      state: i < index || notNeeded ? 'done' : i === index ? 'current' : 'todo',
      notNeeded,
    }
  })
}

/** What a row's Category cell says. A transfer, a repayment or a contribution takes the place of a
 * category; `via` is where it comes from: a rule, a recurring payment, a paired transfer, or a link
 * a rule made (repayment, contribution). */
export type RowCategory =
  | { kind: 'transfer'; id: number; via: 'paired' }
  | { kind: 'repayment'; id: number; via: 'linked' }
  | { kind: 'contribution'; id: number; via: 'linked' }
  | { kind: 'category'; id: number; via: 'rule' | 'recurring' | null }
  | { kind: 'none'; via: 'recurring' | null }

export function rowCategory(row: ImportPreviewRow): RowCategory {
  if (row.transfer_account_id !== null) return { kind: 'transfer', id: row.transfer_account_id, via: 'paired' }
  if (row.repayment_liability_id !== null) return { kind: 'repayment', id: row.repayment_liability_id, via: 'linked' }
  if (row.contribution_account_id !== null) return { kind: 'contribution', id: row.contribution_account_id, via: 'linked' }
  const recurring = row.recurring ? 'recurring' : null
  if (row.category_id !== null) return { kind: 'category', id: row.category_id, via: row.category_by_rule ? 'rule' : recurring }
  return { kind: 'none', via: recurring }
}

/** The rows the review lists: new and rejected ones, and the already-imported ones when asked. */
export function visibleRows(rows: ImportPreviewRow[], showDuplicates: boolean): ImportPreviewRow[] {
  return showDuplicates ? rows : rows.filter((row) => row.status !== 'duplicate')
}

/** The file's size as the review writes it: "18 KB", "1.2 MB". */
export function fileSize(bytes: number): string {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

/** The day before the file's first row: where a payment missing from the ledger most likely
 * belongs ("usually a payment dated before the 1st"). */
export function dayBefore(isoDate: string): string {
  const day = new Date(`${isoDate}T00:00:00Z`)
  day.setUTCDate(day.getUTCDate() - 1)
  return day.toISOString().slice(0, 10)
}
