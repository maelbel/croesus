import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { nextTick } from 'vue'
import { api } from '../src/api/client'
import { i18n } from '../src/i18n'
import { canChange, inScope, isMine, tokenSubject } from '../src/lib/sharing'
import { assetsByClassBreakdown, availableSources, listSubtitle, payoffSubtitle, statTileData } from '../src/lib/widgetSources'
import { useAccountsStore } from '../src/stores/accounts'
import { useAuthStore } from '../src/stores/auth'
import { useHouseholdStore } from '../src/stores/household'
import { useInsightsStore } from '../src/stores/insights'
import { useLiabilitiesStore } from '../src/stores/liabilities'
import { useNetWorthStore } from '../src/stores/networth'
import { useScopeStore } from '../src/stores/scope'
import { useValuationsStore } from '../src/stores/valuations'
import type { Account, Household, Liability, Valuation } from '../src/api/types'

// Shared accounts and loans, and the Mine / Household switch (#206).

vi.mock('../src/api/client', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../src/api/client')>()),
  api: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), put: vi.fn(), delete: vi.fn(), postForm: vi.fn() },
}))

const mockedApi = vi.mocked(api)

beforeEach(() => {
  setActivePinia(createPinia())
  i18n.global.locale.value = 'en'
  localStorage.clear()
  vi.clearAllMocks()
  mockedApi.get.mockResolvedValue([])
})

/** A token whose payload names `sub`; only the payload is read. */
function tokenFor(sub: string): string {
  const payload = btoa(JSON.stringify({ sub })).replace(/=+$/, '').replace(/\+/g, '-').replace(/\//g, '_')
  return `header.${payload}.signature`
}

const HOUSEHOLD: Household = {
  id: 1,
  name: null,
  your_role: 'owner',
  members: [
    { user_id: 1, name: 'Alex', role: 'owner', is_you: true },
    { user_id: 2, name: 'Bea', role: 'member', is_you: false },
  ],
  pending_invites: [],
}

function account(id: number, name: string, extra: Partial<Account> = {}): Account {
  return {
    id, name, type: 'checking', currency: 'EUR', institution: null, opened_at: null, savings_kind: null,
    is_emergency_fund: false, emergency_fund_target: null, notes: null, holdings_from_operations: false,
    shared: false, owner: null, read_only: false, created_at: '', updated_at: '', ...extra,
  }
}

function loan(id: number, name: string, extra: Partial<Liability> = {}): Liability {
  return {
    id, name, type: 'mortgage', currency: 'EUR', initial_amount: '1000', remaining_amount: '400', monthly_payment: null,
    interest_rate: null, start_date: null, end_date: null, linked_account_id: null, shared: false, owner: null,
    read_only: false, created_at: '', updated_at: '', ...extra,
  }
}

const BEA = { id: 2, name: 'Bea' }
const MINE = account(1, 'Mine')
const MY_SHARED = account(2, 'Joint', { shared: true })
const BEAS = account(3, "Bea's", { shared: true, owner: BEA, read_only: true })

/** Signed in as `sub` with sign-in on, in a household or not, the household already loaded. */
function signedIn(sub: string, inHousehold: boolean) {
  const auth = useAuthStore()
  auth.authEnabled = true
  auth.setToken(tokenFor(sub))
  const householdStore = useHouseholdStore()
  householdStore.household = inHousehold ? HOUSEHOLD : null
  householdStore.loadedFor = auth.token
}

describe('sharing helpers', () => {
  it("tell yours from another member's item", () => {
    expect([MINE, MY_SHARED, BEAS].map(isMine)).toEqual([true, true, false])
    expect([MINE, MY_SHARED, BEAS].map(canChange)).toEqual([true, true, false])
  })

  it('keep your own items in Mine and everything in Household', () => {
    expect(inScope([MINE, BEAS], false)).toEqual([MINE])
    expect(inScope([MINE, BEAS], true)).toEqual([MINE, BEAS])
  })

  it("read the login a token was issued to, or nothing from a token that isn't one", () => {
    expect(tokenSubject(tokenFor('alex'))).toBe('alex')
    expect(tokenSubject(null)).toBeNull()
    expect(tokenSubject('not-a-token')).toBeNull()
    expect(tokenSubject('a.!!!.b')).toBeNull()
  })
})

describe('the scope store', () => {
  it('stays on Mine outside a household, whatever was chosen', () => {
    signedIn('alex', false)
    const scope = useScopeStore()
    scope.choose('household')

    expect(scope.available).toBe(false)
    expect(scope.scope).toBe('mine')
  })

  it('follows the choice in a household, and keeps it for the next visit', () => {
    signedIn('alex', true)
    useScopeStore().choose('household')
    expect(useScopeStore().scope).toBe('household')

    setActivePinia(createPinia())
    signedIn('alex', true)
    expect(useScopeStore().scope).toBe('household')
  })

  it("doesn't carry one login's choice over to another on the same browser", async () => {
    signedIn('alex', true)
    const scope = useScopeStore()
    scope.choose('household')

    useAuthStore().setToken(tokenFor('bea'))
    await nextTick()
    expect(scope.scope).toBe('mine')

    useAuthStore().setToken(tokenFor('alex'))
    await nextTick()
    expect(scope.scope).toBe('household')
  })

  it('falls back to Mine on leaving the household', () => {
    signedIn('alex', true)
    const scope = useScopeStore()
    scope.choose('household')

    useHouseholdStore().household = null

    expect(scope.scope).toBe('mine')
  })
})

describe('the accounts and loans stores', () => {
  it('fetch everything readable once, and keep `accounts` and `liabilities` yours in either scope', async () => {
    signedIn('alex', true)
    mockedApi.get.mockImplementation(async (path: string) =>
      path.startsWith('/accounts') ? [MINE, MY_SHARED, BEAS] : path.startsWith('/liabilities') ? [loan(5, 'Mine'), loan(6, "Bea's", { owner: BEA, read_only: true })] : [],
    )
    const accounts = useAccountsStore()
    const liabilities = useLiabilitiesStore()
    await Promise.all([accounts.fetchAll(), liabilities.fetchAll()])

    expect(mockedApi.get).toHaveBeenCalledWith('/accounts?scope=household')
    expect(mockedApi.get).toHaveBeenCalledWith('/liabilities?scope=household')
    for (const choice of ['mine', 'household'] as const) {
      useScopeStore().choose(choice)
      expect(accounts.accounts.map((a) => a.id)).toEqual([1, 2])
      expect(liabilities.liabilities.map((l) => l.id)).toEqual([5])
    }
  })

  it("show another member's shared items only in Household", async () => {
    signedIn('alex', true)
    mockedApi.get.mockImplementation(async (path: string) =>
      path.startsWith('/accounts') ? [MINE, BEAS] : path.startsWith('/liabilities') ? [loan(5, 'Mine'), loan(6, "Bea's", { owner: BEA, read_only: true })] : [],
    )
    const accounts = useAccountsStore()
    const liabilities = useLiabilitiesStore()
    await Promise.all([accounts.fetchAll(), liabilities.fetchAll()])

    expect(accounts.visibleAccounts.map((a) => a.id)).toEqual([1])
    expect(liabilities.visibleLiabilities.map((l) => l.id)).toEqual([5])

    useScopeStore().choose('household')
    expect(accounts.visibleAccounts.map((a) => a.id)).toEqual([1, 3])
    expect(liabilities.visibleLiabilities.map((l) => l.id)).toEqual([5, 6])
  })

  it('find a shared item in either scope, as a link to it opens in both', async () => {
    signedIn('alex', true)
    mockedApi.get.mockResolvedValue([MINE, BEAS])
    const accounts = useAccountsStore()
    await accounts.fetchAll()

    expect(accounts.find(3)?.owner).toEqual(BEA)
    expect(accounts.find(99)).toBeUndefined()
  })
})

describe('requests that follow the switch', () => {
  const ZERO = { total_assets: 0, total_liabilities: 0, net_worth: 0 }

  it('net worth sends the scope and is fetched again when it changes', async () => {
    signedIn('alex', true)
    mockedApi.get.mockImplementation(async (path: string) => (path.includes('history') ? [] : ZERO))
    const netWorth = useNetWorthStore()
    await netWorth.fetchAll()
    expect(mockedApi.get).toHaveBeenCalledWith(expect.stringMatching(/^\/dashboard\/net-worth\?currency=\w+&scope=mine$/))

    mockedApi.get.mockClear()
    useScopeStore().choose('household')

    await vi.waitFor(() => {
      expect(mockedApi.get).toHaveBeenCalledWith(expect.stringMatching(/^\/dashboard\/net-worth\?currency=\w+&scope=household$/))
      expect(mockedApi.get).toHaveBeenCalledWith(expect.stringMatching(/^\/dashboard\/net-worth\/history\?currency=\w+&scope=household$/))
    })
  })

  it("keeps only the latest net worth, so a quick flip can't leave the other scope's total", async () => {
    signedIn('alex', true)
    const answers: ((value: unknown) => void)[] = []
    mockedApi.get.mockImplementation((path: string) => new Promise((resolve) => answers.push(() => resolve(path.includes('history') ? [] : { ...ZERO, net_worth: path.includes('household') ? 2 : 1 }))))
    const netWorth = useNetWorthStore()

    const first = netWorth.fetchAll() // Mine
    await vi.waitFor(() => expect(answers).toHaveLength(2)) // Mine's two requests are in flight
    useScopeStore().choose('household')
    await vi.waitFor(() => expect(answers).toHaveLength(4)) // the watcher starts the Household fetch
    answers.slice(2).forEach((answer) => answer(undefined))
    await new Promise((resolve) => setTimeout(resolve))
    answers.slice(0, 2).forEach((answer) => answer(undefined))
    await first

    expect(netWorth.current?.net_worth).toBe(2)
  })

  it('Insights and the benchmark send the scope', async () => {
    signedIn('alex', true)
    useScopeStore().choose('household')
    mockedApi.get.mockResolvedValue({ investments: { accounts: [] }, ceilings: null, wrappers: null })
    const insights = useInsightsStore()

    await insights.fetch()
    await insights.fetchBenchmark(4)

    expect(mockedApi.get).toHaveBeenCalledWith('/insights?scope=household')
    expect(mockedApi.get).toHaveBeenCalledWith('/insights/benchmark?scope=household&account_id=4')
    expect(insights.insights?.ceilings).toBeNull()
  })
})

describe('the first scoped requests after a reload (#215)', () => {
  const ZERO = { total_assets: 0, total_liabilities: 0, net_worth: 0 }
  const netWorthCalls = () => mockedApi.get.mock.calls.map(([path]) => path as string).filter((path) => path.startsWith('/dashboard/net-worth'))

  /** Signed in with sign-in on, Household saved from a previous visit, and `/household` answered
   * only when the returned function is called: with a household, without one, or failing. */
  function reloadedInHousehold() {
    localStorage.setItem('croesus-scope:alex', 'household')
    const auth = useAuthStore()
    auth.authEnabled = true
    auth.setToken(tokenFor('alex'))
    let answer!: (household: Household | null | Error) => void
    const household = new Promise<Household | null | Error>((resolve) => (answer = resolve))
    mockedApi.get.mockImplementation(async (path: string) => {
      if (path === '/household') {
        const result = await household
        if (result instanceof Error) throw result
        return { household: result }
      }
      if (path.startsWith('/insights')) return { investments: { accounts: [] }, ceilings: null, wrappers: null }
      return path.includes('history') ? [] : ZERO
    })
    const loadingHousehold = useHouseholdStore().fetch().catch(() => undefined)
    return async (result: Household | null | Error) => {
      answer(result)
      await loadingHousehold
    }
  }

  it('wait for the household, then ask once for Household', async () => {
    const answerHousehold = reloadedInHousehold()
    const loading = useNetWorthStore().fetchAll()
    await new Promise((resolve) => setTimeout(resolve))
    expect(netWorthCalls()).toEqual([])

    await answerHousehold(HOUSEHOLD)
    await loading
    await new Promise((resolve) => setTimeout(resolve))

    expect(netWorthCalls()).toEqual([
      expect.stringMatching(/^\/dashboard\/net-worth\?currency=\w+&scope=household$/),
      expect.stringMatching(/^\/dashboard\/net-worth\/history\?currency=\w+&scope=household$/),
    ])
  })

  it('ask once for Mine when the login is in no household', async () => {
    const answerHousehold = reloadedInHousehold()
    const loading = useNetWorthStore().fetchAll()
    await answerHousehold(null)
    await loading
    await new Promise((resolve) => setTimeout(resolve))

    expect(netWorthCalls()).toEqual([expect.stringMatching(/scope=mine$/), expect.stringMatching(/scope=mine$/)])
  })

  it("ask once for Mine when /household fails, rather than waiting for ever", async () => {
    const answerHousehold = reloadedInHousehold()
    const loading = useNetWorthStore().fetchAll()
    await answerHousehold(new Error('offline'))
    await loading

    expect(useScopeStore().ready).toBe(true)
    expect(netWorthCalls()).toEqual([expect.stringMatching(/scope=mine$/), expect.stringMatching(/scope=mine$/)])
  })

  it("don't wait with sign-in off", async () => {
    mockedApi.get.mockImplementation(async (path: string) => (path.includes('history') ? [] : ZERO))
    await useNetWorthStore().fetchAll()

    expect(netWorthCalls()).toEqual([expect.stringMatching(/scope=mine$/), expect.stringMatching(/scope=mine$/)])
  })

  it("don't trust the household another login loaded in this tab", async () => {
    signedIn('alex', true)
    useAuthStore().setToken(tokenFor('bea'))

    expect(useScopeStore().ready).toBe(false)
  })

  it('Insights and the benchmark wait too, then ask once for Household', async () => {
    const answerHousehold = reloadedInHousehold()
    const insights = useInsightsStore()
    const loading = Promise.all([insights.fetch(), insights.fetchBenchmark()])
    await new Promise((resolve) => setTimeout(resolve))
    expect(mockedApi.get.mock.calls.filter(([path]) => (path as string).startsWith('/insights'))).toEqual([])

    await answerHousehold(HOUSEHOLD)
    await loading

    expect(mockedApi.get.mock.calls.map(([path]) => path).filter((path) => (path as string).startsWith('/insights'))).toEqual([
      '/insights?scope=household',
      '/insights/benchmark?scope=household',
    ])
  })
})

describe('Dashboard widgets', () => {
  async function loaded() {
    signedIn('alex', true)
    const valuation = (id: number, accountId: number, value: string): Valuation => ({ id, account_id: accountId, date: '2026-01-01', value, note: null, created_at: '' })
    mockedApi.get.mockImplementation(async (path: string) => {
      if (path.startsWith('/accounts')) return [account(1, 'Mine', { is_emergency_fund: true }), account(3, "Bea's", { owner: BEA, read_only: true, shared: true, is_emergency_fund: true, type: 'pea' })]
      if (path.startsWith('/liabilities')) return [loan(5, 'Mine'), loan(6, "Bea's", { owner: BEA, read_only: true, remaining_amount: '600' })]
      if (path.startsWith('/valuations')) return [valuation(1, 1, '100'), valuation(2, 3, '300')]
      return []
    })
    await Promise.all([useAccountsStore().fetchAll(), useLiabilitiesStore().fetchAll(), useValuationsStore().fetchAll()])
  }

  it('count, break down and offer what the switch shows', async () => {
    await loaded()
    expect(listSubtitle('accounts')).toBe('1 item')
    expect(assetsByClassBreakdown().map((s) => s.value)).toEqual([100])
    expect(availableSources('statTile').filter((s) => s.value.startsWith('account:')).map((s) => s.value)).toEqual(['account:1'])

    useScopeStore().choose('household')
    expect(listSubtitle('accounts')).toBe('2 items')
    expect(listSubtitle('liabilities')).toBe('2 items')
    expect(assetsByClassBreakdown().map((s) => s.value)).toEqual([300, 100])
    expect(payoffSubtitle('debt_payoff')).toContain('1,000')
  })

  it("keep the emergency fund your own: it's measured against your spending", async () => {
    await loaded()
    useScopeStore().choose('household')
    expect(statTileData('emergency_fund')?.value).toBe(100)
  })

  it("show a card for another member's shared account in either scope", async () => {
    await loaded()
    expect(statTileData('account:3')?.value).toBe(300)
  })
})
