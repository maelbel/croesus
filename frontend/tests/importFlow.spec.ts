import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { useCashflowStore } from '../src/stores/cashflow'
import { useImportFlowStore } from '../src/stores/importFlow'
import { useValuationsStore } from '../src/stores/valuations'
import { useAssistantStore } from '../src/stores/assistant'
import { dayBefore, fileSize, rowCategory, stepBar, visibleRows } from '../src/lib/importFlow'
import en from '../src/locales/en'
import fr from '../src/locales/fr'
import type { BankImport, FileInspection, ImportPreview, ImportPreviewRow } from '../src/api/types'

// The import flow (#121): steps, what the review says about each row, and the file kept only in memory.

vi.mock('../src/api/client', () => ({
  api: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), put: vi.fn(), delete: vi.fn(), postForm: vi.fn() },
}))

beforeEach(() => {
  vi.clearAllMocks()
  setActivePinia(createPinia())
})

function row(patch: Partial<ImportPreviewRow> = {}): ImportPreviewRow {
  return {
    status: 'new',
    date: '2026-10-31',
    amount: '-18.90',
    label: 'CB BURGER LAB',
    reason: null,
    category_id: null,
    category_by_rule: false,
    transfer_account_id: null,
    contribution_account_id: null,
    repayment_liability_id: null,
    recurring: false,
    ...patch,
  }
}

function preview(patch: Partial<ImportPreview> = {}): ImportPreview {
  return {
    format: 'ofx2',
    currency: 'EUR',
    new_count: 1,
    duplicate_count: 0,
    rejected_count: 0,
    rows: [row()],
    reconciliation: { status: 'no_file_balance', file_balance: null, file_balance_date: null, ledger_balance: null, difference: null, import_id: null, has_anchor: false },
    date_from: '2026-10-01',
    date_to: '2026-10-31',
    sorted_by_rules: 0,
    left_to_categorize: 1,
    ...patch,
  }
}

const OFX: FileInspection = { format: 'ofx', rows: [], column_count: 0, detected: null, saved_layout: null, saved_layout_fits: false }
const CSV: FileInspection = {
  format: 'csv',
  rows: [['Date', 'Libellé', 'Montant']],
  column_count: 3,
  detected: {
    delimiter: ';',
    decimal_mark: ',',
    date_format: 'dd/mm/yyyy',
    skip_rows: 0,
    has_header: true,
    date_column: 0,
    label_columns: [1],
    amount_column: 2,
    debit_column: null,
    credit_column: null,
    balance_column: null,
  },
  saved_layout: null,
  saved_layout_fits: false,
}

const file = () => new File(['x'], 'releve.ofx')

describe('the step bar', () => {
  it('ticks the steps done and outlines the current one', () => {
    expect(stepBar('columns', 'csv').map((s) => s.state)).toEqual(['done', 'current', 'todo', 'todo'])
  })

  it('shows Columns as not needed for an OFX file once past the file', () => {
    const steps = stepBar('review', 'ofx')
    expect(steps.map((s) => [s.state, s.notNeeded])).toEqual([
      ['done', false],
      ['done', true],
      ['current', false],
      ['todo', false],
    ])
    expect(stepBar('file', null)[1].notNeeded).toBe(false)
  })
})

describe('a row in the review', () => {
  it('reads a transfer, a repayment or a contribution in place of a category', () => {
    expect(rowCategory(row({ transfer_account_id: 4, category_id: 9 }))).toEqual({ kind: 'transfer', id: 4, via: 'paired' })
    expect(rowCategory(row({ repayment_liability_id: 2 }))).toEqual({ kind: 'repayment', id: 2, via: 'linked' })
    expect(rowCategory(row({ contribution_account_id: 7 }))).toEqual({ kind: 'contribution', id: 7, via: 'linked' })
  })

  it('says where a category comes from', () => {
    expect(rowCategory(row({ category_id: 3, category_by_rule: true }))).toEqual({ kind: 'category', id: 3, via: 'rule' })
    expect(rowCategory(row({ category_id: 3, recurring: true }))).toEqual({ kind: 'category', id: 3, via: 'recurring' })
    expect(rowCategory(row({ category_id: 3 }))).toEqual({ kind: 'category', id: 3, via: null })
    expect(rowCategory(row())).toEqual({ kind: 'none', via: null })
  })

  it('lists already-imported rows only when asked', () => {
    const rows = [row(), row({ status: 'duplicate' }), row({ status: 'rejected', label: null, reason: 'Line 4: no date' })]
    expect(visibleRows(rows, false).map((r) => r.status)).toEqual(['new', 'rejected'])
    expect(visibleRows(rows, true)).toHaveLength(3)
  })

  it('formats the file size and the day before the file', () => {
    expect([fileSize(300), fileSize(18 * 1024), fileSize(1.25 * 1024 * 1024)]).toEqual(['1 KB', '18 KB', '1.3 MB'])
    expect([dayBefore('2026-10-01'), dayBefore('2026-03-01')]).toEqual(['2026-09-30', '2026-02-28'])
  })
})

describe('the flow', () => {
  it('takes an OFX file straight to a review of what saving does', async () => {
    const cashflow = useCashflowStore()
    vi.spyOn(cashflow, 'inspectImport').mockResolvedValue(OFX)
    const previewImport = vi.spyOn(cashflow, 'previewImport').mockResolvedValue(preview())
    const flow = useImportFlowStore()
    const chosen = file()

    flow.start(chosen, 3)
    await flow.read()

    expect(flow.step).toBe('review')
    expect(previewImport).toHaveBeenCalledWith(3, chosen, null, true)
    expect(flow.review?.new_count).toBe(1)
  })

  it('takes a CSV file to its columns first, starting from what Croesus detected', async () => {
    const cashflow = useCashflowStore()
    vi.spyOn(cashflow, 'inspectImport').mockResolvedValue(CSV)
    const previewImport = vi.spyOn(cashflow, 'previewImport').mockResolvedValue(preview())
    const flow = useImportFlowStore()

    flow.start(file(), 3)
    await flow.read()

    expect(flow.step).toBe('columns')
    expect(flow.draft?.amount_column).toBe(2)
    // The live check doesn't rehearse the save.
    expect(previewImport).toHaveBeenCalledWith(3, expect.any(File), expect.objectContaining({ amount_column: 2 }))
  })

  it('saves with the layout, unless asked not to remember it', async () => {
    const cashflow = useCashflowStore()
    vi.spyOn(cashflow, 'inspectImport').mockResolvedValue(CSV)
    vi.spyOn(cashflow, 'previewImport').mockResolvedValue(preview())
    const commit = vi.spyOn(cashflow, 'commitImport').mockResolvedValue({ new_count: 0 } as BankImport)
    const flow = useImportFlowStore()
    flow.start(file(), 3)
    await flow.read()
    await flow.loadReview()

    flow.rememberLayout = false
    await flow.save()

    expect(commit).toHaveBeenCalledWith(3, expect.any(File), expect.objectContaining({ amount_column: 2 }), false)
    expect(flow.step).toBe('saved')
    expect(flow.file).toBeNull()
  })

  it("saves the file's balance as the starting one when the account has none", async () => {
    const cashflow = useCashflowStore()
    vi.spyOn(cashflow, 'inspectImport').mockResolvedValue(OFX)
    vi.spyOn(cashflow, 'previewImport').mockResolvedValue(
      preview({
        reconciliation: { status: 'no_anchor', file_balance: '1519.22', file_balance_date: '2026-10-31', ledger_balance: null, difference: null, import_id: null, has_anchor: false },
      }),
    )
    vi.spyOn(cashflow, 'commitImport').mockResolvedValue({ new_count: 2 } as BankImport)
    vi.spyOn(cashflow, 'refreshAfterLedgerChange').mockResolvedValue()
    const create = vi.spyOn(useValuationsStore(), 'create').mockResolvedValue({} as never)
    const afterImport = vi.spyOn(useAssistantStore(), 'afterImport').mockResolvedValue()
    const flow = useImportFlowStore()
    flow.start(file(), 3)
    await flow.read()

    await flow.save()

    expect(create).toHaveBeenCalledWith({ account_id: 3, date: '2026-10-31', value: '1519.22', note: null })
    expect(afterImport).toHaveBeenCalled()
  })

  it('keeps only the latest answer, and forgets the file when left', async () => {
    const cashflow = useCashflowStore()
    vi.spyOn(cashflow, 'inspectImport').mockResolvedValue(OFX)
    let answerLate: (value: ImportPreview) => void = () => undefined
    vi.spyOn(cashflow, 'previewImport')
      .mockImplementationOnce(() => new Promise((resolve) => (answerLate = resolve)))
      .mockResolvedValueOnce(preview({ new_count: 5 }))
    const flow = useImportFlowStore()
    flow.start(file(), 3)

    const reading = flow.read()
    await vi.waitFor(() => expect(cashflow.previewImport).toHaveBeenCalledOnce())
    await flow.loadReview()
    answerLate(preview({ new_count: 1 }))
    await reading
    expect(flow.review?.new_count).toBe(5)

    flow.reset()
    expect([flow.file, flow.review, flow.step]).toEqual([null, null, 'file'])
  })
})

describe('locales', () => {
  it('has every import flow text in EN and FR', () => {
    expect(Object.keys(fr.importFlow).sort()).toEqual(Object.keys(en.importFlow).sort())
    expect(Object.keys(fr.csv).sort()).toEqual(Object.keys(en.csv).sort())
    expect(Object.keys(fr.cashflow).sort()).toEqual(Object.keys(en.cashflow).sort())
  })
})
