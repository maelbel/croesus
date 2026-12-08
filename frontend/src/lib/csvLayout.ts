import type { CsvLayout, CsvLayoutDraft, FileInspection } from '../api/types'

export const COLUMN_ROLES = ['ignore', 'date', 'label', 'amount', 'debit', 'credit', 'balance'] as const
export type ColumnRole = (typeof COLUMN_ROLES)[number]

type SingleRole = Exclude<ColumnRole, 'ignore' | 'label'>
const SINGLE_ROLE_FIELDS: Record<SingleRole, keyof CsvLayoutDraft> = {
  date: 'date_column',
  amount: 'amount_column',
  debit: 'debit_column',
  credit: 'credit_column',
  balance: 'balance_column',
}

export function emptyDraft(): CsvLayoutDraft {
  return {
    delimiter: null,
    decimal_mark: null,
    date_format: null,
    skip_rows: 0,
    has_header: true,
    date_column: null,
    label_columns: [],
    amount_column: null,
    debit_column: null,
    credit_column: null,
    balance_column: null,
  }
}

/** Where to start: the account's saved layout when it still fits the file, else Croesus's guess. */
export function initialDraft(inspection: FileInspection): CsvLayoutDraft {
  if (inspection.saved_layout && inspection.saved_layout_fits) return { ...inspection.saved_layout }
  return { ...emptyDraft(), ...(inspection.detected ?? {}) }
}

export function columnRole(draft: CsvLayoutDraft, column: number): ColumnRole {
  if (draft.label_columns.includes(column)) return 'label'
  for (const [role, field] of Object.entries(SINGLE_ROLE_FIELDS) as [SingleRole, keyof CsvLayoutDraft][]) {
    if (draft[field] === column) return role
  }
  return 'ignore'
}

/** The draft with `column` given `role`. A column has one role; date, amount, debit, credit and
 * balance belong to one column each (labels can span several); a signed amount and a
 * debit/credit pair are exclusive. */
export function withColumnRole(draft: CsvLayoutDraft, column: number, role: ColumnRole): CsvLayoutDraft {
  const next: CsvLayoutDraft = { ...draft, label_columns: draft.label_columns.filter((c) => c !== column) }
  for (const field of Object.values(SINGLE_ROLE_FIELDS)) {
    if (next[field] === column) (next[field] as number | null) = null
  }
  if (role === 'label') {
    next.label_columns = [...next.label_columns, column].sort((a, b) => a - b)
  } else if (role !== 'ignore') {
    ;(next[SINGLE_ROLE_FIELDS[role]] as number | null) = column
    if (role === 'amount') next.debit_column = next.credit_column = null
    if (role === 'debit' || role === 'credit') next.amount_column = null
  }
  return next
}

/** What still needs choosing before the file can be read, as translation keys. */
export function missingChoices(draft: CsvLayoutDraft): string[] {
  const missing: string[] = []
  if (!draft.delimiter) missing.push('csv.missingDelimiter')
  if (!draft.decimal_mark) missing.push('csv.missingDecimalMark')
  if (!draft.date_format) missing.push('csv.missingDateFormat')
  if (draft.date_column === null) missing.push('csv.missingDate')
  if (draft.label_columns.length === 0) missing.push('csv.missingLabel')
  const split = draft.debit_column !== null || draft.credit_column !== null
  if (draft.amount_column === null && !split) missing.push('csv.missingAmount')
  if (split && (draft.debit_column === null || draft.credit_column === null)) missing.push('csv.missingDebitCredit')
  return missing
}

/** The complete layout, or null while something is still missing. */
export function completeLayout(draft: CsvLayoutDraft): CsvLayout | null {
  return missingChoices(draft).length === 0 ? (draft as CsvLayout) : null
}

/** A column's spreadsheet letter: A for the first, Z for the 26th, then AA, AB… */
export function columnLetter(index: number): string {
  let letters = ''
  for (let n = index + 1; n > 0; n = Math.floor((n - 1) / 26)) letters = String.fromCharCode(65 + ((n - 1) % 26)) + letters
  return letters
}

/** Column titles for the mapping grid: the file's own header when it has one, else its letter. */
export function columnTitles(rows: string[][], draft: CsvLayoutDraft, columnCount: number): string[] {
  const header = draft.has_header ? rows[draft.skip_rows] : undefined
  return Array.from({ length: columnCount }, (_, i) => header?.[i]?.trim() || columnLetter(i))
}

/** Why the chosen settings reject rows: the first rejected row's reason ("Line 2: '10.000000'
 * isn't an amount with ',' as decimal mark"), so the setting at fault is named, not guessed. */
export function firstRejection(rows: { status: string; reason?: string | null }[]): string | null {
  return rows.find((row) => row.status === 'rejected' && row.reason)?.reason ?? null
}
