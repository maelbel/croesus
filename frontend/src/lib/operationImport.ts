import type {
  OperationCsvLayout,
  OperationCsvLayoutDraft,
  OperationFileInspection,
  OperationType,
  OperationTypeChoice,
  TypeLabel,
} from '../api/types'
import type { ColumnMapping } from './csvLayout'

// Importing a broker's history file (an investment account's "Import operations"): how its CSV
// columns are read, and how the broker's own type labels ("Achat", "Coupon"…) map to types.

export const OPERATION_COLUMN_ROLES = ['ignore', 'date', 'type', 'name', 'isin', 'symbol', 'quantity', 'price', 'fees', 'amount'] as const
export type OperationColumnRole = (typeof OPERATION_COLUMN_ROLES)[number]

type ColumnField = Exclude<keyof OperationCsvLayoutDraft, 'delimiter' | 'decimal_mark' | 'date_format' | 'skip_rows' | 'has_header' | 'type_labels'>
const ROLE_FIELDS: Record<Exclude<OperationColumnRole, 'ignore'>, ColumnField> = {
  date: 'date_column',
  type: 'type_column',
  name: 'name_column',
  isin: 'isin_column',
  symbol: 'symbol_column',
  quantity: 'quantity_column',
  price: 'price_column',
  fees: 'fees_column',
  amount: 'amount_column',
}

export function emptyOperationDraft(): OperationCsvLayoutDraft {
  return {
    delimiter: null,
    decimal_mark: null,
    date_format: null,
    skip_rows: 0,
    has_header: true,
    date_column: null,
    type_column: null,
    amount_column: null,
    name_column: null,
    isin_column: null,
    symbol_column: null,
    quantity_column: null,
    price_column: null,
    fees_column: null,
    type_labels: {},
  }
}

/** Where to start: the account's saved layout when it still fits the file, else Croesus's guess. */
export function initialOperationDraft(inspection: OperationFileInspection): OperationCsvLayoutDraft {
  if (inspection.saved_layout && inspection.saved_layout_fits) return { ...inspection.saved_layout, type_labels: { ...inspection.saved_layout.type_labels } }
  return { ...emptyOperationDraft(), ...(inspection.detected ?? {}), type_labels: { ...(inspection.detected?.type_labels ?? {}) } }
}

export function operationColumnRole(draft: OperationCsvLayoutDraft, column: number): OperationColumnRole {
  for (const [role, field] of Object.entries(ROLE_FIELDS) as [Exclude<OperationColumnRole, 'ignore'>, ColumnField][]) {
    if (draft[field] === column) return role
  }
  return 'ignore'
}

/** The draft with `column` given `role`: a column has one role, and each role one column. Moving
 * the type to another column forgets the labels mapped from the old one. */
export function withOperationColumnRole(draft: OperationCsvLayoutDraft, column: number, role: OperationColumnRole): OperationCsvLayoutDraft {
  const next = { ...draft }
  for (const field of Object.values(ROLE_FIELDS)) {
    if (next[field] === column) next[field] = null
  }
  if (role !== 'ignore') next[ROLE_FIELDS[role]] = column
  if (next.type_column !== draft.type_column) next.type_labels = {}
  return next
}

export const OPERATION_COLUMNS: ColumnMapping<OperationCsvLayoutDraft, OperationColumnRole> = {
  roles: OPERATION_COLUMN_ROLES,
  roleOf: operationColumnRole,
  withRole: withOperationColumnRole,
  labelKey: (role) => `operationImport.role_${role}`,
  hintKey: 'operationImport.columnsHint',
}

/** What still needs choosing before the file can be read, as translation keys. */
export function missingOperationChoices(draft: OperationCsvLayoutDraft): string[] {
  const missing: string[] = []
  if (!draft.delimiter) missing.push('csv.missingDelimiter')
  if (!draft.decimal_mark) missing.push('csv.missingDecimalMark')
  if (!draft.date_format) missing.push('csv.missingDateFormat')
  if (draft.date_column === null) missing.push('csv.missingDate')
  if (draft.type_column === null) missing.push('operationImport.missingType')
  if (draft.amount_column === null) missing.push('csv.missingAmount')
  return missing
}

export function completeOperationLayout(draft: OperationCsvLayoutDraft): OperationCsvLayout | null {
  return missingOperationChoices(draft).length === 0 ? (draft as OperationCsvLayout) : null
}

/** The draft with one of the broker's labels mapped to a type (or ignored). */
export function withTypeLabel(draft: OperationCsvLayoutDraft, label: string, choice: OperationTypeChoice): OperationCsvLayoutDraft {
  return { ...draft, type_labels: { ...draft.type_labels, [label]: choice } }
}

/** The draft with Croesus's guesses kept as the user's mapping, so the saved layout reads the
 * account's next file the same way, even if guessing changes. Labels already mapped stay as they are. */
export function withGuessesConfirmed(draft: OperationCsvLayoutDraft, labels: TypeLabel[]): OperationCsvLayoutDraft {
  const confirmed = { ...draft.type_labels }
  for (const label of labels) {
    if (label.type !== null && !(label.label in confirmed)) confirmed[label.label] = label.type
  }
  return { ...draft, type_labels: confirmed }
}

/** Labels that still need a type: their rows are rejected until then. */
export function unmappedLabels(labels: TypeLabel[]): TypeLabel[] {
  return labels.filter((label) => label.type === null)
}

/** How each type shows in lists: its chip colour. */
export const OPERATION_TYPE_TONE: Record<OperationType, 'in' | 'out' | 'neutral'> = {
  buy: 'neutral',
  sell: 'neutral',
  dividend: 'in',
  interest: 'in',
  fee: 'out',
  tax: 'out',
  deposit: 'in',
  withdrawal: 'out',
  split: 'neutral',
}
