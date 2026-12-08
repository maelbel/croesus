import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { api } from '../src/api/client'
import { i18n } from '../src/i18n'
import { pulseEntries } from '../src/lib/pulse'
import { accountGroup } from '../src/lib/accounts'
import { heldWrappers, hiddenCount, toggleHidden, wrapperLines } from '../src/lib/wrappers'
import { useInsightsStore } from '../src/stores/insights'
import type { Insights, PulseItem, WrapperInsight } from '../src/api/types'

vi.mock('../src/api/client', () => ({
  api: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), put: vi.fn(), delete: vi.fn(), postForm: vi.fn() },
}))

beforeEach(() => {
  setActivePinia(createPinia())
  i18n.global.locale.value = 'en'
  vi.clearAllMocks()
})

const wrapper = (key: WrapperInsight['key'], status: WrapperInsight['status'], extra: Partial<WrapperInsight> = {}): WrapperInsight => ({
  key,
  status,
  ceiling: null,
  income_tested: key === 'lep',
  eligible: key === 'lep' ? false : null,
  hidden: false,
  ...extra,
})

const ITEMS = [
  wrapper('livret_a', 'opened'),
  wrapper('ldds', 'opened'),
  wrapper('lep', 'missing', { ceiling: '10000.00', eligible: true }),
  wrapper('pea', 'empty'),
  wrapper('life_insurance', 'missing', { hidden: true }),
  wrapper('per', 'missing'),
]

describe('wrappers you could open', () => {
  it('lists the wrappers not opened, without the hidden ones', () => {
    expect(wrapperLines(ITEMS).map((w) => w.key)).toEqual(['lep', 'pea', 'per'])
    expect(wrapperLines(ITEMS, true).map((w) => w.key)).toEqual(['lep', 'pea', 'life_insurance', 'per'])
  })

  it('names what you have and counts what is hidden', () => {
    expect(heldWrappers(ITEMS)).toEqual(['livret_a', 'ldds'])
    expect(hiddenCount(ITEMS)).toBe(1)
    // An opened wrapper you once hid isn't counted: it isn't listed anyway.
    expect(hiddenCount([wrapper('pea', 'opened', { hidden: true })])).toBe(0)
  })

  it('hides or shows one wrapper, keeping the others', () => {
    expect(toggleHidden(ITEMS, 'per', true)).toEqual(['life_insurance', 'per'])
    expect(toggleHidden(ITEMS, 'life_insurance', false)).toEqual([])
  })

  it('counts a PER as an investment account', () => {
    expect(accountGroup('per')).toBe('investments')
  })

  it('saves choices and keeps the rest of Insights', async () => {
    const store = useInsightsStore()
    store.insights = { investments: { accounts: [] }, ceilings: [], wrappers: { items: ITEMS, per: {} } } as unknown as Insights
    const saved = { items: [wrapper('lep', 'missing', { eligible: false })], per: {} }
    vi.mocked(api.put).mockResolvedValueOnce(saved)
    await store.saveWrappers({ lep_eligible: false })
    expect(api.put).toHaveBeenCalledWith('/insights/wrappers', { lep_eligible: false })
    expect(store.insights?.wrappers).toEqual(saved)
    expect(store.insights?.ceilings).toEqual([])
  })
})

describe('the Pulse hint', () => {
  const hint = (params: PulseItem['params']): PulseItem => ({ id: 'wrapper_unused:lep', kind: 'wrapper_unused', level: 'hint', app: 'insights', params })

  it('says you are eligible for a LEP you have not opened', () => {
    const [entry] = pulseEntries([hint({ wrapper: 'lep', status: 'missing', ceiling: '10000.00' })])
    expect(entry.title).toBe("You're eligible for a LEP and haven't opened one")
    expect(entry.detail).toBe("Up to €10,000.00, its rate set above the Livret A's.")
    expect(entry.to).toEqual({ name: 'insights' })
  })

  it('and in French, for an empty one', () => {
    i18n.global.locale.value = 'fr'
    const [entry] = pulseEntries([hint({ wrapper: 'lep', status: 'empty', ceiling: '10000.00' })])
    expect(entry.title).toBe('Vous êtes éligible au LEP et le vôtre est vide')
  })
})
