import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { api } from '../src/api/client'
import type { ValuationAccountChoice, ValuationFileInspection, ValuationImportPreview, ValueChange } from '../src/api/types'
import { hasExtension, isImportFile, isWorkbook, SPREADSHEET_EXTENSIONS } from '../src/lib/imports'
import {
  ACCOUNT_COLUMNS,
  completeValuationLayout,
  emptyValuationDraft,
  groupByAccount,
  initialValuationDraft,
  mappingFor,
  missingValuationChoices,
  normalizeName,
  ROWS_COLUMNS,
  suggestAccount,
  wasRounded,
  withShape,
  withSuggestions,
  type ValuationDraft,
} from '../src/lib/valuationImport'
import { useValuationImportStore } from '../src/stores/valuationImport'

// Valuation history from a spreadsheet (#174): reading its columns in either shape, mapping the
// names it has to your accounts, grouping the review, and what the store sends.

vi.mock('../src/api/client', () => ({
  api: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), put: vi.fn(), delete: vi.fn(), postForm: vi.fn() },
}))
const mockedApi = vi.mocked(api)

beforeEach(() => {
  setActivePinia(createPinia())
  vi.clearAllMocks()
  mockedApi.get.mockResolvedValue([])
  mockedApi.delete.mockResolvedValue(undefined)
})

const SAVINGS: ValuationAccountChoice = { id: 1, name: 'Livret Épargne', type: 'regulated_savings', currency: 'EUR' }
const BROKERAGE: ValuationAccountChoice = { id: 2, name: 'Brokerage', type: 'brokerage', currency: 'EUR' }
const ACCOUNTS = [BROKERAGE, SAVINGS]

function draft(changes: Partial<ValuationDraft> = {}): ValuationDraft {
  return { ...emptyValuationDraft(), ...changes }
}

function inspection(changes: Partial<ValuationFileInspection> = {}): ValuationFileInspection {
  return {
    format: 'csv',
    sheets: [],
    sheet: null,
    rows: [['Date', 'Account', 'Value']],
    column_count: 3,
    detected: { ...emptyValuationDraft(), shape: 'rows', delimiter: ';', decimal_mark: ',', date_format: 'dd/mm/yyyy', date_column: 0, account_column: 1, value_column: 2 },
    saved_layout: null,
    saved_layout_fits: false,
    accounts: ACCOUNTS,
    ...changes,
  }
}

function change(accountId: number, date: string, status: ValueChange['status'], value = '10.00', fileValue = value): ValueChange {
  return { status, account_id: accountId, date, value, file_value: fileValue, previous_value: null, replaces_computed: null }
}

describe('files', () => {
  it('takes CSV and XLSX for a spreadsheet, while the other imports still refuse XLSX', () => {
    expect(['a.csv', 'b.XLSX', 'c.txt'].every((name) => hasExtension(name, SPREADSHEET_EXTENSIONS))).toBe(true)
    expect(hasExtension('d.ofx', SPREADSHEET_EXTENSIONS)).toBe(false)
    expect(isImportFile('b.xlsx')).toBe(false)
    expect([isWorkbook('Values.XLSX'), isWorkbook('values.csv')]).toEqual([true, false])
  })
})

describe('the layout', () => {
  it('starts from the guess, keeping the saved account mapping, or from the saved layout when it fits', () => {
    const saved = { ...completeValuationLayout(draft({ ...inspection().detected }), 'csv')!, accounts: { Savings: 1 }, delimiter: ',' as const }
    expect(initialValuationDraft(inspection({ saved_layout: saved }))).toMatchObject({ delimiter: ';', accounts: { Savings: 1 } })
    expect(initialValuationDraft(inspection({ saved_layout: saved, saved_layout_fits: true }))).toMatchObject({ delimiter: ',' })
    expect(initialValuationDraft(inspection({ format: 'xlsx', sheet: 'History' })).sheet).toBe('History')
  })

  it('gives each column one role, and each role one column, one row per value', () => {
    let next = ROWS_COLUMNS.withRole(draft(), 0, 'date')
    next = ROWS_COLUMNS.withRole(next, 1, 'account')
    next = ROWS_COLUMNS.withRole(next, 2, 'date')
    expect([next.date_column, next.account_column]).toEqual([2, 1])
    expect([0, 1, 2].map((column) => ROWS_COLUMNS.roleOf(next, column))).toEqual(['ignore', 'account', 'date'])
    expect(ROWS_COLUMNS.roleOf(ROWS_COLUMNS.withRole(next, 1, 'ignore'), 1)).toBe('ignore')
  })

  it('makes every column but the date an account’s values, one column per account', () => {
    const next = ACCOUNT_COLUMNS.withRole(draft({ date_column: 3 }), 0, 'date')
    expect([0, 1, 3].map((column) => ACCOUNT_COLUMNS.roleOf(next, column))).toEqual(['date', 'accountValues', 'accountValues'])
    expect(ACCOUNT_COLUMNS.withRole(next, 0, 'accountValues').date_column).toBeNull()
  })

  it('drops the other shape’s columns, and needs a header for one column per account', () => {
    const rows = draft({ shape: 'rows', date_column: 0, account_column: 1, value_column: 2, currency_column: 3, has_header: false })
    expect(withShape(rows, 'columns')).toMatchObject({ date_column: 0, account_column: null, value_column: null, currency_column: null, has_header: true })
  })

  it('needs the separator and date format for CSV only', () => {
    const columns = draft({ shape: 'columns', date_column: 0 })
    expect(missingValuationChoices(columns, 'csv')).toEqual(['csv.missingDelimiter', 'csv.missingDecimalMark', 'csv.missingDateFormat'])
    expect(missingValuationChoices(columns, 'xlsx')).toEqual([])
    expect(missingValuationChoices(draft({ shape: 'rows', date_column: 0 }), 'xlsx')).toEqual([
      'valuationImport.missingAccount',
      'valuationImport.missingValue',
    ])
    expect(missingValuationChoices(draft(), 'xlsx')).toEqual(['valuationImport.missingShape', 'csv.missingDate'])
  })

  it('completes the layout once nothing is missing, with a comma decimal mark by default', () => {
    expect(completeValuationLayout(draft({ shape: 'columns' }), 'xlsx')).toBeNull()
    expect(completeValuationLayout(draft({ shape: 'columns', date_column: 0 }), 'xlsx')).toMatchObject({ shape: 'columns', date_column: 0, decimal_mark: ',' })
  })
})

describe('accounts in the file', () => {
  it('compares names without case, accents or extra spaces', () => {
    expect(normalizeName('  Livret   ÉPARGNE ')).toBe('livret epargne')
  })

  it('suggests your account of the same name, only when exactly one is', () => {
    expect(suggestAccount('livret epargne', ACCOUNTS)).toBe(1)
    expect(suggestAccount('Pension', ACCOUNTS)).toBeNull()
    expect(suggestAccount('Brokerage', [...ACCOUNTS, { ...BROKERAGE, id: 3 }])).toBeNull()
  })

  it('adds suggestions without overriding a choice, and leaves the rest for you', () => {
    const mapping = withSuggestions({ Brokerage: null }, ['Brokerage', 'Livret épargne', 'Pension'], ACCOUNTS)
    expect(mapping).toEqual({ Brokerage: null, 'Livret épargne': 1 })
  })

  it('sends only the names this file has', () => {
    expect(mappingFor({ Old: 2, Savings: 1, Skipped: null }, ['Savings', 'Skipped', 'New'])).toEqual({ Savings: 1, Skipped: null })
  })
})

describe('the review', () => {
  it('groups values by account in your accounts’ order, by date, counting what saving writes', () => {
    const groups = groupByAccount(
      [change(1, '2026-02-28', 'changed'), change(2, '2026-01-31', 'unchanged'), change(1, '2026-01-31', 'added'), change(1, '2026-03-31', 'skipped')],
      ACCOUNTS,
    )
    expect(groups.map((group) => [group.accountId, group.writes])).toEqual([[2, 0], [1, 2]])
    expect(groups[1].values.map((value) => value.date)).toEqual(['2026-01-31', '2026-02-28', '2026-03-31'])
  })

  it('tells a value rounded to the cent', () => {
    expect(wasRounded(change(1, '2026-01-31', 'added', '1100.00', '1100.004'))).toBe(true)
    expect(wasRounded(change(1, '2026-01-31', 'added', '1100.00', '1100'))).toBe(false)
  })
})

describe('the store', () => {
  const preview = (labels: string[], changes: Partial<ValuationImportPreview> = {}): ValuationImportPreview => ({
    format: 'csv',
    sheet: null,
    labels,
    unmapped: [],
    added_count: 1,
    changed_count: 0,
    unchanged_count: 0,
    skipped_count: 0,
    rejected_count: 0,
    values: [],
    rejected: [],
    ...changes,
  })

  function sent(call: number): Record<string, string> {
    const body = mockedApi.postForm.mock.calls[call][1] as FormData
    return Object.fromEntries([...body.entries()].filter(([key]) => key !== 'file').map(([key, value]) => [key, String(value)]))
  }

  it('reads the file, then suggests accounts for the names the check finds', async () => {
    const flow = useValuationImportStore()
    mockedApi.postForm.mockResolvedValueOnce(inspection()).mockResolvedValueOnce(preview(['Brokerage', 'Pension']))
    flow.start(new File(['x'], 'values.csv'))
    await flow.read()
    expect(flow.step).toBe('columns')
    expect(mockedApi.postForm.mock.calls.map(([path]) => path)).toEqual(['/valuation-imports/inspect', '/valuation-imports/preview'])
    expect(flow.draft?.accounts).toEqual({ Brokerage: 2 })
  })

  it('saves with only this file’s names, the update switch and the remember choice', async () => {
    const flow = useValuationImportStore()
    mockedApi.postForm.mockResolvedValueOnce(inspection()).mockResolvedValueOnce(preview([]))
    flow.start(new File(['x'], 'values.csv'))
    await flow.read()
    flow.mapAccount('Old', 1)
    flow.mapAccount('Savings', 1)
    flow.mapAccount('Pension', null)
    flow.updateExisting = false
    flow.rememberLayout = false
    mockedApi.postForm.mockResolvedValueOnce(preview(['Savings', 'Pension']))
    await flow.loadReview()
    mockedApi.postForm.mockResolvedValueOnce({ id: 9, account_ids: [1], can_undo: true, undone_at: null })
    await flow.save()

    const body = sent(3)
    expect(mockedApi.postForm.mock.calls[3][0]).toBe('/valuation-imports')
    expect(JSON.parse(body.layout).accounts).toEqual({ Savings: 1, Pension: null })
    expect([body.update_existing, body.remember_layout]).toEqual(['false', 'false'])
    expect([flow.step, flow.file, flow.saved?.id]).toEqual(['saved', null, 9])
  })

  it('reads another sheet again, keeping the account mapping', async () => {
    const flow = useValuationImportStore()
    mockedApi.postForm.mockResolvedValueOnce(inspection({ format: 'xlsx', sheets: ['A', 'B'], sheet: 'A' })).mockResolvedValueOnce(preview([]))
    flow.start(new File(['x'], 'values.xlsx'))
    await flow.read()
    flow.mapAccount('Savings', 1)
    mockedApi.postForm.mockResolvedValueOnce(inspection({ format: 'xlsx', sheets: ['A', 'B'], sheet: 'B' }))
    await flow.reinspect({ sheet: 'B' })
    expect(sent(2)).toEqual({ sheet: 'B' })
    expect([flow.draft?.sheet, flow.draft?.accounts]).toEqual(['B', { Savings: 1 }])
  })

  it('undoes an import and marks the saved one as undone', async () => {
    const flow = useValuationImportStore()
    const record = { id: 4, account_ids: [1, 2], can_undo: true, undone_at: null } as never
    flow.saved = record
    await flow.undo(record)
    expect(mockedApi.delete).toHaveBeenCalledWith('/valuation-imports/4')
    expect(flow.saved?.can_undo).toBe(false)
    expect(mockedApi.get).toHaveBeenCalledWith('/valuation-imports')
  })
})
