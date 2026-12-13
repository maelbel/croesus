import type {
  ValuationAccountChoice,
  ValuationFileInspection,
  ValuationLayout,
  ValuationLayoutDraft,
  ValueChange,
} from '../api/types'
import type { ColumnMapping } from './csvLayout'

// Importing valuation history from a spreadsheet (#174, docs/design/spreadsheet-import.md): how
// its columns are read in either shape, which of your accounts each name in the file goes to, and
// how the review groups what saving does.

/** The layout being chosen: the guessed or saved settings, the sheet, and the account mapping. */
export interface ValuationDraft extends ValuationLayoutDraft {
  sheet: string | null
  /** Each account as the file names it → one of your accounts, or null to skip it. */
  accounts: Record<string, number | null>
}

export function emptyValuationDraft(): ValuationDraft {
  return {
    shape: null,
    sheet: null,
    delimiter: null,
    decimal_mark: null,
    date_format: null,
    skip_rows: 0,
    has_header: true,
    date_column: null,
    account_column: null,
    value_column: null,
    currency_column: null,
    accounts: {},
  }
}

/** Where to start: the saved layout when it still fits the file, else Croesus's guess. The saved
 * account mapping is kept either way: the next file usually names the same accounts. */
export function initialValuationDraft(inspection: ValuationFileInspection): ValuationDraft {
  const saved = inspection.saved_layout
  if (saved && inspection.saved_layout_fits) return { ...saved, sheet: inspection.sheet, accounts: { ...saved.accounts } }
  return { ...emptyValuationDraft(), ...inspection.detected, sheet: inspection.sheet, accounts: { ...(saved?.accounts ?? {}) } }
}

// --- Columns -----------------------------------------------------------------------------------

export const ROWS_ROLES = ['ignore', 'date', 'account', 'value', 'currency'] as const
export type RowsRole = (typeof ROWS_ROLES)[number]

type RowsField = 'date_column' | 'account_column' | 'value_column' | 'currency_column'
const ROWS_FIELDS: Record<Exclude<RowsRole, 'ignore'>, RowsField> = {
  date: 'date_column',
  account: 'account_column',
  value: 'value_column',
  currency: 'currency_column',
}

/** One row per value: a column each for the date, the account, the value and (optionally) the
 * currency. A column has one role, and each role one column. */
export const ROWS_COLUMNS: ColumnMapping<ValuationDraft, RowsRole> = {
  roles: ROWS_ROLES,
  roleOf: (draft, column) => {
    for (const [role, field] of Object.entries(ROWS_FIELDS) as [Exclude<RowsRole, 'ignore'>, RowsField][]) {
      if (draft[field] === column) return role
    }
    return 'ignore'
  },
  withRole: (draft, column, role) => {
    const next = { ...draft }
    for (const field of Object.values(ROWS_FIELDS)) {
      if (next[field] === column) next[field] = null
    }
    if (role !== 'ignore') next[ROWS_FIELDS[role]] = column
    return next
  },
  labelKey: (role) => `valuationImport.role_${role}`,
  hintKey: 'valuationImport.rowsHint',
}

export const COLUMNS_ROLES = ['date', 'accountValues'] as const
export type ColumnsRole = (typeof COLUMNS_ROLES)[number]

/** One column per account: the date column, and every other column holds an account's values
 * (named by its header; which account it is, or skip, is chosen below the columns). */
export const ACCOUNT_COLUMNS: ColumnMapping<ValuationDraft, ColumnsRole> = {
  roles: COLUMNS_ROLES,
  roleOf: (draft, column) => (draft.date_column === column ? 'date' : 'accountValues'),
  withRole: (draft, column, role) => {
    if (role === 'date') return { ...draft, date_column: column }
    return draft.date_column === column ? { ...draft, date_column: null } : draft
  },
  labelKey: (role) => `valuationImport.role_${role}`,
  hintKey: 'valuationImport.columnsHint',
}

/** The draft in `shape`. The other shape's columns are dropped, the date column kept. */
export function withShape(draft: ValuationDraft, shape: ValuationDraft['shape']): ValuationDraft {
  if (shape === 'columns') return { ...draft, shape, account_column: null, value_column: null, currency_column: null, has_header: true }
  return { ...draft, shape }
}

/** What still needs choosing before the file can be read, as translation keys. A CSV file needs
 * its separator, decimal mark and date format; an XLSX file has typed cells and doesn't. */
export function missingValuationChoices(draft: ValuationDraft, format: 'csv' | 'xlsx' | null): string[] {
  const missing: string[] = []
  if (!draft.shape) missing.push('valuationImport.missingShape')
  if (format === 'csv') {
    if (!draft.delimiter) missing.push('csv.missingDelimiter')
    if (!draft.decimal_mark) missing.push('csv.missingDecimalMark')
    if (!draft.date_format) missing.push('csv.missingDateFormat')
  }
  if (draft.date_column === null) missing.push('csv.missingDate')
  if (draft.shape === 'rows') {
    if (draft.account_column === null) missing.push('valuationImport.missingAccount')
    if (draft.value_column === null) missing.push('valuationImport.missingValue')
  }
  return missing
}

/** The complete layout, or null while something is still missing. */
export function completeValuationLayout(draft: ValuationDraft, format: 'csv' | 'xlsx' | null): ValuationLayout | null {
  if (missingValuationChoices(draft, format).length || !draft.shape || draft.date_column === null) return null
  return { ...draft, shape: draft.shape, date_column: draft.date_column, decimal_mark: draft.decimal_mark ?? ',' }
}

// --- Accounts ----------------------------------------------------------------------------------

/** A name as it's compared: case, accents and extra spaces ignored. */
export function normalizeName(name: string): string {
  return name.normalize('NFD').replace(/\p{M}/gu, '').toLocaleLowerCase().replace(/\s+/g, ' ').trim()
}

/** Your account named like `label`, if exactly one is. Only a suggestion: you confirm it. */
export function suggestAccount(label: string, accounts: ValuationAccountChoice[]): number | null {
  const wanted = normalizeName(label)
  const found = accounts.filter((account) => normalizeName(account.name) === wanted)
  return found.length === 1 ? found[0].id : null
}

/** The mapping with a suggestion for each name the file has that isn't mapped yet. A name with
 * no account of that name stays unmapped, for you to choose. */
export function withSuggestions(
  mapping: Record<string, number | null>,
  labels: string[],
  accounts: ValuationAccountChoice[],
): Record<string, number | null> {
  const next = { ...mapping }
  for (const label of labels) {
    if (label in next) continue
    const suggested = suggestAccount(label, accounts)
    if (suggested !== null) next[label] = suggested
  }
  return next
}

/** The mapping with only the names this file has: a name from an earlier file isn't sent. */
export function mappingFor(mapping: Record<string, number | null>, labels: string[]): Record<string, number | null> {
  return Object.fromEntries(labels.filter((label) => label in mapping).map((label) => [label, mapping[label]]))
}

// --- Review ------------------------------------------------------------------------------------

export interface AccountChanges {
  accountId: number
  values: ValueChange[]
  writes: number
}

/** The review's values by account, in the order your accounts are listed; within one, by date.
 * `writes` is how many of them saving adds or changes. */
export function groupByAccount(values: ValueChange[], accounts: ValuationAccountChoice[]): AccountChanges[] {
  const order = new Map(accounts.map((account, index) => [account.id, index]))
  const groups = new Map<number, ValueChange[]>()
  for (const value of values) groups.set(value.account_id, [...(groups.get(value.account_id) ?? []), value])
  return [...groups.entries()]
    .sort(([a], [b]) => (order.get(a) ?? Infinity) - (order.get(b) ?? Infinity))
    .map(([accountId, list]) => ({
      accountId,
      values: [...list].sort((a, b) => a.date.localeCompare(b.date)),
      writes: list.filter((value) => value.status === 'added' || value.status === 'changed').length,
    }))
}

/** Whether the file's value was rounded to the cent ("1100.004" saved as "1100.00"). */
export function wasRounded(value: ValueChange): boolean {
  return Number(value.file_value) !== Number(value.value)
}
