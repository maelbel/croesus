import type { RouteLocationRaw } from 'vue-router'
import type { Account, BankImport, OperationImport, PositionImport, ValuationImport } from '../api/types'
import { isCashAccount } from './cashflow'
import { canImportBrokerFiles } from './positionImport'

// The Import page (/import): which kinds of file each account takes, where each kind's steps are,
// and the one history of every kind of import.

export const IMPORT_KINDS = ['bank', 'positions', 'operations'] as const
export type ImportKind = (typeof IMPORT_KINDS)[number]

export function isImportKind(value: unknown): value is ImportKind {
  return (IMPORT_KINDS as readonly unknown[]).includes(value)
}

/** Every kind the history lists: the account kinds, and valuation history from a spreadsheet
 * (#174), which isn't tied to one account. */
export const HISTORY_KINDS = [...IMPORT_KINDS, 'spreadsheet'] as const
export type HistoryKind = (typeof HISTORY_KINDS)[number]

/** The kinds of file an account takes: a bank file for a cash account (while Cash flow is shown),
 * a broker's positions or operations for an investment account. Positions only while its
 * holdings are entered by hand: once they're computed from its operations, a positions file
 * would be overwritten by them. */
export function importKindsFor(account: Account, cashflowVisible: boolean): ImportKind[] {
  if (isCashAccount(account.type)) return cashflowVisible ? ['bank'] : []
  if (!canImportBrokerFiles(account)) return []
  return account.holdings_from_operations ? ['operations'] : ['positions', 'operations']
}

/** The kind of file being imported: the account's only one, else the one picked (or asked for by
 * a link) while the account takes it. */
export function resolveKind(kinds: ImportKind[], chosen: ImportKind | null): ImportKind | null {
  if (kinds.length === 1) return kinds[0]
  return chosen !== null && kinds.includes(chosen) ? chosen : null
}

/** The accounts a file can be imported into, by name. */
export function importableAccounts(accounts: Account[], cashflowVisible: boolean): Account[] {
  return accounts
    .filter((account) => importKindsFor(account, cashflowVisible).length > 0)
    .sort((a, b) => a.name.localeCompare(b.name))
}

/** The Import page, with the account and kind already chosen when known. */
export function importPage(choice: { account?: number; kind?: ImportKind } = {}): RouteLocationRaw {
  const query: Record<string, string> = {}
  if (choice.account !== undefined) query.account = String(choice.account)
  if (choice.kind) query.kind = choice.kind
  return { name: 'import', query }
}

/** Where a kind's own steps are, for this account. */
export function importStepsRoute(kind: ImportKind, account: number): RouteLocationRaw {
  if (kind === 'bank') return { name: 'import-bank', query: { account: String(account) } }
  return { name: kind === 'positions' ? 'import-positions' : 'import-operations', params: { id: String(account) } }
}

export type ImportRecord =
  | { kind: 'bank'; record: BankImport }
  | { kind: 'positions'; record: PositionImport }
  | { kind: 'operations'; record: OperationImport }
  | { kind: 'spreadsheet'; record: ValuationImport }

/** Every kind of import in one list, newest first. */
export function mergeHistory(
  bank: BankImport[],
  positions: PositionImport[],
  operations: OperationImport[],
  spreadsheets: ValuationImport[] = [],
): ImportRecord[] {
  const all: ImportRecord[] = [
    ...bank.map((record) => ({ kind: 'bank' as const, record })),
    ...positions.map((record) => ({ kind: 'positions' as const, record })),
    ...operations.map((record) => ({ kind: 'operations' as const, record })),
    ...spreadsheets.map((record) => ({ kind: 'spreadsheet' as const, record })),
  ]
  return all.sort((a, b) => b.record.imported_at.localeCompare(a.record.imported_at) || b.record.id - a.record.id)
}

/** The accounts an import went into: one, or several for a spreadsheet. */
export function importAccountIds(row: ImportRecord): number[] {
  return row.kind === 'spreadsheet' ? row.record.account_ids : [row.record.account_id]
}

export interface HistoryFilter {
  account: number | null
  kind: HistoryKind | null
}

export function filterHistory(rows: ImportRecord[], filter: HistoryFilter): ImportRecord[] {
  return rows.filter(
    (row) =>
      (filter.account === null || importAccountIds(row).includes(filter.account)) && (filter.kind === null || row.kind === filter.kind),
  )
}
