import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { api } from '../src/api/client'
import { useCashflowStore } from '../src/stores/cashflow'
import { columnLetter } from '../src/lib/csvLayout'
import { editableColumnCount, formatLabel, importCheck, isImportFile, layoutSummary } from '../src/lib/imports'
import en from '../src/locales/en'
import fr from '../src/locales/fr'
import type { BankImport, CsvLayout } from '../src/api/types'

// The Imports tab (#120): the history's Check column, the drop zone's file types, saved CSV layouts.

vi.mock('../src/api/client', () => ({
  api: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), put: vi.fn(), delete: vi.fn(), postForm: vi.fn() },
}))

const mockedApi = vi.mocked(api)

beforeEach(() => {
  vi.clearAllMocks()
  setActivePinia(createPinia())
})

function bankImport(patch: Partial<BankImport> = {}): BankImport {
  return {
    id: 1,
    account_id: 1,
    file_name: 'releve-octobre-2026.ofx',
    format: 'ofx2',
    new_count: 47,
    duplicate_count: 12,
    rejected_count: 0,
    balance: '1519.22',
    balance_date: '2026-10-31',
    imported_at: '2026-11-02T09:00:00',
    can_undo: true,
    check_status: 'matched',
    check_difference: '0.00',
    undone_at: null,
    removed_count: null,
    ...patch,
  }
}

const FR_LAYOUT: CsvLayout = {
  delimiter: ';',
  decimal_mark: ',',
  date_format: 'dd/mm/yyyy',
  skip_rows: 0,
  has_header: true,
  date_column: 0,
  label_columns: [1],
  amount_column: null,
  debit_column: 2,
  credit_column: 3,
  balance_column: 4,
}

describe('the Check column', () => {
  it('says the balance matches', () => {
    expect(importCheck(bankImport())).toEqual({ key: 'imports.checkMatches', params: {}, tone: 'ok' })
  })

  it('gives how far off the balance is, unsigned, before anything else', () => {
    const check = importCheck(bankImport({ check_status: 'mismatch', check_difference: '-21.50', rejected_count: 2 }))
    expect(check).toEqual({ key: 'imports.checkOff', params: { amount: 21.5 }, tone: 'warn' })
  })

  it('counts rejected rows when the balance is fine', () => {
    expect(importCheck(bankImport({ rejected_count: 1 }))).toEqual({
      key: 'imports.checkRejected',
      params: { count: 1 },
      count: 1,
      tone: 'warn',
    })
  })

  it('says why there was nothing to check', () => {
    expect(importCheck(bankImport({ check_status: 'no_anchor' })).key).toBe('imports.checkNoAnchor')
    expect(importCheck(bankImport({ check_status: 'no_file_balance' })).key).toBe('imports.checkNoFileBalance')
  })

  it('shows nothing for an import from before checks were kept, or an undone one', () => {
    expect(importCheck(bankImport({ check_status: null, check_difference: null })).key).toBe('imports.checkNone')
    expect(importCheck(bankImport({ undone_at: '2026-11-03T10:00:00', check_status: 'mismatch', check_difference: '5' })).key).toBe(
      'imports.checkNone',
    )
  })
})

describe('files and formats', () => {
  it('accepts bank exports only, whatever the case', () => {
    expect(['a.ofx', 'B.QFX', 'c.csv', 'd.txt'].every(isImportFile)).toBe(true)
    expect(['e.pdf', 'f.xlsx', 'ofx'].some(isImportFile)).toBe(false)
  })

  it('names the format as the history shows it', () => {
    expect([formatLabel('ofx1'), formatLabel('ofx2'), formatLabel('csv')]).toEqual(['OFX 1', 'OFX 2', 'CSV'])
  })
})

describe('saved CSV layouts', () => {
  it('summarizes a layout as the panel words it', () => {
    expect(layoutSummary(FR_LAYOUT)).toEqual({
      delimiter: ';',
      decimalMark: ',',
      dateFormat: 'dd/mm/yyyy',
      amountKey: 'imports.layoutDebitCredit',
      skippedLines: 0,
      hasHeader: true,
    })
    const signed = { ...FR_LAYOUT, delimiter: '\t' as const, amount_column: 2, debit_column: null, credit_column: null }
    expect(layoutSummary(signed)).toMatchObject({ delimiter: null, amountKey: 'imports.layoutSignedAmount' })
  })

  it('offers two columns past the last one a layout uses', () => {
    expect(editableColumnCount(FR_LAYOUT)).toBe(7)
    expect(editableColumnCount({ ...FR_LAYOUT, label_columns: [1, 8], balance_column: null })).toBe(11)
  })

  it('names columns by letter', () => {
    expect([0, 1, 25, 26, 27].map(columnLetter)).toEqual(['A', 'B', 'Z', 'AA', 'AB'])
  })

  it('saves an edited layout and reloads the list', async () => {
    const store = useCashflowStore()
    const saved = { account_id: 3, layout: FR_LAYOUT, updated_at: '2026-12-07T10:00:00' }
    mockedApi.put.mockResolvedValue(saved)
    mockedApi.get.mockResolvedValue([saved])

    await store.saveCsvLayout(3, FR_LAYOUT)

    expect(mockedApi.put).toHaveBeenCalledWith('/cashflow/csv-layouts/3', FR_LAYOUT)
    expect(mockedApi.get).toHaveBeenCalledWith('/cashflow/csv-layouts')
    expect(store.csvLayouts).toEqual([saved])
  })
})

describe('locales', () => {
  it('has every Imports text in EN and FR', () => {
    expect(Object.keys(fr.imports).sort()).toEqual(Object.keys(en.imports).sort())
    expect(Object.keys(fr.cashflow).sort()).toEqual(Object.keys(en.cashflow).sort())
  })
})
