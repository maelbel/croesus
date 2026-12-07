import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { effectScope, nextTick } from 'vue'
import { api } from '../src/api/client'
import { useCategoriesStore } from '../src/stores/categories'
import { useLabelTester } from '../src/composables/useLabelTester'
import { categoryTotal, envelopeFor } from '../src/lib/categories'
import { sampleLabels } from '../src/lib/rules'
import en from '../src/locales/en'
import fr from '../src/locales/fr'
import type { Category, RuleTestResult } from '../src/api/types'

// Categories & rules (#119): totals, envelope links, match counts and the live tester.

vi.mock('../src/api/client', () => ({
  api: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), put: vi.fn(), delete: vi.fn(), postForm: vi.fn() },
}))

const mockedApi = vi.mocked(api)

function category(id: number, parentId: number | null = null): Category {
  return { id, key: null, name: `c${id}`, parent_id: parentId, position: 0 }
}

const FOOD = category(1)
const GROCERIES = category(2, 1)
const BAKERY = category(3, 1)
const HOME = category(4)
const CATEGORIES = [FOOD, GROCERIES, BAKERY, HOME]

beforeEach(() => {
  vi.clearAllMocks()
  setActivePinia(createPinia())
})

describe('category totals', () => {
  const totals = new Map<number | null, number>([
    [2, -402.3],
    [3, -21.3],
    [1, -5],
    [null, -12],
  ])

  it("adds a parent's own transactions and its subcategories'", () => {
    expect(categoryTotal(FOOD, CATEGORIES, totals)).toBeCloseTo(-428.6)
  })

  it('keeps a subcategory to itself, and counts a category without transactions as 0', () => {
    expect(categoryTotal(GROCERIES, CATEGORIES, totals)).toBe(-402.3)
    expect(categoryTotal(HOME, CATEGORIES, totals)).toBe(0)
  })
})

describe('envelope of a category', () => {
  const groceriesEnvelope = { id: 10, name: 'Courses', category_ids: [2] }
  const foodEnvelope = { id: 11, name: 'Food', category_ids: [1] }

  it('is the one linked to it, else the one linked to its parent', () => {
    expect(envelopeFor(GROCERIES, [foodEnvelope, groceriesEnvelope])).toBe(groceriesEnvelope)
    expect(envelopeFor(BAKERY, [foodEnvelope, groceriesEnvelope])).toBe(foodEnvelope)
    expect(envelopeFor(BAKERY, [groceriesEnvelope])).toBeUndefined()
    expect(envelopeFor(HOME, [foodEnvelope])).toBeUndefined()
  })
})

describe('sample labels', () => {
  it('offers distinct labels, uncategorized first, newest first', () => {
    const transactions = [
      { label: 'CB BOULANGERIE MARTIN 02/11', category_id: 3 },
      { label: 'PRLV SEPA STREAMFLIX SAS', category_id: null },
      { label: 'CB BOULANGERIE MARTIN 02/11', category_id: 3 },
      { label: 'CB PHARMACIE DES ARTS 30/10', category_id: null },
      { label: 'SALAIRE', category_id: 5 },
    ]
    expect(sampleLabels(transactions)).toEqual([
      'PRLV SEPA STREAMFLIX SAS',
      'CB PHARMACIE DES ARTS 30/10',
      'CB BOULANGERIE MARTIN 02/11',
    ])
    expect(sampleLabels([])).toEqual([])
  })
})

describe('match counts', () => {
  it('are loaded per rule', async () => {
    const store = useCategoriesStore()
    mockedApi.get.mockResolvedValue([
      { rule_id: 1, matched: 23 },
      { rule_id: 2, matched: 0 },
    ])

    await store.fetchMatches()

    expect(mockedApi.get).toHaveBeenCalledWith('/cashflow/rules/matches')
    expect(store.matches.get(1)).toBe(23)
    expect(store.matches.get(2)).toBe(0)
  })

  it('are reloaded after Apply rules', async () => {
    const store = useCategoriesStore()
    mockedApi.post.mockResolvedValue({ changed: 3 })
    mockedApi.get.mockResolvedValue([{ rule_id: 1, matched: 7 }])

    expect(await store.applyRules()).toBe(3)

    expect(mockedApi.post).toHaveBeenCalledWith('/cashflow/rules/apply', {})
    expect(store.matches.get(1)).toBe(7)
  })

  it('are reloaded when a rule is switched off or moved', async () => {
    const store = useCategoriesStore()
    store.rules = [{ id: 1 }, { id: 2 }] as never
    mockedApi.patch.mockResolvedValue({ id: 1, enabled: false })
    mockedApi.put.mockResolvedValue([{ id: 2 }, { id: 1 }])
    mockedApi.get.mockResolvedValue([])

    await store.updateRule(1, { enabled: false })
    await store.moveRule(1, 1)

    expect(mockedApi.get.mock.calls.filter(([url]) => url === '/cashflow/rules/matches')).toHaveLength(2)
  })
})

describe('category totals request', () => {
  it("asks for the month's totals and reads them as numbers", async () => {
    const store = useCategoriesStore()
    mockedApi.get.mockResolvedValue({
      currency: 'EUR',
      month: '2026-10-01',
      categories: [
        { category_id: 2, total: '-402.30' },
        { category_id: null, total: '-12.00' },
      ],
    })

    const totals = await store.fetchTotals('2026-10-01')

    expect(mockedApi.get).toHaveBeenCalledWith('/cashflow/stats/category-totals?month=2026-10-01')
    expect(totals).toEqual(new Map([[2, -402.3], [null, -12]]))
  })
})

describe('label tester', () => {
  afterEach(() => vi.useRealTimers())

  function setup(test: (label: string) => Promise<RuleTestResult>) {
    const scope = effectScope()
    const tester = scope.run(() => useLabelTester(test, 250))!
    return { tester, scope }
  }

  const match = (ruleId: number | null): RuleTestResult => ({ rule_id: ruleId, category_id: ruleId ? 2 : null, payee_id: null })

  it('tests once typing pauses, without a submit', async () => {
    vi.useFakeTimers()
    const test = vi.fn().mockResolvedValue(match(1))
    const { tester, scope } = setup(test)

    tester.label.value = 'CB BOUL'
    await nextTick()
    tester.label.value = 'CB BOULANGERIE'
    await nextTick()
    expect(test).not.toHaveBeenCalled()

    await vi.advanceTimersByTimeAsync(250)

    expect(test).toHaveBeenCalledOnce()
    expect(test).toHaveBeenCalledWith('CB BOULANGERIE')
    expect(tester.result.value?.rule_id).toBe(1)
    scope.stop()
  })

  it('keeps only the latest answer when an older one comes back late', async () => {
    let resolveFirst: (value: RuleTestResult) => void = () => undefined
    const test = vi
      .fn()
      .mockImplementationOnce(() => new Promise<RuleTestResult>((resolve) => (resolveFirst = resolve)))
      .mockResolvedValueOnce(match(null))
    const { tester, scope } = setup(test)

    tester.label.value = 'SALAIRE'
    const first = tester.retest()
    tester.label.value = 'NOTHING'
    await tester.retest()
    resolveFirst(match(5))
    await first

    expect(tester.result.value?.rule_id).toBeNull()
    scope.stop()
  })

  it('clears the answer for an empty label without asking', async () => {
    const test = vi.fn().mockResolvedValue(match(1))
    const { tester, scope } = setup(test)

    tester.label.value = '   '
    await tester.retest()

    expect(test).not.toHaveBeenCalled()
    expect(tester.result.value).toBeNull()
    scope.stop()
  })
})

describe('locales', () => {
  it('has every Categories & rules text in EN and FR', () => {
    expect(Object.keys(fr.rules).sort()).toEqual(Object.keys(en.rules).sort())
    expect(Object.keys(fr.categories).sort()).toEqual(Object.keys(en.categories).sort())
  })
})
