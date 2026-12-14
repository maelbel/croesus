import { i18n } from '../i18n'

export const CURRENCIES = ['EUR', 'USD', 'GBP', 'CHF', 'JPY', 'CAD', 'AUD'] as const
export type Currency = (typeof CURRENCIES)[number]

export const ACCOUNT_TYPES = [
  'checking',
  'regulated_savings',
  'pea',
  'life_insurance',
  'per',
  'brokerage',
  'crypto',
  'real_estate',
  'scpi',
  'other',
] as const

export type AccountType = (typeof ACCOUNT_TYPES)[number]

export function accountTypeLabel(type: AccountType): string {
  return i18n.global.t(`accountTypes.${type}`)
}

export interface Account {
  id: number
  name: string
  type: AccountType
  currency: Currency
  institution: string | null
  opened_at: string | null
  /** Which regulated savings account this is (Livret A, LDDS, LEP…); null for other types. */
  savings_kind: SavingsKind | null
  is_emergency_fund: boolean
  emergency_fund_target: string | null
  notes: string | null
  /** Holdings computed from the operations ledger (#188); changed only through /derived-holdings. */
  holdings_from_operations: boolean
  /** Visible, read-only, to the other members of your household (#205). */
  shared: boolean
  /** Who owns it when it's another member's shared account; null when it's yours. */
  owner: Owner | null
  /** Another member's shared account: you can read it, not change it. */
  read_only: boolean
  created_at: string
  updated_at: string
}

/** The member who owns an item they share with your household (#205). */
export interface Owner {
  id: number
  name: string
}

export const SAVINGS_KINDS = ['livret_a', 'ldds', 'lep', 'other'] as const
export type SavingsKind = (typeof SAVINGS_KINDS)[number]

export type AccountCreate = Omit<Account, 'id' | 'holdings_from_operations' | 'owner' | 'read_only' | 'created_at' | 'updated_at'>
export type AccountUpdate = Partial<AccountCreate>

export interface Valuation {
  id: number
  account_id: number
  date: string
  value: string
  note: string | null
  created_at: string
}

export type ValuationCreate = Omit<Valuation, 'id' | 'created_at'>
export type ValuationUpdate = Partial<Omit<ValuationCreate, 'account_id'>>

/** Must match AUTO_VALUATION_NOTE in backend/app/services/holdings_valuation.py. */
export const AUTO_VALUATION_NOTE = 'Auto-calculated from holdings'

/** Must match LEDGER_VALUATION_NOTE in backend/app/modules/cashflow/services/ledger.py. */
export const LEDGER_VALUATION_NOTE = 'Derived from transactions'

/** Account types that have a transaction ledger (backend: CASH_ACCOUNT_TYPES). */
export const CASH_ACCOUNT_TYPES: readonly AccountType[] = ['checking', 'regulated_savings']

export interface Transaction {
  id: number
  account_id: number
  date: string
  amount: string
  label: string
  label_clean: string
  note: string | null
  import_id: number | null
  category_id: number | null
  /** Who chose the category: rules never change a manual one. */
  category_source: 'manual' | 'rule' | null
  payee_id: number | null
  /** The other transaction of the transfer between your own accounts this one is part of. */
  transfer_with: number | null
  /** The investment account this debit was paid into (never spending). */
  contribution_to: number | null
  /** The loan this debit repaid. */
  repayment_of: number | null
  /** The recurring payment it is one of. */
  recurring_of: number | null
  /** Its parts when split across categories, largest first; empty otherwise. Its own category is
   * then its largest part's. */
  splits: SplitPart[]
  created_at: string
}

/** One part of a split transaction: a category (null: uncategorized) and a signed amount. */
export interface SplitPart {
  category_id: number | null
  amount: string
}

export interface TransactionCreate {
  account_id: number
  date: string
  amount: string
  label: string
  note: string | null
  category_id?: number | null
}

export type TransactionUpdate = Partial<Omit<TransactionCreate, 'account_id'>>

export interface TransactionQuery {
  account_id?: number
  date_from?: string
  date_to?: string
  search?: string
  category_id?: number
  /** Only transactions without a category (moves between your own accounts left out). */
  uncategorized?: boolean
  payee_id?: number
  /** At most this many (the API allows up to 1000, and sends 200 when left out). */
  limit?: number
}

/** Default categories have a translation `key` (e.g. "food.groceries"); `name` is set once the
 * user names or renames one, and then wins. */
export interface Category {
  id: number
  parent_id: number | null
  key: string | null
  name: string | null
  position: number
}

export const LABEL_OPERATORS = ['contains', 'starts_with', 'regex'] as const
export type LabelOperator = (typeof LABEL_OPERATORS)[number]

export interface Rule {
  id: number
  position: number
  label_operator: LabelOperator
  label_value: string
  amount_min: string | null
  amount_max: string | null
  account_id: number | null
  /** A rule sets a category, a payee, or both. */
  category_id: number | null
  payee_id: number | null
  /** Matching debits are contributions to this investment account. */
  contribution_account_id: number | null
  /** Matching debits are repayments of this loan. */
  repayment_liability_id: number | null
  enabled: boolean
  created_at: string
}

export type RuleCreate = Omit<Rule, 'id' | 'position' | 'created_at'>
export type RuleUpdate = Partial<RuleCreate>

export interface Payee {
  id: number
  name: string
  transaction_count: number
  /** Net total, transfers between your own accounts left out. */
  total: string
  last_date: string | null
  /** The category most of its transactions have. */
  top_category_id: number | null
  /** Net total over the last six months, the current one included. */
  six_month_total: string
  /** The bank labels it was built from, without dates and card numbers, most frequent first. */
  labels: string[]
  /** The rule that gives its transactions their category, and that rule's category. */
  rule_id: number | null
  default_category_id: number | null
}

/** Two payees that look like the same one: `payee` would merge into `into`. */
export interface PayeeDuplicate {
  payee: { id: number; name: string }
  /** Its most frequent bank label, as the suggestion quotes it. */
  label: string | null
  transaction_count: number
  into: { id: number; name: string }
}

export interface PayeeDetail extends Payee {
  monthly: { month: string; total: string }[]
  /** Loans its transactions repay. */
  repaid_liability_ids: number[]
  /** Your accounts its transactions pay into. */
  contribution_account_ids: number[]
}

/** A loan's balance on a date: typed by hand, or derived from its repayments. */
export interface LiabilityBalance {
  id: number
  date: string
  amount: string
  note: string | null
  derived: boolean
  created_at: string
}

/** Transactions linked to an investment account (contributions) or a loan (repayments). */
/** How a link was made: by one of your rules, by Croesus, or by you. */
export type LinkOrigin = 'rule' | 'auto' | 'user'

export interface LinkedTransactions {
  transactions: Transaction[]
  /** What was paid in, as a positive amount. */
  total: string
  /** How each transaction (by id) was linked. */
  origins: Record<number, LinkOrigin>
}

/** An investment account's contributions: its linked transfers, then, from the start of its broker
 * history (`ledger_start`), that history's deposits and withdrawals (`operations`) instead. */
export interface AccountContributions extends LinkedTransactions {
  /** Counted deposits and withdrawals, newest first. */
  operations: InvestmentOperation[]
  /** The account's first imported operation; transfers from then on aren't counted again. */
  ledger_start: string | null
  /** Paid in, withdrawals left out: what the PEA ceiling counts. `total` is net of them. */
  deposited: string
}

/** GET /cashflow/rules/matches: one line per rule, in the rules' order. */
export interface RuleMatches {
  rule_id: number
  matched: number
}

/** GET /cashflow/stats/category-totals: each category's net total over a month (money in minus
 * money out), subcategories on their own; categories without transactions are absent. */
export interface CategoryTotals {
  currency: Currency
  month: string
  categories: { category_id: number | null; total: string }[]
}

export interface RuleTestResult {
  rule_id: number | null
  category_id: number | null
  payee_id: number | null
}

export type ReconciliationStatus = 'matched' | 'mismatch' | 'no_anchor' | 'no_file_balance'

/** A bank file's closing balance against the ledger on that day. `no_anchor`: the account has no
 * manual value to start the ledger from, and `file_balance` can be saved as one. */
export interface Reconciliation {
  status: ReconciliationStatus
  file_balance: string | null
  file_balance_date: string | null
  ledger_balance: string | null
  difference: string | null
  import_id: number | null
  /** Whether the account has a manual valuation to start its ledger from: without one, no
   * balance is derived from its transactions. */
  has_anchor: boolean
}

export interface ImportPreviewRow {
  status: 'new' | 'duplicate' | 'rejected'
  date: string | null
  amount: string | null
  label: string | null
  reason: string | null
  /** A new row's category once saved (asked with with_outcome), or a duplicate's in the ledger. */
  category_id: number | null
  /** The rest is only filled in when asked with with_outcome: what saving does to a new row. */
  category_by_rule: boolean
  transfer_account_id: number | null
  contribution_account_id: number | null
  repayment_liability_id: number | null
  recurring: boolean
}

export interface ImportPreview {
  format: string
  currency: string | null
  new_count: number
  duplicate_count: number
  rejected_count: number
  rows: ImportPreviewRow[]
  reconciliation: Reconciliation
  date_from: string | null
  date_to: string | null
  /** New rows a rule categorizes; null unless asked with with_outcome. */
  sorted_by_rules: number | null
  /** New rows still without a category, transfers and contributions aside; null unless asked. */
  left_to_categorize: number | null
}

export const CSV_DELIMITERS = [';', ',', '\t', '|'] as const
export type CsvDelimiter = (typeof CSV_DELIMITERS)[number]
export const CSV_DECIMAL_MARKS = [',', '.'] as const
export type CsvDecimalMark = (typeof CSV_DECIMAL_MARKS)[number]
export const CSV_DATE_FORMATS = ['dd/mm/yyyy', 'dd-mm-yyyy', 'dd.mm.yyyy', 'dd/mm/yy', 'yyyy-mm-dd', 'mm/dd/yyyy'] as const
export type CsvDateFormat = (typeof CSV_DATE_FORMATS)[number]

/** How to read one bank's CSV export (backend: schemas/csv.py's CsvLayout). Columns are 0-based;
 * the amount is either `amount_column` or `debit_column` + `credit_column`. */
export interface CsvLayout {
  delimiter: CsvDelimiter
  decimal_mark: CsvDecimalMark
  date_format: CsvDateFormat
  skip_rows: number
  has_header: boolean
  date_column: number
  label_columns: number[]
  amount_column: number | null
  debit_column: number | null
  credit_column: number | null
  balance_column: number | null
}

/** A layout being chosen: anything may still be missing. */
export type CsvLayoutDraft = {
  [K in keyof CsvLayout]: K extends 'skip_rows' | 'has_header' | 'label_columns' ? CsvLayout[K] : CsvLayout[K] | null
}

export interface FileInspection {
  format: 'ofx' | 'csv'
  rows: string[][]
  column_count: number
  detected: CsvLayoutDraft | null
  saved_layout: CsvLayout | null
  saved_layout_fits: boolean
}

export interface BankImport {
  id: number
  account_id: number
  file_name: string
  format: string
  new_count: number
  duplicate_count: number
  rejected_count: number
  balance: string | null
  balance_date: string | null
  imported_at: string
  can_undo: boolean
  /** The balance check when the import was confirmed; null for imports made before it was kept. */
  check_status: ReconciliationStatus | null
  /** File balance minus ledger, for a mismatch. */
  check_difference: string | null
  /** When the import was undone (its transactions removed); null while it stands. */
  undone_at: string | null
  removed_count: number | null
}

/** GET /cashflow/csv-layouts: the layout an account's next CSV file is read with. */
export interface SavedCsvLayout {
  account_id: number
  layout: CsvLayout
  updated_at: string
}

export const ASSET_CLASSES = ['stock', 'etf', 'crypto', 'fund', 'other'] as const
export type AssetClass = (typeof ASSET_CLASSES)[number]

export function assetClassLabel(assetClass: AssetClass): string {
  return i18n.global.t(`assetClasses.${assetClass}`)
}

export interface Asset {
  id: number
  account_id: number
  name: string
  symbol: string | null
  /** The security's ISIN; position imports match holdings on it first. */
  isin: string | null
  asset_class: AssetClass
  quantity: string
  unit_cost: string
  current_price: string | null
  price_updated_at: string | null
  created_at: string
  updated_at: string
}

export type AssetCreate = Omit<
  Asset,
  'id' | 'current_price' | 'price_updated_at' | 'created_at' | 'updated_at'
>
export type AssetUpdate = Partial<Omit<AssetCreate, 'account_id'>>

/** How to read one broker's CSV positions export (backend: schemas/position_import.py's
 * PositionCsvLayout). Columns are 0-based; the name, quantity and unit cost are needed. */
export interface PositionCsvLayout {
  delimiter: CsvDelimiter
  decimal_mark: CsvDecimalMark
  skip_rows: number
  has_header: boolean
  name_column: number
  isin_column: number | null
  symbol_column: number | null
  quantity_column: number
  unit_cost_column: number
  price_column: number | null
}

/** GET /position-csv-layouts: the layout an account's next positions CSV file is read with. */
export interface SavedPositionCsvLayout {
  account_id: number
  layout: PositionCsvLayout
  updated_at: string
}

/** A positions layout being chosen: anything may still be missing. */
export type PositionCsvLayoutDraft = {
  [K in keyof PositionCsvLayout]: K extends 'skip_rows' | 'has_header' ? PositionCsvLayout[K] : PositionCsvLayout[K] | null
}

export interface PositionFileInspection {
  format: 'ofx' | 'csv'
  rows: string[][]
  column_count: number
  detected: PositionCsvLayoutDraft | null
  saved_layout: PositionCsvLayout | null
  saved_layout_fits: boolean
}

/** One holding in a positions file, and what saving does to it. */
export interface HoldingChange {
  status: 'added' | 'changed' | 'unchanged'
  /** The holding it updates; null when it's added. */
  asset_id: number | null
  matched_by: 'isin' | 'symbol' | 'name' | null
  name: string
  isin: string | null
  symbol: string | null
  asset_class: AssetClass
  quantity: string
  unit_cost: string
  /** The file gives no unit cost (OFX), so a new holding's cost is the file's price. */
  unit_cost_from_price: boolean
  price: string | null
  previous_quantity: string | null
  previous_unit_cost: string | null
  /** An ISIN but no symbol: no market price can be fetched for it. */
  unpriced: boolean
}

/** A holding that isn't in the file: kept unless the user ticks it for removal. */
export interface MissingHolding {
  asset_id: number
  name: string
  isin: string | null
  symbol: string | null
  quantity: string
}

export interface PositionImportPreview {
  format: string
  currency: string | null
  added_count: number
  changed_count: number
  unchanged_count: number
  rejected_count: number
  holdings: HoldingChange[]
  missing: MissingHolding[]
  rejected: { reason: string }[]
}

/** The holdings an account's operations give, against its current ones (nothing saved yet). */
export interface DerivedHoldingsPreview {
  enabled: boolean
  operation_count: number
  added_count: number
  changed_count: number
  unchanged_count: number
  /** Holdings the ledger doesn't hold: turning it on removes them. */
  removed_count: number
  holdings: HoldingChange[]
  missing: MissingHolding[]
  /** Securities sold beyond what the ledger saw bought: their quantity may be wrong. */
  incomplete: string[]
}

export interface DerivedHoldingsApplied {
  added_count: number
  changed_count: number
  removed_count: number
}

export interface PositionImport {
  id: number
  account_id: number
  file_name: string
  format: string
  added_count: number
  changed_count: number
  removed_count: number
  unchanged_count: number
  rejected_count: number
  imported_at: string
  can_undo: boolean
  undone_at: string | null
}

// Valuation history from a spreadsheet (#174): one file, CSV or XLSX, into several of your own
// accounts. "rows": one row per value (date, account, value, currency); "columns": a date column,
// then one column per account, named by the header.
export type ValuationShape = 'rows' | 'columns'

export interface ValuationLayout {
  shape: ValuationShape
  sheet: string | null
  delimiter: CsvDelimiter | null
  decimal_mark: CsvDecimalMark
  date_format: CsvDateFormat | null
  skip_rows: number
  has_header: boolean
  date_column: number
  account_column: number | null
  value_column: number | null
  currency_column: number | null
  /** Each account as the file names it → one of your accounts, or null to skip it. */
  accounts: Record<string, number | null>
}

export interface ValuationLayoutDraft {
  shape: ValuationShape | null
  delimiter: CsvDelimiter | null
  decimal_mark: CsvDecimalMark | null
  date_format: CsvDateFormat | null
  skip_rows: number
  has_header: boolean
  date_column: number | null
  account_column: number | null
  value_column: number | null
  currency_column: number | null
}

export interface ValuationAccountChoice {
  id: number
  name: string
  type: AccountType
  currency: Currency
}

export interface ValuationFileInspection {
  format: 'csv' | 'xlsx'
  sheets: string[]
  sheet: string | null
  rows: string[][]
  column_count: number
  detected: ValuationLayoutDraft
  saved_layout: ValuationLayout | null
  saved_layout_fits: boolean
  accounts: ValuationAccountChoice[]
}

export interface ValueChange {
  status: 'added' | 'changed' | 'unchanged' | 'skipped'
  account_id: number
  date: string
  value: string
  file_value: string
  previous_value: string | null
  replaces_computed: string | null
}

export interface ValuationImportPreview {
  format: 'csv' | 'xlsx'
  sheet: string | null
  labels: string[]
  unmapped: string[]
  added_count: number
  changed_count: number
  unchanged_count: number
  skipped_count: number
  rejected_count: number
  values: ValueChange[]
  rejected: { reason: string }[]
}

export interface ValuationImport {
  id: number
  account_ids: number[]
  file_name: string
  format: string
  added_count: number
  changed_count: number
  unchanged_count: number
  skipped_count: number
  rejected_count: number
  imported_at: string
  can_undo: boolean
  undone_at: string | null
}

export const OPERATION_TYPES = ['buy','sell', 'dividend', 'interest', 'fee', 'tax', 'deposit', 'withdrawal', 'split'] as const
export type OperationType = (typeof OPERATION_TYPES)[number]
/** What a broker's type label maps to: an operation type, or rows to leave out. */
export type OperationTypeChoice = OperationType | 'ignore'

/** How to read one broker's CSV history export (backend: schemas/operation_import.py's
 * OperationCsvLayout). Columns are 0-based; `type_labels` maps the broker's own labels. */
export interface OperationCsvLayout {
  delimiter: CsvDelimiter
  decimal_mark: CsvDecimalMark
  date_format: CsvDateFormat
  skip_rows: number
  has_header: boolean
  date_column: number
  type_column: number
  amount_column: number
  name_column: number | null
  isin_column: number | null
  symbol_column: number | null
  quantity_column: number | null
  price_column: number | null
  fees_column: number | null
  type_labels: Record<string, OperationTypeChoice>
}

/** GET /operation-csv-layouts: the layout an account's next operations CSV file is read with. */
export interface SavedOperationCsvLayout {
  account_id: number
  layout: OperationCsvLayout
  updated_at: string
}

/** An operations layout being chosen: anything may still be missing. */
export type OperationCsvLayoutDraft = {
  [K in keyof OperationCsvLayout]: K extends 'skip_rows' | 'has_header' | 'type_labels' ? OperationCsvLayout[K] : OperationCsvLayout[K] | null
}

export interface OperationFileInspection {
  format: 'ofx' | 'csv'
  rows: string[][]
  column_count: number
  detected: OperationCsvLayoutDraft | null
  saved_layout: OperationCsvLayout | null
  saved_layout_fits: boolean
}

/** One of the broker's type labels in a CSV file, and the type its rows get. */
export interface TypeLabel {
  label: string
  count: number
  /** null while it still needs choosing. */
  type: OperationTypeChoice | null
  /** Croesus's guess, not yet confirmed by the layout. */
  guessed: boolean
}

export interface OperationPreviewRow {
  status: 'new' | 'duplicate' | 'rejected'
  date: string | null
  type: OperationType | null
  name: string | null
  isin: string | null
  symbol: string | null
  asset_id: number | null
  quantity: string | null
  price: string | null
  fees: string | null
  amount: string | null
  split_ratio: string | null
  label: string | null
  reason: string | null
}

export interface OperationImportPreview {
  format: string
  currency: string | null
  new_count: number
  duplicate_count: number
  rejected_count: number
  /** Rows whose label is mapped to "ignore". */
  ignored_count: number
  rows: OperationPreviewRow[]
  type_labels: TypeLabel[]
  date_from: string | null
  date_to: string | null
}

export interface OperationImport {
  id: number
  account_id: number
  file_name: string
  format: string
  new_count: number
  duplicate_count: number
  rejected_count: number
  imported_at: string
  can_undo: boolean
  undone_at: string | null
  removed_count: number | null
}

/** One operation of an investment account's ledger. `amount` is the signed cash effect. */
export interface InvestmentOperation {
  id: number
  date: string
  type: OperationType
  asset_id: number | null
  isin: string | null
  symbol: string | null
  name: string | null
  quantity: string | null
  price: string | null
  fees: string
  amount: string
  split_ratio: string | null
  label: string | null
  import_id: number | null
}

/** Income and costs over a period. Costs (fees, taxes) are positive amounts. */
export interface IncomePeriod {
  dividends: string
  interest: string
  /** Fee operations plus the fees of buys and sales. */
  fees: string
  taxes: string
  realized_gains: string
  /** Sales of more than the ledger saw bought: left out of realized gains. */
  unpriced_sales: number
}

export interface IncomeCosts {
  /** null when the account has no operations. */
  first_operation: string | null
  last_12_months: IncomePeriod
  since_start: IncomePeriod
}

export interface OperationPage {
  items: InvestmentOperation[]
  /** Operations matching the filter, all pages together. */
  total: number
}

export interface PriceRefreshResult {
  updated: string[]
  failed: string[]
  skipped_no_symbol: number
}

export const LIABILITY_TYPES = ['mortgage', 'consumer_loan', 'other'] as const
export type LiabilityType = (typeof LIABILITY_TYPES)[number]

export function liabilityTypeLabel(type: LiabilityType): string {
  return i18n.global.t(`liabilityTypes.${type}`)
}

export interface Liability {
  id: number
  name: string
  type: LiabilityType
  currency: Currency
  initial_amount: string
  remaining_amount: string
  monthly_payment: string | null
  interest_rate: string | null
  start_date: string | null
  end_date: string | null
  /** The account holding what the loan paid for (a flat, a car), if any. */
  linked_account_id: number | null
  /** Visible, read-only, to the other members of your household (#205). */
  shared: boolean
  /** Who owns it when it's another member's shared loan; null when it's yours. */
  owner: Owner | null
  /** Another member's shared loan: you can read it, not change it. */
  read_only: boolean
  created_at: string
  updated_at: string
}

export type LiabilityCreate = Omit<Liability, 'id' | 'owner' | 'read_only' | 'created_at' | 'updated_at'>
export type LiabilityUpdate = Partial<LiabilityCreate>

export interface Envelope {
  id: number
  name: string
  target_amount: string | null
  /** For a linked envelope: what's left of the target this month (negative when overspent). */
  current_amount: string
  color: string | null
  icon: string | null
  /** Cash flow categories that fill it; empty for an envelope typed by hand. */
  category_ids: number[]
  linked: boolean
  spent_this_month: string | null
  created_at: string
  updated_at: string
}

export interface EnvelopeCreate {
  name: string
  target_amount: string | null
  current_amount?: string
  color: string | null
  icon: string | null
  category_ids: number[]
}
export type EnvelopeUpdate = Partial<EnvelopeCreate>

// One fixed data source each, at most one instance on the board.
export const LEGACY_WIDGET_TYPES = [
  'netWorthRings',
  'composition',
  'assetsByClass',
  'liabilitiesVsAssets',
  'recentValuations',
] as const
// `source` picks what the widget shows; multiple instances are allowed as
// long as no two share the same (type, source) pair.
export const CATALOG_WIDGET_TYPES = [
  'statTile',
  'trendChart',
  'breakdownDonut',
  'list',
  'payoffStatus',
  'incomeVsSpending',
  'spendingByCategory',
] as const
export const WIDGET_TYPES = [...LEGACY_WIDGET_TYPES, ...CATALOG_WIDGET_TYPES] as const
export type LegacyWidgetType = (typeof LEGACY_WIDGET_TYPES)[number]
export type CatalogWidgetType = (typeof CATALOG_WIDGET_TYPES)[number]
export type WidgetType = (typeof WIDGET_TYPES)[number]

export interface Widget {
  id: string
  type: WidgetType
  source?: string
  x: number
  y: number
  w: number
  h: number
}

/** One app from GET /apps — the server-side source of the navigation. */
export interface AppInfo {
  id: string
  name: string
  icon: string
  route: string
  order: number
  provides: string[]
  uses: string[]
  can_hide: boolean
  enabled: boolean
}

export interface DashboardLayout {
  widgets: Widget[]
  updated_at: string
}

export interface NetWorth {
  total_assets: number
  total_liabilities: number
  net_worth: number
  /** Account/liability ids excluded from the totals above because no FX rate was available for
   * their currency (see backend/app/services/fx.py's FxRateUnavailableError) — the backend never
   * fabricates a 1:1 rate, so a non-empty list here means these totals are a partial figure. */
  unconverted_accounts: number[]
  unconverted_liabilities: number[]
}

export interface NetWorthHistoryPoint {
  date: string
  total_assets: number
  total_liabilities: number
  net_worth: number
}

export interface FxRates {
  base: Currency
  /** rate[X] * amount_in_X === amount_in_base, for every currency other than base. */
  rates: Record<string, number>
  as_of: string
}

export interface AuthStatus {
  auth_enabled: boolean
  password_enabled: boolean
  oidc_enabled: boolean
  oidc_display_name: string | null
}

export interface TokenResponse {
  access_token: string
  token_type: string
}

// --- Household members and invite links (#204) ---

export type HouseholdRole = 'owner' | 'member'

export interface HouseholdMember {
  user_id: number
  name: string
  role: HouseholdRole
  is_you: boolean
}

export interface HouseholdInvite {
  id: number
  created_by: string
  expires_at: string
}

export interface Household {
  id: number
  name: string | null
  your_role: HouseholdRole
  members: HouseholdMember[]
  pending_invites: HouseholdInvite[]
}

export interface HouseholdStatus {
  household: Household | null
}

export interface InviteCreated {
  id: number
  token: string
  expires_at: string
}

export interface InvitePreview {
  household_name: string | null
  invited_by: string
}

export interface JoinRequest {
  token: string
  username: string
  password: string
  display_name: string | null
}

// --- Recurring payments, upcoming bills, left to spend (#92) ---

export type RecurringKind = 'income' | 'expense'
export type RecurringStatus = 'suggested' | 'confirmed' | 'dismissed'
export type RecurringInterval = 'weekly' | 'monthly' | 'yearly'

export interface PriceChange {
  /** The first payment at the new amount. */
  date: string
  previous_amount: string
  amount: string
  went_up: boolean
}

/** A payment expected to repeat. Amounts are positive; `kind` says which way the money goes. */
export interface Recurring {
  id: number
  account_id: number
  payee_id: number
  payee_name: string
  kind: RecurringKind
  /** Money moved to your own accounts (a transfer or a contribution), not a bill. */
  savings: boolean
  status: RecurringStatus
  interval: RecurringInterval
  /** Weekday (0 = Monday) when weekly, else day of the month (1-31). */
  anchor_day: number
  /** Month (1-12), yearly only. */
  anchor_month: number | null
  amount: string
  monthly_amount: string
  yearly_amount: string
  next_date: string
  last_paid: string | null
  /** Payments seen so far, oldest first. */
  payment_dates: string[]
  last_price_change: PriceChange | null
}

export interface RecurringUpdate {
  amount?: string
  interval?: RecurringInterval
  anchor_day?: number
  anchor_month?: number | null
}

export interface Subscriptions {
  items: Recurring[]
  monthly_total: string
  yearly_total: string
}

export interface ExpectedPayment {
  recurring_id: number
  payee_id: number
  payee_name: string
  kind: RecurringKind
  interval: RecurringInterval
  date: string
  /** Signed: money out is negative. */
  amount: string
}

export interface ProjectedDay {
  date: string
  balance: string
}

/** The next 30 days on one cash account. Without a valuation to start from, `balance` is null and
 * there's no projection. */
export interface Upcoming {
  account_id: number
  today: string
  balance: string | null
  daily_spending: string
  payments: ExpectedPayment[]
  projection: ProjectedDay[]
  lowest: ProjectedDay | null
  next_income: string | null
}

export interface BudgetSettings {
  /** Monthly budget for day-to-day spending outside envelopes filled by categories; null: none. */
  everything_else_monthly: string | null
}

export interface BudgetLine {
  /** null: the "everything else" budget. */
  envelope_id: number | null
  name: string
  budget: string
  spent: string
  left: string
}

/** The lower of what the budget allows and what the cash allows, until payday. A side that can't be
 * worked out is null and the other one is used. */
export interface LeftToSpend {
  today: string
  currency: Currency
  payday: string
  /** false: no income expected, the 1st of next month is used. */
  payday_is_income: boolean
  days_until_payday: number
  budget_total: string | null
  spent: string | null
  budget_left: string | null
  balance: string | null
  bills_before_payday: string
  cash_left: string | null
  left: string | null
  limited_by: 'budget' | 'cash' | null
  per_day: string | null
  /** Share of the budget spent, 0-1. */
  budget_used: string | null
  /** Share of the month gone, 0-1: the even-spending pace. */
  month_elapsed: string
  lines: BudgetLine[]
}

/** A confirmed recurring payment due in a month: done once paid, due until then. */
export interface ScheduledPayment {
  recurring_id: number
  payee_name: string
  due: string
  /** Positive: what was paid when done, what's expected while due. */
  amount: string
  done: boolean
  paid_on: string | null
}

export interface BudgetMonthLine {
  /** null: the "everything else" budget. */
  envelope_id: number | null
  name: string
  /** null: "everything else" isn't budgeted this month. */
  planned: string | null
  spent: string
  left: string
  /** null once the month is over. */
  left_per_day: string | null
}

/** GET /budget/months/{YYYY-MM}: expected income − fixed bills − planned savings = free to spend,
 * shared out between the spending budgets; what's left is not planned yet. */
export interface BudgetMonth {
  /** The month's first day. */
  month: string
  today: string
  currency: Currency
  timing: 'past' | 'current' | 'future'
  /** Only the current and the next month can be planned. */
  editable: boolean
  expected_income: string
  fixed_bills: string
  planned_savings: string
  free: string
  planned_total: string
  /** Negative: the budgets add up to more than the month can pay for. */
  not_planned: string
  spent: string
  /** Days still to spend in, today included; 0 for a past month. */
  days_left: number
  /** Share of the month gone, 0-1: the even-spending pace. */
  month_elapsed: string
  lines: BudgetMonthLine[]
  income: ScheduledPayment[]
  bills: ScheduledPayment[]
  savings: ScheduledPayment[]
}

export interface PlannedLine {
  envelope_id: number | null
  planned: string | null
}

/** GET /cashflow/settings. */
export interface CashflowSettings {
  /** Pulse warns when a cash account is projected to go below this, and alerts below zero. */
  low_balance_buffer: string
}

export interface MonthStats {
  /** The month's first day. */
  month: string
  income: string
  /** Money out, positive. */
  spending: string
  net: string
  /** Share of the income kept, 0-1; null without income. */
  savings_rate: string | null
}

/** GET /cashflow/stats/monthly: cash accounts in the reference currency, transfers to your own
 * accounts excluded. The current (running) month comes last; averages are over the complete
 * months before it. */
export interface MonthlyStats {
  currency: Currency
  months: MonthStats[]
  average_income: string | null
  average_spending: string | null
}

/** GET /cashflow/stats/categories: a month's spending per top-level category, largest first. */
export interface SpendingByCategory {
  currency: Currency
  month: string
  total: string
  categories: { category_id: number | null; amount: string }[]
}

export const PULSE_LEVELS = ['alert', 'warning', 'hint'] as const
export type PulseLevel = (typeof PULSE_LEVELS)[number]

/** One observation from GET /pulse. `params` holds what it's about: amounts as decimal strings,
 * dates as YYYY-MM-DD; which keys depends on `kind`. */
export interface PulseItem {
  id: string
  app: string
  kind: string
  level: PulseLevel
  params: Record<string, string | number | null>
}

export interface Pulse {
  today: string
  /** Most urgent first. */
  items: PulseItem[]
}

// --- Assistant (optional app, off by default) ---------------------------------------------------

export type AssistantProvider = 'ollama' | 'openai_compatible' | 'anthropic'

/** What it can read: each switch opens the tools that read that data. */
export interface AssistantReads {
  transactions: boolean
  accounts: boolean
  envelopes: boolean
  liabilities: boolean
  notes: boolean
}

/** What it adds to the other apps. */
export interface AssistantExtras {
  category_suggestions: boolean
  monthly_recap: boolean
  payee_cleanup: boolean
}

export interface AssistantSettings {
  /** False until the first save: the other fields are then the defaults. */
  configured: boolean
  provider: AssistantProvider
  model: string
  base_url: string | null
  has_api_key: boolean
  is_cloud: boolean
  /** False: the server has no ASSISTANT_ENCRYPTION_KEY, so no API key can be stored. */
  encryption_available: boolean
  reads: AssistantReads
  extras: AssistantExtras
}

export interface AssistantSettingsUpdate {
  provider: AssistantProvider
  model: string
  base_url: string | null
  /** Null keeps the stored key; an empty string removes it. */
  api_key: string | null
  reads?: AssistantReads
  extras?: AssistantExtras
  /** Required for a cloud provider: the user has seen what it receives. */
  acknowledged_outbound: boolean
}

export interface AssistantConnectionTest {
  ok: boolean
  error: string | null
}

export interface AssistantToolUse {
  name: string
  arguments: Record<string, unknown>
  /** What the figures are about: a category, an account, a loan… */
  subject: string | null
  period_from: string | null
  period_to: string | null
}

/** A category proposed for an uncategorized transaction, to review in Cash flow. */
export interface AssistantProposal {
  kind: 'category'
  transaction_id: number
  category_id: number
  category: string
  payee: string
  date: string
  amount: string
  currency: Currency
  month: string
  month_spent: string
  month_spent_after: string
}

export interface AssistantMessage {
  id: number
  role: 'user' | 'assistant'
  content: string
  tools: AssistantToolUse[]
  proposals: AssistantProposal[]
  created_at: string
}

export interface AssistantConversation {
  id: number
  title: string
  question_count: number
  created_at: string
  updated_at: string
}

export interface AssistantConversationDetail extends AssistantConversation {
  messages: AssistantMessage[]
}

export interface AssistantActivity {
  id: number
  kind: 'test' | 'chat' | 'category_suggestions' | 'payee_suggestions' | 'monthly_recap'
  provider: AssistantProvider
  model: string
  tools: string[]
  ok: boolean
  error: string | null
  created_at: string
}

export interface AssistantCategorySuggestion {
  transaction_id: number
  category_id: number
  /** Text for a "label contains" rule; null when none is suggested. */
  rule_contains: string | null
}

export interface AssistantPayeeSuggestion {
  payee_id: number
  current_name: string
  name: string
}

export interface AssistantRecap {
  month: string
  text: string
  figures: Record<string, unknown>
  created_at: string
}

export type AssistantProposalKind = 'category' | 'rule' | 'payee_name'

/** GET /insights — contributions vs performance across investment accounts, and each tax wrapper
 * against its deposit ceiling. */
export interface InvestmentInsight {
  account_id: number
  account_name: string
  account_type: AccountType
  currency: Currency
  value: string | null
  /** Contributions linked to the account; null when none are linked yet. */
  paid_in: string | null
  market: string | null
}

export interface InvestmentsInsight {
  currency: Currency
  value: string
  paid_in: string
  market: string
  counted: number
  unconverted: number[]
  accounts: InvestmentInsight[]
  /** null when no account has operations. */
  operations: OperationsSummary | null
}

export interface CeilingInsight {
  account_id: number
  account_name: string
  account_type: AccountType
  savings_kind: SavingsKind | null
  ceiling: string
  /** Deposits counted against the ceiling. */
  used: string
  left: string
  ratio: string
  basis: 'contributions' | 'balance_less_interest'
  balance: string | null
  opened_at: string | null
  five_years: string | null
}

export type WrapperKey = 'livret_a' | 'ldds' | 'lep' | 'pea' | 'life_insurance' | 'per'

export interface WrapperInsight {
  key: WrapperKey
  /** opened: an account of its kind has money on it; empty: you have one at zero; missing: none. */
  status: 'opened' | 'empty' | 'missing'
  /** Deposit ceiling; null for assurance-vie (none) and the PER (income-based). */
  ceiling: string | null
  income_tested: boolean
  /** For an income-tested wrapper, what you said; null otherwise. */
  eligible: boolean | null
  hidden: boolean
}

export interface WrappersInsight {
  items: WrapperInsight[]
  per: { income_share: string; floor: string; cap: string; year: number }
}

/** The net worth projection's saved choices; null means the default. */
export interface ProjectionChoices {
  target: string | null
  /** Saved each month; null: the Cash flow average. */
  saving: string | null
  /** Yearly return, "0.03" is 3%; null: default_rate. */
  rate: string | null
}

export interface ProjectionInsight extends ProjectionChoices {
  default_rate: string
}

/** What the accounts with a broker history received and paid since their first operation, in the
 * reference currency. Informational: it doesn't add up to the market effect. */
export interface OperationsSummary {
  since: string
  /** Dividends and interest. */
  income: string
  realized_gains: string
  /** Fees, as a positive amount. */
  fees: string
  accounts: number[]
  unconverted: number[]
}

export interface Insights {
  investments: InvestmentsInsight
  /** Null in household scope: ceilings are per person. */
  ceilings: CeilingInsight[] | null
  /** Null in household scope: tax wrappers are per person. */
  wrappers: WrappersInsight | null
  projection: ProjectionInsight
  /** The practice checks that apply, warnings first: the items Insights adds to Pulse, with the
   * stale valuations (Accounts) and overspent envelopes (Envelopes) of the apps you show. */
  checks: PulseItem[]
}

export type BenchmarkIndex = 'cac40' | 'sp500' | 'msci_world'

/** What Insights compares investments with (GET/PUT /insights/benchmark). */
export interface BenchmarkChoice {
  kind: 'index' | 'symbol' | 'rate'
  index: BenchmarkIndex | null
  symbol: string | null
  /** For a rate: "0.05" is 5% a year. */
  rate: string | null
}

export interface BenchmarkPoint {
  date: string
  value: string
  paid_in: string
  /** The same money on the same days in the benchmark; null when its prices are unavailable. */
  benchmark: string | null
}

export interface BenchmarkComparison {
  choice: BenchmarkChoice
  label: string
  symbol: string | null
  currency: Currency
  account_id: number | null
  accounts: { account_id: number; account_name: string; account_type: AccountType }[]
  since: string | null
  /** True: yearly rates (XIRR). False: under a year of history, total returns. */
  yearly: boolean
  yours: string | null
  benchmark_return: string | null
  gap: string | null
  value: string
  /** Contributions, plus any opening value. */
  paid_in: string
  /** In paid_in: what the accounts were worth before their first linked contribution. */
  opening: string
  benchmark_value: string | null
  available: boolean
  points: BenchmarkPoint[]
}

/** GET/PUT /notifications/settings (#178). Every notification is off until switched on. */
export interface NotificationSettings {
  weekly_summary_enabled: boolean
  /** 0 = Monday … 6 = Sunday */
  weekly_summary_day: number
  /** 0–23, in the server's time zone */
  weekly_summary_hour: number
  weekly_summary_scope: 'mine' | 'household'
  envelope_overspent_enabled: boolean
  stale_valuation_enabled: boolean
  stale_valuation_days: 30 | 60 | 90
  /** Read-only: the channels that can reach you now. Empty: nothing is sent yet, but the choices are kept. */
  channels: string[]
  /** Read-only: whether the server can send e-mail (its admin configured SMTP). */
  email_available: boolean
  /** Read-only here (set through /notifications/email): your address, confirmed or not. */
  email: string | null
  /** Read-only: nothing is e-mailed until the address is confirmed with its code. */
  email_confirmed: boolean
  email_language: 'en' | 'fr'
}

/** PUT /notifications/email: false when only a confirmed address's language changed. */
export interface EmailSaved {
  code_sent: boolean
}

/** GET /notifications/outbox (#178): a desktop notification to show. Its params never hold an amount. */
export interface OutboxItem {
  id: number
  kind: 'weekly_summary' | 'envelope_overspent' | 'stale_valuation' | 'test' | string
  params: Record<string, string | number | null>
  created_at: string
}
