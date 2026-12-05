import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import en from '../src/locales/en'
import fr from '../src/locales/fr'
import { api } from '../src/api/client'
import { useCategoriesStore } from '../src/stores/categories'
import { useCashflowStore } from '../src/stores/cashflow'
import { useEnvelopesStore } from '../src/stores/envelopes'
import { categoryName, categoryOptions, categoryPath, categoryTree } from '../src/lib/categories'
import { envelopePayload, envelopeStatus, fillRatio } from '../src/lib/envelopeStatus'
import { nextIndex, suggestRuleText } from '../src/lib/inbox'
import type { Category, Rule } from '../src/api/types'

vi.mock('../src/api/client', () => ({
  api: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), put: vi.fn(), delete: vi.fn(), postForm: vi.fn() },
}))

const mockedApi = vi.mocked(api)

function category(id: number, key: string | null, parentId: number | null = null, name: string | null = null): Category {
  return { id, key, name, parent_id: parentId, position: 0 }
}

const CATEGORIES = [category(1, 'food'), category(2, 'food.groceries', 1), category(3, null, 1, 'Bio'), category(4, 'leisure')]

function translator(messages: typeof en) {
  const i18n = createI18n({ legacy: false, locale: 'x', messages: { x: messages } })
  return { t: (key: string) => i18n.global.t(key), te: (key: string) => i18n.global.te(key) }
}

beforeEach(() => {
  vi.clearAllMocks()
  setActivePinia(createPinia())
})

describe('category names', () => {
  it('translates default keys through the real locale files, and a custom name wins', () => {
    const { t, te } = translator(en)
    expect(categoryName(CATEGORIES[1], t, te)).toBe('Groceries')
    expect(categoryName(category(9, 'food.groceries', 1, 'Supermarché'), t, te)).toBe('Supermarché')
    expect(categoryPath(CATEGORIES[1], new Map(CATEGORIES.map((c) => [c.id, c])), t, te)).toBe('Food › Groceries')

    const french = translator(fr)
    expect(categoryName(CATEGORIES[1], french.t, french.te)).toBe('Courses')
  })

  it('has an EN and FR name for every default category', () => {
    expect(Object.keys(en.categoryNames)).toHaveLength(11 + 34)
    expect(Object.keys(fr.categoryNames).sort()).toEqual(Object.keys(en.categoryNames).sort())
  })

  it('builds picker options and the tree in API order', () => {
    const { t, te } = translator(en)
    expect(categoryOptions(CATEGORIES, t, te).map((o) => [o.label, o.depth])).toEqual([
      ['Food', 0],
      ['Groceries', 1],
      ['Bio', 1],
      ['Leisure', 0],
    ])
    expect(categoryTree(CATEGORIES).map(({ parent, children }) => [parent.id, children.map((c) => c.id)])).toEqual([
      [1, [2, 3]],
      [4, []],
    ])
  })
})

describe('envelope status', () => {
  it.each([
    [{ target_amount: '400', current_amount: '-30' }, 'overspent', 0],
    [{ target_amount: '400', current_amount: '400' }, 'funded', 1],
    [{ target_amount: '400', current_amount: '100' }, 'filling', 0.25],
    [{ target_amount: '400', current_amount: '0' }, 'empty', 0],
    [{ target_amount: null, current_amount: '50' }, 'unfunded', 0],
  ] as const)('%o is %s', (envelope, status, ratio) => {
    expect(envelopeStatus(envelope)).toBe(status)
    expect(fillRatio(envelope)).toBe(ratio)
  })

  it("never sends a typed amount for a linked envelope", () => {
    expect(envelopePayload({ name: 'A', current_amount: '5', category_ids: [] })).toEqual({ name: 'A', current_amount: '5', category_ids: [] })
    expect(envelopePayload({ name: 'A', current_amount: '5', category_ids: [3] })).toEqual({ name: 'A', category_ids: [3] })
  })
})

describe('inbox helpers', () => {
  it('suggests a rule text without dates or card numbers', () => {
    expect(suggestRuleText('CB CARREFOUR MARKET 12/03 CARTE 4970XXXX1234')).toBe('CB CARREFOUR MARKET')
    expect(suggestRuleText('PRLV SEPA EDF CLIENTS 123456', 2)).toBe('PRLV SEPA')
    expect(suggestRuleText('12/03 4970')).toBe('')
  })

  it('keeps the cursor in place after a row leaves the list', () => {
    expect(nextIndex(2, 5)).toBe(2)
    expect(nextIndex(4, 4)).toBe(3)
    expect(nextIndex(0, 0)).toBe(0)
  })
})

describe('stores', () => {
  it('moves a rule and saves the whole order', async () => {
    const store = useCategoriesStore()
    store.rules = [{ id: 1 }, { id: 2 }, { id: 3 }] as Rule[]
    mockedApi.put.mockResolvedValue([{ id: 2 }, { id: 1 }, { id: 3 }])

    await store.moveRule(2, -1)
    await store.moveRule(2, -1) // now first: nothing to move, no request

    expect(mockedApi.put).toHaveBeenCalledOnce()
    expect(mockedApi.put).toHaveBeenCalledWith('/cashflow/rules/order', { rule_ids: [2, 1, 3] })
  })

  it('deleting a category reloads categories, rules and envelopes', async () => {
    const store = useCategoriesStore()
    const fetchEnvelopes = vi.spyOn(useEnvelopesStore(), 'fetchAll').mockResolvedValue()
    mockedApi.get.mockResolvedValue([])

    await store.deleteCategory(4)

    expect(mockedApi.delete).toHaveBeenCalledWith('/cashflow/categories/4')
    expect(mockedApi.get).toHaveBeenCalledWith('/cashflow/categories')
    expect(mockedApi.get).toHaveBeenCalledWith('/cashflow/rules')
    expect(fetchEnvelopes).toHaveBeenCalled()
  })

  it('categorizing reloads transactions and linked envelopes', async () => {
    const store = useCashflowStore()
    const fetchEnvelopes = vi.spyOn(useEnvelopesStore(), 'fetchAll').mockResolvedValue()
    mockedApi.get.mockResolvedValue([])

    await store.categorize([7, 8], 2)
    await store.categorize([], 2)

    expect(mockedApi.post).toHaveBeenCalledOnce()
    expect(mockedApi.post).toHaveBeenCalledWith('/cashflow/transactions/categorize', { transaction_ids: [7, 8], category_id: 2 })
    expect(fetchEnvelopes).toHaveBeenCalled()
  })

  it('filters the transaction list by category or the inbox', async () => {
    const store = useCashflowStore()
    mockedApi.get.mockResolvedValue([])

    await store.fetchTransactions({ category_id: 2 })
    await store.fetchTransactions({ uncategorized: true })

    expect(mockedApi.get).toHaveBeenCalledWith('/cashflow/transactions?category_id=2')
    expect(mockedApi.get).toHaveBeenCalledWith('/cashflow/transactions?uncategorized=true')
  })
})
