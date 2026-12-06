import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { ref } from 'vue'
import { api } from '../src/api/client'
import type { Transaction } from '../src/api/types'
import { envelopeForCategory, isTransactionFilter } from '../src/lib/cashflow'
import { useRuleOffer } from '../src/composables/useRuleOffer'
import { useAssistantStore } from '../src/stores/assistant'
import { useCashflowStore } from '../src/stores/cashflow'

vi.mock('../src/api/client', () => ({
  api: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), put: vi.fn(), delete: vi.fn(), postForm: vi.fn() },
}))
const mockedApi = vi.mocked(api)

const tx = (extra: Partial<Transaction> = {}): Transaction => ({
  id: 7,
  account_id: 1,
  date: '2026-10-31',
  amount: '-18.90',
  label: 'CB BURGER LAB 30/10 PARIS 10',
  label_clean: 'CB BURGER LAB 30/10 PARIS',
  note: null,
  import_id: null,
  category_id: null,
  category_source: null,
  payee_id: null,
  transfer_with: null,
  contribution_to: null,
  repayment_of: null,
  recurring_of: null,
  splits: [],
  created_at: '2026-10-31T00:00:00',
  ...extra,
})

beforeEach(() => {
  setActivePinia(createPinia())
  vi.clearAllMocks()
})

describe('envelopeForCategory', () => {
  const envelopes = [
    { id: 1, name: 'Courses', category_ids: [10] },
    { id: 2, name: 'Restaurants', category_ids: [21] },
  ]
  const parents: Record<number, number | null> = { 10: null, 11: 10, 20: null, 21: 20, 22: 20 }
  const parentOf = (id: number) => parents[id] ?? null

  it('finds the envelope a category fills, or the one its parent fills', () => {
    expect(envelopeForCategory(21, parentOf, envelopes)?.name).toBe('Restaurants')
    expect(envelopeForCategory(11, parentOf, envelopes)?.name).toBe('Courses')
  })

  it('finds none for a category no envelope is filled by, or no category', () => {
    expect(envelopeForCategory(22, parentOf, envelopes)).toBeUndefined()
    expect(envelopeForCategory(null, parentOf, envelopes)).toBeUndefined()
  })
})

describe('isTransactionFilter', () => {
  it('accepts only the list filters', () => {
    expect(isTransactionFilter('uncategorized')).toBe(true)
    expect(isTransactionFilter('inbox')).toBe(false)
    expect(isTransactionFilter(undefined)).toBe(false)
  })
})

describe('"Make it a rule?"', () => {
  function setup(transaction: Transaction) {
    const current = ref<Transaction | null>(transaction)
    const cashflow = useCashflowStore()
    // Categorizing reloads the month: here it just updates the transaction.
    vi.spyOn(cashflow, 'categorize').mockImplementation(async (_ids, categoryId) => {
      current.value = { ...current.value!, category_id: categoryId, category_source: 'manual' }
    })
    vi.spyOn(cashflow, 'refreshAfterCategorizing').mockResolvedValue()
    return { current, offer: useRuleOffer(() => current.value) }
  }

  it("offers the Assistant's proposal while the transaction is uncategorized", () => {
    const { current, offer } = setup(tx())
    useAssistantStore().proposeCategory(7, 3)
    expect(offer.offer.value).toEqual({ source: 'assistant', transactionId: 7, categoryId: 3, text: 'CB BURGER LAB' })
    current.value = tx({ category_id: 5 })
    expect(offer.offer.value).toBeNull()
  })

  it('uses the rule text the Assistant suggests', () => {
    const { offer } = setup(tx())
    useAssistantStore().categorySuggestions = { 7: { transaction_id: 7, category_id: 3, rule_contains: 'BURGER LAB' } }
    expect(offer.offer.value?.text).toBe('BURGER LAB')
  })

  it('offers a rule after a pick by hand on an uncategorized transaction no rule matches', async () => {
    const { offer } = setup(tx())
    mockedApi.post.mockResolvedValueOnce({ rule_id: null, category_id: null, payee_id: null }) // rules/test
    await offer.pick(3)
    expect(mockedApi.post).toHaveBeenCalledWith('/cashflow/rules/test', expect.objectContaining({ label: 'CB BURGER LAB 30/10 PARIS' }))
    expect(offer.offer.value).toEqual({ source: 'manual', transactionId: 7, categoryId: 3, text: 'CB BURGER LAB' })
  })

  it('offers nothing when a rule already matches, or the transaction had a category', async () => {
    const matched = setup(tx())
    mockedApi.post.mockResolvedValueOnce({ rule_id: 2, category_id: 4, payee_id: null })
    await matched.offer.pick(3)
    expect(matched.offer.offer.value).toBeNull()

    const recategorized = setup(tx({ category_id: 5 }))
    await recategorized.offer.pick(3)
    expect(recategorized.offer.offer.value).toBeNull()
    expect(mockedApi.post).toHaveBeenCalledTimes(1) // no rule test the second time
  })

  it('previews the count without the transaction it is made from, then creates and applies the rule', async () => {
    const { offer } = setup(tx())
    useAssistantStore().proposeCategory(7, 3)
    mockedApi.post.mockResolvedValueOnce({ changed: 4 })
    expect(await offer.preview(offer.offer.value!)).toBe(4)
    expect(mockedApi.post).toHaveBeenLastCalledWith(
      '/cashflow/rules/preview',
      expect.objectContaining({ label_operator: 'contains', label_value: 'CB BURGER LAB', category_id: 3, exclude_transaction_id: 7 }),
    )

    mockedApi.post
      .mockResolvedValueOnce({ id: 9 }) // the rule
      .mockResolvedValueOnce({ changed: 4 }) // apply
      .mockResolvedValue(undefined) // confirmations
    mockedApi.get.mockResolvedValue([])
    expect(await offer.createRule()).toBe(4)
    expect(mockedApi.post).toHaveBeenCalledWith('/cashflow/rules', expect.objectContaining({ label_value: 'CB BURGER LAB', category_id: 3 }))
    expect(mockedApi.post).toHaveBeenCalledWith('/cashflow/rules/apply', {})
    expect(useCashflowStore().categorize).toHaveBeenCalledWith([7], 3)
    expect(useAssistantStore().categorySuggestions[7]).toBeUndefined()
  })
})
