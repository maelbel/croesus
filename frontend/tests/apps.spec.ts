import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { api } from '../src/api/client'
import { useAppsStore } from '../src/stores/apps'
import { appForPath, buildNavLinks, isWidgetHidden, mergeHiddenWidgets, widgetAppId } from '../src/lib/apps'
import type { AppInfo, Widget } from '../src/api/types'

vi.mock('../src/api/client', () => ({
  api: {
    get: vi.fn(),
    post: vi.fn(),
    patch: vi.fn(),
    delete: vi.fn(),
  },
}))

const mockedApi = vi.mocked(api)

function app(id: string, route: string, overrides: Partial<AppInfo> = {}): AppInfo {
  return {
    id,
    name: id,
    icon: `i-lucide-${id}`,
    route,
    order: 0,
    provides: [],
    uses: [],
    can_hide: true,
    enabled: true,
    ...overrides,
  }
}

const APPS = [
  app('dashboard', '/', { can_hide: false }),
  app('accounts', '/accounts', { can_hide: false }),
  app('liabilities', '/liabilities'),
  app('envelopes', '/envelopes'),
]

function widget(id: string, type: Widget['type'], source?: string): Widget {
  return { id, type, source, x: 0, y: 0, w: 2, h: 1 }
}

beforeEach(() => {
  vi.clearAllMocks()
  setActivePinia(createPinia())
})

describe('buildNavLinks', () => {
  it('lists enabled apps in the server order, with labels and counts from the callers', () => {
    const apps = APPS.map((a) => (a.id === 'liabilities' ? { ...a, enabled: false } : a))

    const links = buildNavLinks(apps, (a) => a.id.toUpperCase(), (a) => (a.id === 'accounts' ? 3 : null))

    expect(links).toEqual([
      { label: 'DASHBOARD', to: '/', icon: 'i-lucide-dashboard', count: null },
      { label: 'ACCOUNTS', to: '/accounts', icon: 'i-lucide-accounts', count: 3 },
      { label: 'ENVELOPES', to: '/envelopes', icon: 'i-lucide-envelopes', count: null },
    ])
  })
})

describe('appForPath', () => {
  it('matches an app route and its sub-pages', () => {
    expect(appForPath(APPS, '/liabilities')?.id).toBe('liabilities')
    expect(appForPath(APPS, '/liabilities/4')?.id).toBe('liabilities')
  })

  it("doesn't let the root route claim every page, or a prefix claim a different route", () => {
    expect(appForPath(APPS, '/')?.id).toBe('dashboard')
    expect(appForPath(APPS, '/settings')).toBeNull()
    expect(appForPath(APPS, '/accountsx')).toBeNull()
  })
})

describe('dashboard widgets of hidden apps', () => {
  const layout = [
    widget('nw', 'statTile', 'net_worth'),
    widget('debt', 'statTile', 'total_debt'),
    widget('loan', 'statTile', 'liability:4'),
    widget('legacy', 'liabilitiesVsAssets'),
    widget('env', 'list', 'envelopes'),
    widget('acc', 'trendChart', 'account:2'),
  ]

  it('maps each widget to the app it shows', () => {
    expect(layout.map(widgetAppId)).toEqual([null, 'liabilities', 'liabilities', 'liabilities', 'envelopes', null])
  })

  it('hides only the widgets of hidden apps', () => {
    const hidden = new Set(['liabilities'])
    expect(layout.filter((w) => !isWidgetHidden(w, hidden)).map((w) => w.id)).toEqual(['nw', 'env', 'acc'])
  })

  it('keeps hidden widgets when saving the visible ones', () => {
    const hidden = new Set(['envelopes'])
    const visibleAfterEdit = [widget('nw', 'statTile', 'net_worth')]

    expect(mergeHiddenWidgets(visibleAfterEdit, layout, hidden).map((w) => w.id)).toEqual(['nw', 'env'])
  })
})

describe('useAppsStore', () => {
  it('fetchAll loads the apps and marks them loaded', async () => {
    mockedApi.get.mockResolvedValue(APPS)
    const store = useAppsStore()

    await store.fetchAll()

    expect(mockedApi.get).toHaveBeenCalledWith('/apps')
    expect(store.loaded).toBe(true)
    expect(store.enabledApps.map((a) => a.id)).toEqual(['dashboard', 'accounts', 'liabilities', 'envelopes'])
  })

  it('setEnabled saves through the API and updates hidden apps and pages', async () => {
    mockedApi.get.mockResolvedValue(APPS)
    const store = useAppsStore()
    await store.fetchAll()
    mockedApi.patch.mockResolvedValue({ ...APPS[3], enabled: false })

    await store.setEnabled('envelopes', false)

    expect(mockedApi.patch).toHaveBeenCalledWith('/apps/envelopes', { enabled: false })
    expect([...store.hiddenAppIds]).toEqual(['envelopes'])
    expect(store.isPathHidden('/envelopes/2')).toBe(true)
    expect(store.isPathHidden('/accounts')).toBe(false)
  })

  it('keeps the previous state if saving fails', async () => {
    mockedApi.get.mockResolvedValue(APPS)
    const store = useAppsStore()
    await store.fetchAll()
    mockedApi.patch.mockRejectedValue(new Error('offline'))

    await expect(store.setEnabled('envelopes', false)).rejects.toThrow('offline')
    expect(store.hiddenAppIds.size).toBe(0)
  })
})
