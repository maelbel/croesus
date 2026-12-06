import { describe, expect, it } from 'vitest'
import { envelopesForCategories } from '../src/lib/cashflow'
import { canSaveSplit, leftToSplit, startingDrafts, toCents, toSplitParts } from '../src/lib/splits'

const receipt = { amount: '-120.00', category_id: 3, splits: [] }

describe('toCents', () => {
  it('reads an amount however it is typed', () => {
    expect(toCents('90')).toBe(9000)
    expect(toCents('90,5')).toBe(9050)
    expect(toCents('€ 1 180,00')).toBe(118000)
    expect(toCents('18.905')).toBeNull()
    expect(toCents('abc')).toBeNull()
    expect(toCents('')).toBeNull()
  })
})

describe('split sums', () => {
  it('say what is left, and allow saving only once the parts add up to the bank amount', () => {
    const drafts = [
      { categoryId: 3, amount: '90' },
      { categoryId: 4, amount: '' },
    ]
    expect(leftToSplit(receipt, drafts)).toBe(3000)
    expect(canSaveSplit(receipt, drafts)).toBe(false)
    drafts[1].amount = '30,00'
    expect(leftToSplit(receipt, drafts)).toBe(0)
    expect(canSaveSplit(receipt, drafts)).toBe(true)
    drafts[1].amount = '35'
    expect(leftToSplit(receipt, drafts)).toBe(-500)
    expect(canSaveSplit(receipt, drafts)).toBe(false)
  })

  it('need two parts, none of them zero', () => {
    expect(canSaveSplit(receipt, [{ categoryId: 3, amount: '120' }])).toBe(false)
    expect(
      canSaveSplit(receipt, [
        { categoryId: 3, amount: '120' },
        { categoryId: 4, amount: '0' },
      ]),
    ).toBe(false)
  })

  it('sign the parts as the transaction', () => {
    const drafts = [
      { categoryId: 3, amount: '90' },
      { categoryId: null, amount: '30' },
    ]
    expect(toSplitParts(receipt, drafts)).toEqual([
      { category_id: 3, amount: '-90.00' },
      { category_id: null, amount: '-30.00' },
    ])
    expect(toSplitParts({ amount: '50.00' }, drafts)[0].amount).toBe('90.00')
  })

  it('open on the existing parts, or on the whole amount and an empty row', () => {
    expect(startingDrafts(receipt)).toEqual([
      { categoryId: 3, amount: '120.00' },
      { categoryId: null, amount: '' },
    ])
    const split = { ...receipt, splits: [{ category_id: 3, amount: '-90.00' }, { category_id: 4, amount: '-30.00' }] }
    expect(startingDrafts(split)).toEqual([
      { categoryId: 3, amount: '90.00' },
      { categoryId: 4, amount: '30.00' },
    ])
  })
})

describe('envelopesForCategories', () => {
  it('finds each envelope a split transaction fills, once', () => {
    const envelopes = [
      { id: 1, category_ids: [10] },
      { id: 2, category_ids: [20] },
    ]
    const parentOf = (id: number) => ({ 11: 10, 21: 20 })[id] ?? null
    expect(envelopesForCategories([11, 21, 10, null, 99], parentOf, envelopes).map((e) => e.id)).toEqual([1, 2])
  })
})
