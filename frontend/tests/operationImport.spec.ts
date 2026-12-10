import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { api } from '../src/api/client'
import { OPERATIONS_PAGE, useOperationImportStore } from '../src/stores/operationImport'
import {
  completeOperationLayout,
  emptyOperationDraft,
  initialOperationDraft,
  missingOperationChoices,
  OPERATION_COLUMNS,
  operationColumnRole,
  unmappedLabels,
  withGuessesConfirmed,
  withOperationColumnRole,
  withTypeLabel,
} from '../src/lib/operationImport'
import en from '../src/locales/en'
import fr from '../src/locales/fr'
import type {
  InvestmentOperation,
  OperationCsvLayoutDraft,
  OperationFileInspection,
  OperationImport,
  OperationImportPreview,
  TypeLabel,
} from '../src/api/types'

// Importing investment operations (#188 PR a): reading a history's columns and type labels, the
// flow, saving with the labels kept, undo, and the account's ledger a page at a time.

vi.mock('../src/api/client', () => ({
  api: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), put: vi.fn(), delete: vi.fn(), postForm: vi.fn() },
}))

const postForm = vi.mocked(api.postForm)
const get = vi.mocked(api.get)

beforeEach(() => {
  vi.clearAllMocks()
  setActivePinia(createPinia())
})

const DETECTED: OperationCsvLayoutDraft = {
  ...emptyOperationDraft(),
  delimiter: ';',
  decimal_mark: ',',
  date_format: 'dd/mm/yyyy',
  skip_rows: 1,
  date_column: 0,
  type_column: 1,
  name_column: 2,
  amount_column: 7,
}
const OFX: OperationFileInspection = { format: 'ofx', rows: [], column_count: 0, detected: null, saved_layout: null, saved_layout_fits: false }
const CSV: OperationFileInspection = { format: 'csv', rows: [['Date', 'Opération', 'Libellé']], column_count: 8, detected: DETECTED, saved_layout: null, saved_layout_fits: false }

const label = (patch: Partial<TypeLabel>): TypeLabel => ({ label: 'Achat comptant', count: 1, type: 'buy', guessed: true, ...patch })

function preview(patch: Partial<OperationImportPreview> = {}): OperationImportPreview {
  return {
    format: 'ofx2',
    currency: 'EUR',
    new_count: 2,
    duplicate_count: 0,
    rejected_count: 0,
    ignored_count: 0,
    rows: [],
    type_labels: [],
    date_from: '2026-01-05',
    date_to: '2026-06-10',
    ...patch,
  }
}

const record: OperationImport = {
  id: 4,
  account_id: 2,
  file_name: 'history.ofx',
  format: 'ofx2',
  new_count: 2,
  duplicate_count: 0,
  rejected_count: 0,
  imported_at: '2026-12-10T10:00:00',
  can_undo: true,
  undone_at: null,
  removed_count: null,
}

function operation(id: number): InvestmentOperation {
  return {
    id, date: '2026-03-20', type: 'dividend', asset_id: null, isin: 'FR0000120271', symbol: null, name: 'TotalEnergies SE',
    quantity: null, price: null, fees: '0.00', amount: '23.70', split_ratio: null, label: null, import_id: 4,
  }
}

function sent(call: number): Record<string, string> {
  const [, form] = postForm.mock.calls[call]
  return Object.fromEntries([...form.entries()].map(([key, value]) => [key, typeof value === 'string' ? value : (value as File).name]))
}

describe('the operations CSV layout', () => {
  it('gives each column one role, and forgets the labels when the type column moves', () => {
    let draft = withTypeLabel(DETECTED, 'Achat', 'buy')
    draft = withOperationColumnRole(draft, 4, 'quantity')
    expect([operationColumnRole(draft, 4), draft.type_labels]).toEqual(['quantity', { Achat: 'buy' }])
    draft = withOperationColumnRole(draft, 3, 'type')
    expect([draft.type_column, operationColumnRole(draft, 1), draft.type_labels]).toEqual([3, 'ignore', {}])
  })

  it('needs a date (and its format), a type and an amount', () => {
    expect(missingOperationChoices(emptyOperationDraft())).toEqual([
      'csv.missingDelimiter', 'csv.missingDecimalMark', 'csv.missingDateFormat', 'csv.missingDate',
      'operationImport.missingType', 'csv.missingAmount',
    ])
    expect(completeOperationLayout({ ...DETECTED, name_column: null })).not.toBeNull()
  })

  it("starts from the account's saved layout only while it fits, labels included", () => {
    const saved = { ...DETECTED, type_labels: { Coupon: 'dividend' } } as never
    expect(initialOperationDraft({ ...CSV, saved_layout: saved, saved_layout_fits: true }).type_labels).toEqual({ Coupon: 'dividend' })
    expect(initialOperationDraft({ ...CSV, saved_layout: saved, saved_layout_fits: false }).type_labels).toEqual({})
  })

  it("keeps Croesus's guesses as the layout's own mapping, without overriding a choice", () => {
    const draft = withTypeLabel(DETECTED, 'Coupon', 'interest')
    const confirmed = withGuessesConfirmed(draft, [
      label({ label: 'Coupon', type: 'dividend' }),
      label({ label: 'Achat comptant', type: 'buy' }),
      label({ label: 'Opération sur titres', type: null, guessed: false }),
    ])
    expect(confirmed.type_labels).toEqual({ Coupon: 'interest', 'Achat comptant': 'buy' })
  })

  it('lists the labels that still need a type', () => {
    expect(unmappedLabels([label({}), label({ label: 'Divers', type: null })]).map((l) => l.label)).toEqual(['Divers'])
  })

  it('maps columns with its own roles and hint', () => {
    expect(OPERATION_COLUMNS.labelKey('fees')).toBe('operationImport.role_fees')
    expect(OPERATION_COLUMNS.hintKey).toBe('operationImport.columnsHint')
    for (const role of OPERATION_COLUMNS.roles) expect(en.operationImport).toHaveProperty(`role_${role}`)
  })
})

describe('the import flow', () => {
  it('takes an OFX file straight to the review', async () => {
    const flow = useOperationImportStore()
    flow.start(2)
    flow.file = new File(['x'], 'history.ofx')
    postForm.mockResolvedValueOnce(OFX).mockResolvedValueOnce(preview())
    await flow.read()
    expect(flow.step).toBe('review')
    expect(postForm.mock.calls.map(([path]) => path)).toEqual(['/accounts/2/operation-imports/inspect', '/accounts/2/operation-imports/preview'])
  })

  it('takes a CSV file to its columns, and a label choice is read again', async () => {
    const flow = useOperationImportStore()
    flow.start(2)
    flow.file = new File(['x'], 'history.csv')
    postForm.mockResolvedValueOnce(CSV).mockResolvedValue(preview({ type_labels: [label({})] }))
    await flow.read()
    expect(flow.step).toBe('columns')
    flow.mapLabel('Divers', 'ignore')
    await flow.recheck()
    expect(JSON.parse(sent(2).csv_layout).type_labels).toEqual({ Divers: 'ignore' })
  })

  it("saves the layout with the review's guesses kept, unless asked not to remember it", async () => {
    const flow = useOperationImportStore()
    vi.mocked(api.get).mockResolvedValue({ items: [], total: 0 })
    flow.start(2)
    flow.file = new File(['x'], 'history.csv')
    flow.draft = withTypeLabel(DETECTED, 'Coupon', 'dividend')
    flow.review = preview({ type_labels: [label({ label: 'Coupon', type: 'dividend', guessed: false }), label({})] })
    postForm.mockResolvedValueOnce(record)
    await flow.save()
    expect(JSON.parse(sent(0).csv_layout).type_labels).toEqual({ Coupon: 'dividend', 'Achat comptant': 'buy' })
    expect(sent(0).remember_layout).toBeUndefined()
    expect([flow.step, flow.file, flow.saved?.id]).toEqual(['saved', null, 4])

    flow.file = new File(['x'], 'history.csv')
    flow.rememberLayout = false
    postForm.mockResolvedValueOnce(record)
    await flow.save()
    expect(sent(1).remember_layout).toBe('false')
  })

  it('refreshes the history, the ledger and the income and costs after saving', async () => {
    const flow = useOperationImportStore()
    get.mockResolvedValue([])
    flow.start(2)
    flow.file = new File(['x'], 'history.ofx')
    flow.review = preview()
    postForm.mockResolvedValueOnce(record)
    await flow.save()
    expect(get.mock.calls.map(([path]) => path)).toEqual([
      '/accounts/2/operation-imports',
      `/accounts/2/operations?limit=${OPERATIONS_PAGE}&offset=0`,
      '/accounts/2/income-costs',
    ])
  })

  it('undoes an import and marks the one just saved as undone', async () => {
    const flow = useOperationImportStore()
    get.mockResolvedValue([])
    flow.saved = record
    vi.mocked(api.delete).mockResolvedValueOnce(undefined)
    await flow.undo(record)
    expect(api.delete).toHaveBeenCalledWith('/accounts/2/operation-imports/4')
    expect([flow.saved?.can_undo, flow.saved?.undone_at !== null]).toEqual([false, true])
  })

  it('forgets the file when the flow is left', () => {
    const flow = useOperationImportStore()
    flow.start(2)
    flow.file = new File(['x'], 'history.ofx')
    flow.reset()
    expect([flow.file, flow.accountId, flow.step, flow.saved]).toEqual([null, null, 'file', null])
  })
})

describe('income and costs', () => {
  it("keeps each account's figures", async () => {
    const store = useOperationImportStore()
    const figures = { first_operation: '2026-01-05', last_12_months: {}, since_start: {} }
    get.mockResolvedValueOnce(figures)
    await store.fetchIncomeCosts(2)
    expect(get).toHaveBeenCalledWith('/accounts/2/income-costs')
    expect(store.incomeCosts[2]).toEqual(figures)
  })
})

describe("the account's ledger", () => {
  it('loads a page with the chosen types, then the next one', async () => {
    const store = useOperationImportStore()
    get.mockResolvedValueOnce({ items: [operation(1), operation(2)], total: 3 }).mockResolvedValueOnce({ items: [operation(3)], total: 3 })
    await store.fetchOperations(2, ['dividend', 'interest'])
    expect(get).toHaveBeenLastCalledWith(`/accounts/2/operations?limit=${OPERATIONS_PAGE}&offset=0&type=dividend&type=interest`)
    await store.fetchMoreOperations(2)
    expect(get).toHaveBeenLastCalledWith(`/accounts/2/operations?limit=${OPERATIONS_PAGE}&offset=2&type=dividend&type=interest`)
    expect([store.lists[2].items.map((o) => o.id), store.lists[2].total]).toEqual([[1, 2, 3], 3])
    await store.fetchMoreOperations(2) // all loaded: nothing more to ask
    expect(get).toHaveBeenCalledTimes(2)
  })

  it('keeps only the answer for the latest filter', async () => {
    const store = useOperationImportStore()
    let answerFirst: (page: unknown) => void = () => undefined
    get.mockReturnValueOnce(new Promise((resolve) => (answerFirst = resolve))).mockResolvedValueOnce({ items: [operation(9)], total: 1 })
    const first = store.fetchOperations(2, [])
    await store.fetchOperations(2, ['fee'])
    answerFirst({ items: [operation(1), operation(2)], total: 2 })
    await first
    expect(store.lists[2].items.map((o) => o.id)).toEqual([9])
  })
})

it('has every operations import text in EN and FR', () => {
  expect(Object.keys(fr.operationImport).sort()).toEqual(Object.keys(en.operationImport).sort())
  expect(Object.keys(fr.importFlow).sort()).toEqual(Object.keys(en.importFlow).sort())
})
