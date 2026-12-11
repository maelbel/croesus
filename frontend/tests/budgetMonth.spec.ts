import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { api } from '../src/api/client'
import type { BudgetMonth, BudgetMonthLine, LeftToSpend } from '../src/api/types'
import { lineStatus, lineUsed, monthKey, restStatus, shiftMonth } from '../src/lib/budgetMonth'
import { useBudgetStore } from '../src/stores/budget'
import { useBudgetMonthStore } from '../src/stores/budgetMonth'
import { useEnvelopesStore } from '../src/stores/envelopes'

vi.mock('../src/api/client', () => ({
  api: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), put: vi.fn(), delete: vi.fn(), postForm: vi.fn() },
}))

const mockedApi = vi.mocked(api)

const line = (planned: string | null, spent: string, extra: Partial<BudgetMonthLine> = {}): BudgetMonthLine => ({
  envelope_id: 1,
  name: 'Courses',
  planned,
  spent,
  left: String(Number(planned ?? 0) - Number(spent)),
  left_per_day: null,
  ...extra,
})

// The backend's hand-calculated November, four days in.
const NOVEMBER: BudgetMonth = {
  month: '2026-11-01',
  today: '2026-11-04',
  currency: 'EUR',
  timing: 'current',
  editable: true,
  expected_income: '2450.00',
  fixed_bills: '814.98',
  planned_savings: '200.00',
  free: '1435.02',
  planned_total: '700.00',
  not_planned: '735.02',
  spent: '90.00',
  days_left: 27,
  month_elapsed: '0.1333',
  lines: [line('300.00', '50.00'), line('400.00', '40.00', { envelope_id: null, name: 'Everything else' })],
  income: [],
  bills: [],
  savings: [],
}

beforeEach(() => {
  setActivePinia(createPinia())
  vi.clearAllMocks()
})

describe('months', () => {
  it('are YYYY-MM, from a day or a date', () => {
    expect(monthKey('2026-11-04')).toBe('2026-11')
    expect(monthKey(new Date(2026, 0, 31))).toBe('2026-01')
  })

  it('shift across years both ways', () => {
    expect(shiftMonth('2026-12', 1)).toBe('2027-01')
    expect(shiftMonth('2027-01', -1)).toBe('2026-12')
    expect(shiftMonth('2026-11', -13)).toBe('2025-10')
  })
})

describe('a spending line', () => {
  it('is over budget once nothing is left', () => {
    expect(lineStatus(line('100.00', '120.00'), 0.5)).toBe('over')
  })

  it('is ahead of pace well past the even-spending mark, on track otherwise', () => {
    expect(lineStatus(line('100.00', '50.00'), 0.2)).toBe('ahead')
    expect(lineStatus(line('100.00', '30.00'), 0.2)).toBe('onTrack')
  })

  it('without a plan is not budgeted: neither over nor under', () => {
    expect(lineStatus(line(null, '16.25'), 0.5)).toBe('unbudgeted')
  })

  it('counts spending with nothing planned as fully used', () => {
    expect(lineUsed(line(null, '10.00'))).toBe(2)
    expect(lineUsed(line(null, '0.00'))).toBe(0)
  })
})

describe('what is not planned yet', () => {
  it('is some rest, more planned than there is, or every euro planned', () => {
    expect(restStatus('735.02')).toBe('rest')
    expect(restStatus('-12.00')).toBe('overPlanned')
    expect(restStatus('0.00')).toBe('balanced')
  })
})

describe('budget month store', () => {
  it('loads a month by its YYYY-MM path', async () => {
    mockedApi.get.mockResolvedValueOnce(NOVEMBER)
    const store = useBudgetMonthStore()
    await store.load('2026-11')
    expect(mockedApi.get).toHaveBeenCalledWith('/budget/months/2026-11')
    expect(store.plan).toEqual(NOVEMBER)
  })

  it('keeps the last month asked for when answers come back out of order', async () => {
    let answerOctober: (value: BudgetMonth) => void = () => undefined
    mockedApi.get
      .mockImplementationOnce(() => new Promise((resolve) => (answerOctober = resolve as (value: BudgetMonth) => void)))
      .mockResolvedValueOnce(NOVEMBER)
    const store = useBudgetMonthStore()
    const october = store.load('2026-10')
    await store.load('2026-11')
    answerOctober({ ...NOVEMBER, month: '2026-10-01', timing: 'past' })
    await october
    expect(store.plan?.month).toBe('2026-11-01')
  })

  it('planning the current month reloads left to spend and the envelopes already loaded', async () => {
    const budget = useBudgetStore()
    budget.leftToSpend = { left: '1' } as LeftToSpend
    const envelopes = useEnvelopesStore()
    envelopes.envelopes = [{ id: 1 }] as typeof envelopes.envelopes
    mockedApi.get.mockResolvedValue([])
    const updated = { ...NOVEMBER, not_planned: '685.02' }
    mockedApi.put.mockResolvedValueOnce(updated)

    const store = useBudgetMonthStore()
    store.month = '2026-11'
    await store.planLines([{ envelope_id: 1, planned: '350.00' }])

    expect(mockedApi.put).toHaveBeenCalledWith('/budget/months/2026-11/lines', {
      lines: [{ envelope_id: 1, planned: '350.00' }],
    })
    expect(store.plan).toEqual(updated)
    expect(mockedApi.get).toHaveBeenCalledWith('/budget/left-to-spend')
    expect(mockedApi.get).toHaveBeenCalledWith('/envelopes')
  })

  it('planning next month leaves left to spend alone', async () => {
    useBudgetStore().leftToSpend = { left: '1' } as LeftToSpend
    mockedApi.post.mockResolvedValueOnce({ ...NOVEMBER, month: '2026-12-01', timing: 'future' })
    const store = useBudgetMonthStore()
    store.month = '2026-12'
    await store.copyPrevious()
    expect(mockedApi.post).toHaveBeenCalledWith('/budget/months/2026-12/copy-previous', {})
    expect(mockedApi.get).not.toHaveBeenCalled()
  })
})
