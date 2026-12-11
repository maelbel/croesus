import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { api } from '../src/api/client'
import { usePositionImportStore } from '../src/stores/positionImport'
import { useAssetsStore } from '../src/stores/assets'
import { useNetWorthStore } from '../src/stores/networth'
import { usePulseStore } from '../src/stores/pulse'
import { useValuationsStore } from '../src/stores/valuations'
import { CASH_COLUMNS, emptyDraft } from '../src/lib/csvLayout'
import {
  canImportBrokerFiles,
  changeText,
  completePositionLayout,
  emptyPositionDraft,
  initialPositionDraft,
  missingPositionChoices,
  POSITION_COLUMNS,
  positionColumnRole,
  reviewOrder,
  trimNumber,
  withPositionColumnRole,
} from '../src/lib/positionImport'
import en from '../src/locales/en'
import fr from '../src/locales/fr'
import type { Account, HoldingChange, PositionCsvLayoutDraft, PositionFileInspection, PositionImport, PositionImportPreview } from '../src/api/types'

// Importing a broker's positions file (#187): reading its columns, the review, saving with only
// the ticked removals, and undo.

vi.mock('../src/api/client', () => ({
  api: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), put: vi.fn(), delete: vi.fn(), postForm: vi.fn() },
}))

const postForm = vi.mocked(api.postForm)

beforeEach(() => {
  vi.clearAllMocks()
  setActivePinia(createPinia())
  // What an import refreshes afterwards isn't under test here.
  for (const store of [useAssetsStore(), useValuationsStore(), useNetWorthStore()]) vi.spyOn(store, 'fetchAll').mockResolvedValue()
  vi.spyOn(usePulseStore(), 'refresh').mockResolvedValue()
  vi.mocked(api.get).mockResolvedValue([])
})

function holding(patch: Partial<HoldingChange> = {}): HoldingChange {
  return {
    status: 'added',
    asset_id: null,
    matched_by: null,
    name: 'TotalEnergies SE',
    isin: 'FR0000120271',
    symbol: 'TTE.PA',
    asset_class: 'stock',
    quantity: '30.00000000',
    unit_cost: '48.7500',
    unit_cost_from_price: false,
    price: '55.20000000',
    previous_quantity: null,
    previous_unit_cost: null,
    unpriced: false,
    ...patch,
  }
}

function preview(patch: Partial<PositionImportPreview> = {}): PositionImportPreview {
  return {
    format: 'ofx2',
    currency: 'EUR',
    added_count: 1,
    changed_count: 0,
    unchanged_count: 0,
    rejected_count: 0,
    holdings: [holding()],
    missing: [{ asset_id: 7, name: 'Sold line', isin: null, symbol: null, quantity: '3.00000000' }],
    rejected: [],
    ...patch,
  }
}

const record: PositionImport = {
  id: 4,
  account_id: 2,
  file_name: 'positions.ofx',
  format: 'ofx2',
  added_count: 1,
  changed_count: 0,
  removed_count: 0,
  unchanged_count: 0,
  rejected_count: 0,
  imported_at: '2026-12-10T10:00:00',
  can_undo: true,
  undone_at: null,
}

const DETECTED: PositionCsvLayoutDraft = {
  ...emptyPositionDraft(),
  delimiter: ';',
  decimal_mark: ',',
  skip_rows: 2,
  name_column: 0,
  isin_column: 1,
  quantity_column: 2,
  unit_cost_column: 3,
  price_column: 4,
}
const OFX: PositionFileInspection = { format: 'ofx', rows: [], column_count: 0, detected: null, saved_layout: null, saved_layout_fits: false }
const CSV: PositionFileInspection = { format: 'csv', rows: [['Libellé', 'ISIN', 'Qté', 'PRU', 'Cours']], column_count: 5, detected: DETECTED, saved_layout: null, saved_layout_fits: false }

/** The FormData sent with the n-th postForm call, as a plain map (repeated keys as arrays). */
function sent(call: number): Record<string, string | string[]> {
  const [, form] = postForm.mock.calls[call]
  const fields: Record<string, string | string[]> = {}
  for (const key of new Set(form.keys())) {
    const values = form.getAll(key).map((value) => (typeof value === 'string' ? value : (value as File).name))
    fields[key] = values.length > 1 ? values : values[0]
  }
  return fields
}

describe('the positions CSV layout', () => {
  it('gives each column one role, and each role one column', () => {
    let draft = withPositionColumnRole(emptyPositionDraft(), 2, 'quantity')
    draft = withPositionColumnRole(draft, 3, 'quantity')
    expect(draft.quantity_column).toBe(3)
    draft = withPositionColumnRole(draft, 3, 'unit_cost')
    expect([draft.quantity_column, draft.unit_cost_column]).toEqual([null, 3])
    expect(positionColumnRole(draft, 3)).toBe('unit_cost')
    expect(positionColumnRole(withPositionColumnRole(draft, 3, 'ignore'), 3)).toBe('ignore')
  })

  it('needs a name, a quantity and a unit cost; ISIN, symbol and price are optional', () => {
    expect(missingPositionChoices(emptyPositionDraft())).toEqual([
      'csv.missingDelimiter',
      'csv.missingDecimalMark',
      'positionImport.missingName',
      'positionImport.missingQuantity',
      'positionImport.missingUnitCost',
    ])
    expect(completePositionLayout({ ...DETECTED, isin_column: null, price_column: null })).not.toBeNull()
  })

  it("starts from the account's saved layout only while it fits the file", () => {
    const saved = { ...DETECTED, name_column: 1, isin_column: 0 } as never
    expect(initialPositionDraft({ ...CSV, saved_layout: saved, saved_layout_fits: true }).name_column).toBe(1)
    expect(initialPositionDraft({ ...CSV, saved_layout: saved, saved_layout_fits: false }).name_column).toBe(0)
  })

  it('maps columns with its own roles, and leaves the cash mapping as it was', () => {
    expect(POSITION_COLUMNS.roles).toContain('isin')
    expect(POSITION_COLUMNS.labelKey('unit_cost')).toBe('positionImport.role_unit_cost')
    expect(CASH_COLUMNS.roleOf({ ...emptyDraft(), date_column: 0 }, 0)).toBe('date')
    expect(CASH_COLUMNS.hintKey).toBe('csv.columnsHint')
  })
})

describe('the review', () => {
  it('shows a change as before → after, and nothing before when unchanged', () => {
    expect(changeText('20.00000000', '30.00000000')).toEqual({ before: '20', after: '30' })
    expect(changeText('30.00000000', '30.00000000')).toEqual({ before: null, after: '30' })
    expect(changeText(null, '12.50000000')).toEqual({ before: null, after: '12.5' })
    expect(trimNumber('80.1234')).toBe('80.1234')
  })

  it('lists added, then changed, then unchanged holdings, each by name', () => {
    const order = reviewOrder([
      holding({ status: 'unchanged', name: 'A' }),
      holding({ status: 'changed', name: 'B' }),
      holding({ status: 'added', name: 'D' }),
      holding({ status: 'added', name: 'C' }),
    ])
    expect(order.map((h) => h.name)).toEqual(['C', 'D', 'B', 'A'])
  })

  it('offers the import on investment accounts only', () => {
    const account = (type: Account['type']) => ({ type }) as Account
    expect(['pea', 'brokerage', 'per', 'crypto'].map((type) => canImportBrokerFiles(account(type as Account['type'])))).toEqual([true, true, true, true])
    expect(canImportBrokerFiles(account('checking'))).toBe(false)
    expect(canImportBrokerFiles(account('life_insurance'))).toBe(false)
  })
})

describe('the import flow', () => {
  it('takes an OFX file straight to the review', async () => {
    const flow = usePositionImportStore()
    flow.start(2)
    flow.file = new File(['x'], 'positions.ofx')
    postForm.mockResolvedValueOnce(OFX).mockResolvedValueOnce(preview())
    await flow.read()
    expect(flow.step).toBe('review')
    expect(postForm.mock.calls.map(([path]) => path)).toEqual(['/accounts/2/position-imports/inspect', '/accounts/2/position-imports/preview'])
    expect(sent(1)).toEqual({ file: 'positions.ofx' })
    expect(flow.review?.added_count).toBe(1)
  })

  it('takes a CSV file to its columns first, then reviews with the layout', async () => {
    const flow = usePositionImportStore()
    flow.start(2)
    flow.file = new File(['x'], 'positions.csv')
    postForm.mockResolvedValueOnce(CSV).mockResolvedValue(preview())
    await flow.read()
    expect(flow.step).toBe('columns')
    expect(flow.draft?.isin_column).toBe(1)
    await flow.loadReview()
    expect(flow.step).toBe('review')
    expect(JSON.parse(sent(2).csv_layout as string)).toMatchObject({ delimiter: ';', name_column: 0, unit_cost_column: 3 })
  })

  it('removes nothing unless ticked, and only what was ticked', async () => {
    const flow = usePositionImportStore()
    flow.start(2)
    flow.file = new File(['x'], 'positions.ofx')
    postForm.mockResolvedValueOnce(OFX).mockResolvedValueOnce(preview())
    await flow.read()
    expect(flow.removeIds).toEqual([])

    postForm.mockResolvedValueOnce(record)
    await flow.save()
    expect(sent(2)).toEqual({ file: 'positions.ofx' })

    flow.file = new File(['x'], 'positions.ofx')
    flow.step = 'review'
    flow.toggleRemove(7, true)
    flow.toggleRemove(9, true)
    flow.toggleRemove(9, false)
    postForm.mockResolvedValueOnce(record)
    await flow.save()
    expect(sent(3)).toEqual({ file: 'positions.ofx', remove_ids: '7' })
  })

  it('forgets the ticks when the review is read again', async () => {
    const flow = usePositionImportStore()
    flow.start(2)
    flow.file = new File(['x'], 'positions.ofx')
    flow.toggleRemove(7, true)
    postForm.mockResolvedValueOnce(preview())
    await flow.loadReview()
    expect(flow.removeIds).toEqual([])
  })

  it('saves, drops the file and refreshes what the holdings change', async () => {
    const flow = usePositionImportStore()
    flow.start(2)
    flow.file = new File(['x'], 'positions.ofx')
    flow.review = preview()
    postForm.mockResolvedValueOnce(record)
    await flow.save()
    expect([flow.step, flow.file, flow.saved?.id]).toEqual(['saved', null, 4])
    expect(useAssetsStore().fetchAll).toHaveBeenCalled()
    expect(useValuationsStore().fetchAll).toHaveBeenCalled()
    expect(usePulseStore().refresh).toHaveBeenCalled()
    expect(api.get).toHaveBeenCalledWith('/accounts/2/position-imports')
  })

  it("doesn't remember a CSV layout when asked not to", async () => {
    const flow = usePositionImportStore()
    flow.start(2)
    flow.file = new File(['x'], 'positions.csv')
    flow.draft = DETECTED
    flow.review = preview()
    flow.rememberLayout = false
    postForm.mockResolvedValueOnce(record)
    await flow.save()
    expect(sent(0).remember_layout).toBe('false')
  })

  it('shows why saving failed and stays on the review', async () => {
    const flow = usePositionImportStore()
    flow.start(2)
    flow.file = new File(['x'], 'positions.ofx')
    flow.review = preview()
    flow.step = 'review'
    postForm.mockRejectedValueOnce(new Error('Only holdings that aren\'t in the file can be removed.'))
    await flow.save()
    expect([flow.step, flow.error]).toEqual(['review', "Only holdings that aren't in the file can be removed."])
  })

  it('undoes an import and marks the one just saved as undone', async () => {
    const flow = usePositionImportStore()
    flow.saved = record
    vi.mocked(api.delete).mockResolvedValueOnce(undefined)
    await flow.undo(record)
    expect(api.delete).toHaveBeenCalledWith('/accounts/2/position-imports/4')
    expect([flow.saved?.can_undo, flow.saved?.undone_at !== null]).toEqual([false, true])
    expect(useAssetsStore().fetchAll).toHaveBeenCalled()
  })

  it("keeps each account's history apart", async () => {
    const flow = usePositionImportStore()
    vi.mocked(api.get).mockResolvedValueOnce([record]).mockResolvedValueOnce([])
    await flow.fetchHistory(2)
    await flow.fetchHistory(3)
    expect(flow.history).toEqual({ 2: [record], 3: [] })
  })

  it('forgets the file when the flow is left', () => {
    const flow = usePositionImportStore()
    flow.start(2)
    flow.file = new File(['x'], 'positions.ofx')
    flow.reset()
    expect([flow.file, flow.accountId, flow.step]).toEqual([null, null, 'file'])
  })
})

it('has every positions import text in EN and FR', () => {
  expect(Object.keys(fr.positionImport).sort()).toEqual(Object.keys(en.positionImport).sort())
  expect(Object.keys(fr.accountDetail).sort()).toEqual(Object.keys(en.accountDetail).sort())
  for (const role of POSITION_COLUMNS.roles) expect(en.positionImport).toHaveProperty(`role_${role}`)
})
