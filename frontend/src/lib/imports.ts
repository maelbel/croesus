import type { BankImport, CsvLayout } from '../api/types'

/** The file extensions the import accepts (the backend tells OFX from CSV by content). */
export const IMPORT_EXTENSIONS = ['.ofx', '.qfx', '.csv', '.txt'] as const

export function isImportFile(name: string): boolean {
  const lower = name.toLowerCase()
  return IMPORT_EXTENSIONS.some((extension) => lower.endsWith(extension))
}

/** "OFX 1", "OFX 2" or "CSV", from the stored format. */
export function formatLabel(format: string): string {
  const ofx = /^ofx(\d)$/.exec(format)
  return ofx ? `OFX ${ofx[1]}` : format.toUpperCase()
}

export type CheckTone = 'ok' | 'warn' | 'muted'

/** What the history's Check column says about an import, as a translation key with its params.
 * A balance that's off matters most, then rows the file had that couldn't be read. */
export interface ImportCheck {
  key: string
  params: Record<string, number>
  /** For keys that take a plural form. */
  count?: number
  tone: CheckTone
}

export function importCheck(bankImport: BankImport): ImportCheck {
  if (bankImport.undone_at !== null) return { key: 'imports.checkNone', params: {}, tone: 'muted' }
  if (bankImport.check_status === 'mismatch' && bankImport.check_difference !== null) {
    return { key: 'imports.checkOff', params: { amount: Math.abs(Number(bankImport.check_difference)) }, tone: 'warn' }
  }
  if (bankImport.rejected_count > 0) {
    const count = bankImport.rejected_count
    return { key: 'imports.checkRejected', params: { count }, count, tone: 'warn' }
  }
  switch (bankImport.check_status) {
    case 'matched':
      return { key: 'imports.checkMatches', params: {}, tone: 'ok' }
    case 'no_anchor':
      return { key: 'imports.checkNoAnchor', params: {}, tone: 'muted' }
    case 'no_file_balance':
      return { key: 'imports.checkNoFileBalance', params: {}, tone: 'muted' }
    default:
      return { key: 'imports.checkNone', params: {}, tone: 'muted' }
  }
}

/** A saved layout's summary line, as the Saved CSV layouts panel words it: "Separator ; ·
 * decimals , · dates dd/mm/yyyy · debit and credit columns · 1 header row". The separator and
 * decimal mark are returned on their own so they can be shown as code; a tab separator is null,
 * for the caller to write as a word. */
export function layoutSummary(layout: CsvLayout) {
  return {
    delimiter: layout.delimiter === '\t' ? null : layout.delimiter,
    decimalMark: layout.decimal_mark,
    dateFormat: layout.date_format,
    amountKey: layout.amount_column !== null ? 'imports.layoutSignedAmount' : 'imports.layoutDebitCredit',
    skippedLines: layout.skip_rows,
    hasHeader: layout.has_header,
  }
}

/** The columns a layout editor without a file shows: every column the layout uses, plus `extra`
 * more to move a role to. */
export function editableColumnCount(layout: CsvLayout, extra = 2): number {
  const used = [
    layout.date_column,
    ...layout.label_columns,
    layout.amount_column,
    layout.debit_column,
    layout.credit_column,
    layout.balance_column,
  ].filter((column): column is number => column !== null)
  return Math.max(...used) + 1 + extra
}
