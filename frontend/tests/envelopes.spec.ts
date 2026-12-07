import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { api } from '../src/api/client'
import { countedCategories, envelopeFigures, envelopePart, historyBars } from '../src/lib/envelopes'
import { useEnvelopesStore } from '../src/stores/envelopes'
import en from '../src/locales/en'
import fr from '../src/locales/fr'

// Wealth › Envelopes (#142): how an envelope stands, its last months, and a split transaction's part.

vi.mock('../src/api/client', () => ({
  api: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), put: vi.fn(), delete: vi.fn(), postForm: vi.fn() },
}))

beforeEach(() => {
  vi.clearAllMocks()
  setActivePinia(createPinia())
})

const linked = (spent: string, target: string | null = '150.00') => ({ linked: true, target_amount: target, current_amount: '0', spent_this_month: spent })
const byHand = (current: string, target: string | null = '2000.00') => ({ linked: false, target_amount: target, current_amount: current, spent_this_month: null })

describe('how an envelope stands', () => {
  it("measures this month's spending against a monthly budget", () => {
    expect(envelopeFigures(linked('120.40', '450.00'))).toMatchObject({ used: 120.4, budget: 450, note: { key: 'left', amount: 329.6 }, over: false })
    const over = envelopeFigures(linked('192.10'))
    expect(over).toMatchObject({ ratio: 1, over: true, note: { key: 'over' } })
    expect(over.note.amount).toBeCloseTo(42.1)
    expect(envelopeFigures(linked('35.00', null))).toMatchObject({ budget: null, ratio: 0, note: { key: 'spent', amount: 35 } })
  })

  it('measures what a hand-filled envelope holds against its goal', () => {
    expect(envelopeFigures(byHand('1240.00'))).toMatchObject({ ratio: 0.62, note: { key: 'toGo', amount: 760 }, over: false })
    expect(envelopeFigures(byHand('2000.00')).note.key).toBe('reached')
    expect(envelopeFigures(byHand('300.00', null)).note).toEqual({ key: 'saved', amount: 300 })
  })
})

describe('the last months', () => {
  it('scales the bars on the tallest month or the budget, this month highlighted and an overspent month red', () => {
    const bars = historyBars(
      [
        { month: '2026-09-01', spent: '148.20' },
        { month: '2026-10-01', spent: '146.00' },
        { month: '2026-11-01', spent: '192.10' },
      ],
      150,
    )
    expect(bars.map((bar) => bar.tone)).toEqual(['past', 'past', 'over'])
    expect(bars[2].height).toBe(1)
    expect(bars[0].height).toBeCloseTo(148.2 / 192.1)
    const quiet = historyBars([{ month: '2026-10-01', spent: '0.00' }, { month: '2026-11-01', spent: '25.00' }], 300)
    expect(quiet.map((bar) => [bar.tone, bar.height])).toEqual([
      ['past', 0],
      ['current', 25 / 300],
    ])
  })
})

describe("a transaction's part in the envelope", () => {
  const categories = [
    { id: 1, parent_id: null },
    { id: 2, parent_id: 1 },
    { id: 3, parent_id: 1 },
    { id: 4, parent_id: null },
  ]

  it('counts the categories and their subcategories', () => {
    expect([...countedCategories([1], categories)].sort()).toEqual([1, 2, 3])
    expect([...countedCategories([2, 4], categories)].sort()).toEqual([2, 4])
  })

  it("is a split transaction's parts in those categories, else the whole amount", () => {
    const counted = countedCategories([1], categories)
    const split = {
      amount: '-120.00',
      splits: [
        { category_id: 2, amount: '-90.00' },
        { category_id: 4, amount: '-30.00' },
      ],
    }
    expect(envelopePart(split, counted)).toEqual({ amount: -90, split: true })
    expect(envelopePart({ amount: '-24.50', splits: [] }, counted)).toEqual({ amount: -24.5, split: false })
  })
})

describe('the store', () => {
  it("asks for an envelope's last three months", async () => {
    vi.mocked(api.get).mockResolvedValue([])
    await useEnvelopesStore().fetchHistory(7)
    expect(api.get).toHaveBeenCalledWith('/envelopes/7/history?months=3')
  })
})

describe('locales', () => {
  it('has every Envelopes text in EN and FR', () => {
    expect(Object.keys(fr.envelopes).sort()).toEqual(Object.keys(en.envelopes).sort())
    expect(Object.keys(fr.envelopeDetail).sort()).toEqual(Object.keys(en.envelopeDetail).sort())
  })
})
