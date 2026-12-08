import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { api } from '../src/api/client'
import { useCashflowStore } from '../src/stores/cashflow'
import {
  columnRole,
  columnTitles,
  completeLayout,
  emptyDraft,
  initialDraft,
  missingChoices,
  withColumnRole,
  firstRejection,
} from '../src/lib/csvLayout'
import type { CsvLayout, FileInspection } from '../src/api/types'

vi.mock('../src/api/client', () => ({
  api: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), delete: vi.fn(), postForm: vi.fn() },
}))

const mockedApi = vi.mocked(api)

const FR_LAYOUT: CsvLayout = {
  delimiter: ';',
  decimal_mark: ',',
  date_format: 'dd/mm/yyyy',
  skip_rows: 3,
  has_header: true,
  date_column: 0,
  label_columns: [1],
  amount_column: null,
  debit_column: 2,
  credit_column: 3,
  balance_column: 4,
}

function inspection(overrides: Partial<FileInspection> = {}): FileInspection {
  return {
    format: 'csv',
    rows: [],
    column_count: 5,
    detected: { ...emptyDraft(), delimiter: ',', date_column: 0 },
    saved_layout: null,
    saved_layout_fits: false,
    ...overrides,
  }
}

beforeEach(() => {
  vi.clearAllMocks()
  setActivePinia(createPinia())
})

describe('initialDraft', () => {
  it('starts from the saved layout when it fits the file', () => {
    expect(initialDraft(inspection({ saved_layout: FR_LAYOUT, saved_layout_fits: true }))).toEqual(FR_LAYOUT)
  })

  it("falls back to Croesus's guess when the saved layout doesn't fit, or there is none", () => {
    const draft = initialDraft(inspection({ saved_layout: FR_LAYOUT, saved_layout_fits: false }))
    expect(draft.delimiter).toBe(',')
    expect(draft.debit_column).toBeNull()
  })
})

describe('column roles', () => {
  it('reads each column role from the layout', () => {
    expect([0, 1, 2, 3, 4, 5].map((c) => columnRole(FR_LAYOUT, c))).toEqual([
      'date',
      'label',
      'debit',
      'credit',
      'balance',
      'ignore',
    ])
  })

  it('moves a single role from one column to another', () => {
    const next = withColumnRole(FR_LAYOUT, 4, 'date')
    expect(next.date_column).toBe(4)
    expect(next.balance_column).toBeNull()
    expect(columnRole(next, 0)).toBe('ignore')
  })

  it('lets labels span several columns', () => {
    const next = withColumnRole(FR_LAYOUT, 5, 'label')
    expect(next.label_columns).toEqual([1, 5])
    expect(withColumnRole(next, 1, 'ignore').label_columns).toEqual([5])
  })

  it('keeps a signed amount and a debit/credit pair exclusive', () => {
    const signed = withColumnRole(FR_LAYOUT, 5, 'amount')
    expect([signed.amount_column, signed.debit_column, signed.credit_column]).toEqual([5, null, null])

    const split = withColumnRole(signed, 2, 'debit')
    expect([split.amount_column, split.debit_column]).toEqual([null, 2])
  })
})

describe('completeness', () => {
  it('lists what is still missing', () => {
    expect(missingChoices(emptyDraft())).toEqual([
      'csv.missingDelimiter',
      'csv.missingDecimalMark',
      'csv.missingDateFormat',
      'csv.missingDate',
      'csv.missingLabel',
      'csv.missingAmount',
    ])
    expect(missingChoices({ ...FR_LAYOUT, credit_column: null })).toEqual(['csv.missingDebitCredit'])
  })

  it('only gives a layout once everything is chosen', () => {
    expect(completeLayout(FR_LAYOUT)).toEqual(FR_LAYOUT)
    expect(completeLayout({ ...FR_LAYOUT, label_columns: [] })).toBeNull()
  })
})

describe('columnTitles', () => {
  const rows = [['Compte courant', 'FR76'], [], [], ['Date', 'Libellé', ' Débit ']]

  it("uses the file's header row, after the skipped lines", () => {
    expect(columnTitles(rows, FR_LAYOUT, 4)).toEqual(['Date', 'Libellé', 'Débit', 'D'])
  })

  it('numbers columns when there is no header', () => {
    expect(columnTitles(rows, { ...FR_LAYOUT, has_header: false }, 2)).toEqual(['A', 'B'])
  })
})

describe('useCashflowStore CSV calls', () => {
  it('inspects a file, optionally re-split with another separator', async () => {
    const store = useCashflowStore()
    const file = new File(['a;b'], 'bank.csv')
    mockedApi.postForm.mockResolvedValue(inspection())

    await store.inspectImport(3, file, ',')

    const [path, form] = mockedApi.postForm.mock.calls[0]
    expect(path).toBe('/cashflow/imports/inspect')
    expect((form as FormData).get('delimiter')).toBe(',')
  })

  it('sends the layout as JSON with the preview, and nothing for OFX', async () => {
    const store = useCashflowStore()
    const file = new File(['x'], 'bank.csv')
    mockedApi.postForm.mockResolvedValue({})

    await store.previewImport(3, file, FR_LAYOUT)
    await store.previewImport(3, new File(['x'], 'bank.ofx'))

    const csvForm = mockedApi.postForm.mock.calls[0][1] as FormData
    const ofxForm = mockedApi.postForm.mock.calls[1][1] as FormData
    expect(JSON.parse(csvForm.get('csv_layout') as string)).toEqual(FR_LAYOUT)
    expect(ofxForm.has('csv_layout')).toBe(false)
  })
})

describe('step 2 rejections', () => {
  it("names the first row the settings can't read", () => {
    const rows = [
      { status: 'new', reason: null },
      { status: 'rejected', reason: "Line 2: '10.000000' isn't an amount with ',' as decimal mark" },
      { status: 'rejected', reason: 'Line 3: empty amount' },
    ]
    expect(firstRejection(rows)).toBe("Line 2: '10.000000' isn't an amount with ',' as decimal mark")
    expect(firstRejection([{ status: 'new', reason: null }])).toBeNull()
  })
})
