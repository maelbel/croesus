import type { Account, AccountType, HoldingChange, PositionCsvLayout, PositionCsvLayoutDraft, PositionFileInspection } from '../api/types'
import type { ColumnMapping } from './csvLayout'

// Importing a broker's positions file (an investment account's "Import positions"): how its CSV
// columns are read, and how the review describes each holding.

export const POSITION_COLUMN_ROLES = ['ignore', 'name', 'isin', 'symbol', 'quantity', 'unit_cost', 'price'] as const
export type PositionColumnRole = (typeof POSITION_COLUMN_ROLES)[number]

type ColumnField = Exclude<keyof PositionCsvLayoutDraft, 'delimiter' | 'decimal_mark' | 'skip_rows' | 'has_header'>
const ROLE_FIELDS: Record<Exclude<PositionColumnRole, 'ignore'>, ColumnField> = {
  name: 'name_column',
  isin: 'isin_column',
  symbol: 'symbol_column',
  quantity: 'quantity_column',
  unit_cost: 'unit_cost_column',
  price: 'price_column',
}

export function emptyPositionDraft(): PositionCsvLayoutDraft {
  return {
    delimiter: null,
    decimal_mark: null,
    skip_rows: 0,
    has_header: true,
    name_column: null,
    isin_column: null,
    symbol_column: null,
    quantity_column: null,
    unit_cost_column: null,
    price_column: null,
  }
}

/** Where to start: the account's saved layout when it still fits the file, else Croesus's guess. */
export function initialPositionDraft(inspection: PositionFileInspection): PositionCsvLayoutDraft {
  if (inspection.saved_layout && inspection.saved_layout_fits) return { ...inspection.saved_layout }
  return { ...emptyPositionDraft(), ...(inspection.detected ?? {}) }
}

export function positionColumnRole(draft: PositionCsvLayoutDraft, column: number): PositionColumnRole {
  for (const [role, field] of Object.entries(ROLE_FIELDS) as [Exclude<PositionColumnRole, 'ignore'>, ColumnField][]) {
    if (draft[field] === column) return role
  }
  return 'ignore'
}

/** The draft with `column` given `role`: a column has one role, and each role one column. */
export function withPositionColumnRole(draft: PositionCsvLayoutDraft, column: number, role: PositionColumnRole): PositionCsvLayoutDraft {
  const next = { ...draft }
  for (const field of Object.values(ROLE_FIELDS)) {
    if (next[field] === column) next[field] = null
  }
  if (role !== 'ignore') next[ROLE_FIELDS[role]] = column
  return next
}

export const POSITION_COLUMNS: ColumnMapping<PositionCsvLayoutDraft, PositionColumnRole> = {
  roles: POSITION_COLUMN_ROLES,
  roleOf: positionColumnRole,
  withRole: withPositionColumnRole,
  labelKey: (role) => `positionImport.role_${role}`,
  hintKey: 'positionImport.columnsHint',
}

/** What still needs choosing before the file can be read, as translation keys. */
export function missingPositionChoices(draft: PositionCsvLayoutDraft): string[] {
  const missing: string[] = []
  if (!draft.delimiter) missing.push('csv.missingDelimiter')
  if (!draft.decimal_mark) missing.push('csv.missingDecimalMark')
  if (draft.name_column === null) missing.push('positionImport.missingName')
  if (draft.quantity_column === null) missing.push('positionImport.missingQuantity')
  if (draft.unit_cost_column === null) missing.push('positionImport.missingUnitCost')
  return missing
}

/** The complete layout, or null while something is still missing. */
export function completePositionLayout(draft: PositionCsvLayoutDraft): PositionCsvLayout | null {
  return missingPositionChoices(draft).length === 0 ? (draft as PositionCsvLayout) : null
}

/** A number as the API sends it ("30.00000000"), without trailing zeros: "30", "12.5". */
export function trimNumber(value: string): string {
  return value.includes('.') ? value.replace(/\.?0+$/, '') : value
}

/** What changes on a holding, for the review: "20 → 30" when the quantity changes, "unchanged" or
 * the new quantity alone otherwise. Same for the unit cost, formatted by `money`. */
export function changeText(before: string | null, after: string, format: (value: string) => string = trimNumber): {
  before: string | null
  after: string
} {
  const changed = before !== null && Number(before) !== Number(after)
  return { before: changed ? format(before) : null, after: format(after) }
}

/** The order the review lists holdings in: what changes first (added, then changed), then the rest,
 * each by name. */
export function reviewOrder(holdings: HoldingChange[]): HoldingChange[] {
  const rank = { added: 0, changed: 1, unchanged: 2 } as const
  return [...holdings].sort((a, b) => rank[a.status] - rank[b.status] || a.name.localeCompare(b.name))
}

/** The account types a broker's file (positions, operations) can be imported into. */
export const BROKER_ACCOUNT_TYPES: readonly AccountType[] = ['pea', 'brokerage', 'per', 'crypto']

export function canImportBrokerFiles(account: Account): boolean {
  return BROKER_ACCOUNT_TYPES.includes(account.type)
}
