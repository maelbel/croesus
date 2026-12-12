import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { api } from '../src/api/client'
import { useAccountsStore } from '../src/stores/accounts'
import { useAssetsStore } from '../src/stores/assets'
import { useDerivedHoldingsStore } from '../src/stores/derivedHoldings'
import { useNetWorthStore } from '../src/stores/networth'
import { useOperationImportStore } from '../src/stores/operationImport'
import { usePulseStore } from '../src/stores/pulse'
import { useValuationsStore } from '../src/stores/valuations'
import type { Account, DerivedHoldingsPreview, OperationImport } from '../src/api/types'

// Holdings computed from the operations ledger (#188): the review, turning it on and off, and the
// holdings refreshed after an operations import only while they're computed.

vi.mock('../src/api/client', () => ({
  api: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), put: vi.fn(), delete: vi.fn(), postForm: vi.fn() },
}))

const get = vi.mocked(api.get)
const post = vi.mocked(api.post)
const remove = vi.mocked(api.delete)

beforeEach(() => {
  vi.clearAllMocks()
  setActivePinia(createPinia())
  // What a change refreshes afterwards is spied on, not fetched.
  for (const store of [useAssetsStore(), useValuationsStore(), useNetWorthStore(), useAccountsStore()]) vi.spyOn(store, 'fetchAll').mockResolvedValue()
  vi.spyOn(usePulseStore(), 'refresh').mockResolvedValue()
})

const PREVIEW: DerivedHoldingsPreview = {
  enabled: false,
  operation_count: 11,
  added_count: 1,
  changed_count: 1,
  unchanged_count: 0,
  removed_count: 1,
  holdings: [],
  missing: [],
  incomplete: [],
}

describe('derived holdings', () => {
  it('reads the review without saving anything', async () => {
    get.mockResolvedValueOnce(PREVIEW)
    const store = useDerivedHoldingsStore()
    await store.fetchPreview(4)
    expect(get).toHaveBeenCalledWith('/accounts/4/derived-holdings')
    expect([store.preview, store.loading]).toEqual([PREVIEW, false])
    expect(post).not.toHaveBeenCalled()
  })

  it('turning it on applies the review and refreshes the account and its holdings', async () => {
    post.mockResolvedValueOnce({ added_count: 1, changed_count: 1, removed_count: 1 })
    const store = useDerivedHoldingsStore()
    store.preview = PREVIEW
    expect(await store.enable(4)).toEqual({ added_count: 1, changed_count: 1, removed_count: 1 })
    expect(post).toHaveBeenCalledWith('/accounts/4/derived-holdings', {})
    expect(useAccountsStore().fetchAll).toHaveBeenCalled()
    expect(useAssetsStore().fetchAll).toHaveBeenCalled()
    expect(useValuationsStore().fetchAll).toHaveBeenCalled()
    expect([store.preview, store.busy]).toEqual([null, false])
  })

  it('turning it off keeps the holdings: only the account is fetched again', async () => {
    remove.mockResolvedValueOnce(undefined)
    await useDerivedHoldingsStore().disable(4)
    expect(remove).toHaveBeenCalledWith('/accounts/4/derived-holdings')
    expect(useAccountsStore().fetchAll).toHaveBeenCalled()
    expect(useAssetsStore().fetchAll).not.toHaveBeenCalled()
  })

  it('a failure leaves it idle', async () => {
    post.mockRejectedValueOnce(new Error('409'))
    const store = useDerivedHoldingsStore()
    await expect(store.enable(4)).rejects.toThrow('409')
    expect(store.busy).toBe(false)
  })
})

describe('after an operations import is undone', () => {
  const record = { id: 9, account_id: 4, can_undo: true, undone_at: null } as OperationImport

  function withAccount(derived: boolean) {
    useAccountsStore().allAccounts = [{ id: 4, type: 'pea', holdings_from_operations: derived } as Account]
    get.mockImplementation(async (path: string) => (path.includes('/operations?') ? { items: [], total: 0 } : []))
  }

  it('the holdings are fetched again when they come from the operations', async () => {
    withAccount(true)
    await useOperationImportStore().undo(record)
    expect(useAssetsStore().fetchAll).toHaveBeenCalled()
    expect(useValuationsStore().fetchAll).toHaveBeenCalled()
  })

  it('manual holdings are left alone', async () => {
    withAccount(false)
    await useOperationImportStore().undo(record)
    expect(useAssetsStore().fetchAll).not.toHaveBeenCalled()
  })
})
