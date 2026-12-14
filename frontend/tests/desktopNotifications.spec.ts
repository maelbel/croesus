import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { isPermissionGranted, requestPermission, sendNotification } from '@tauri-apps/plugin-notification'
import { api } from '../src/api/client'
import type { NotificationSettings, OutboxItem } from '../src/api/types'
import { i18n } from '../src/i18n'
import { change, desktopText } from '../src/lib/desktopNotifications'
import { showsDesktopControls, switchesOn } from '../src/lib/notifications'
import { OUTBOX_CHECK_MS, useDesktopNotifications } from '../src/composables/useDesktopNotifications'

vi.mock('@tauri-apps/plugin-notification', () => ({
  isPermissionGranted: vi.fn(),
  requestPermission: vi.fn(),
  sendNotification: vi.fn(),
}))
vi.mock('../src/api/client', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../src/api/client')>()),
  api: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), put: vi.fn(), delete: vi.fn(), postForm: vi.fn() },
}))

const item = (id: number, kind: string, params: OutboxItem['params'] = {}): OutboxItem => ({
  id, kind, params, created_at: '2026-11-04T09:00:00',
})

const OUTBOX = [
  item(1, 'stale_valuation', { account_id: 3, account_name: 'Livret A', threshold: 60 }),
  item(2, 'envelope_overspent', { envelope_id: 5, envelope_name: 'Restaurants' }),
]

function words(i: OutboxItem, locale = 'en') {
  i18n.global.locale.value = locale as 'en' | 'fr'
  const { t } = i18n.global
  return desktopText(i, (key, params) => t(key, params ?? {}), locale)
}

beforeEach(() => {
  vi.clearAllMocks()
  i18n.global.locale.value = 'en'
  vi.mocked(isPermissionGranted).mockResolvedValue(true)
  vi.mocked(api.get).mockResolvedValue(OUTBOX)
  vi.mocked(api.post).mockResolvedValue(undefined)
})

afterEach(() => {
  useDesktopNotifications().stop()
  vi.useRealTimers()
})

describe('the words of a desktop notification', () => {
  it('name the account and the threshold, or the envelope', () => {
    expect(words(OUTBOX[0])).toEqual({
      title: "Livret A hasn't been valued for 60 days",
      body: 'Record its current value to keep your net worth up to date.',
    })
    expect(words(OUTBOX[1])?.title).toBe('Restaurants is overspent this month')
  })

  it('give the weekly summary as directions and percentages', () => {
    const summary = item(3, 'weekly_summary', {
      scope: 'mine', week_direction: 'up', week_percent: '3.4', month_direction: 'down', month_percent: '-10.0',
    })
    expect(words(summary)).toEqual({
      title: 'Your weekly summary',
      body: 'Net worth up 3.4% this week, down 10% this month.',
    })
    expect(words(summary, 'fr')?.body).toBe('Patrimoine net en hausse de 3,4 % cette semaine, en baisse de 10 % ce mois-ci.')
  })

  it("say whose summary it is in a household, and leave out a percentage that means nothing", () => {
    const summary = item(3, 'weekly_summary', {
      scope: 'household', week_direction: 'up', week_percent: null, month_direction: 'flat', month_percent: '0.0',
    })
    expect(words(summary)).toEqual({ title: "Your household's weekly summary", body: 'Net worth up this week, unchanged this month.' })
  })

  it('never show an amount', () => {
    const t = (key: string) => key
    expect(change('up', '1234.5', t, 'en')).toBe('notifications.desktop.upBy')
    for (const i of [...OUTBOX, item(4, 'test')]) {
      for (const text of Object.values(words(i) ?? {})) expect(text).not.toMatch(/€|\$|£|\d+[.,]\d{2}/)
    }
  })

  it('skip a kind this version does not know', () => {
    expect(words(item(9, 'something_new'))).toBeNull()
  })
})

describe('reading the outbox', () => {
  it('shows every waiting item, then marks them shown', async () => {
    expect(await useDesktopNotifications().checkNow()).toBe(2)
    expect(sendNotification).toHaveBeenCalledTimes(2)
    expect(sendNotification).toHaveBeenCalledWith({
      title: "Livret A hasn't been valued for 60 days",
      body: 'Record its current value to keep your net worth up to date.',
    })
    expect(api.post).toHaveBeenCalledWith('/notifications/outbox/shown', { ids: [1, 2] })
  })

  it('marks an unknown kind shown without showing it', async () => {
    vi.mocked(api.get).mockResolvedValue([item(7, 'something_new')])
    expect(await useDesktopNotifications().checkNow()).toBe(0)
    expect(sendNotification).not.toHaveBeenCalled()
    expect(api.post).toHaveBeenCalledWith('/notifications/outbox/shown', { ids: [7] })
  })

  it('leaves the items waiting while the system blocks notifications', async () => {
    vi.mocked(isPermissionGranted).mockResolvedValue(false)
    const desktop = useDesktopNotifications()
    expect(await desktop.checkNow()).toBe(0)
    expect(api.get).not.toHaveBeenCalled()
    expect(api.post).not.toHaveBeenCalled()
    expect(desktop.permission.value).toBe('denied')
  })

  it('does nothing more with an empty outbox', async () => {
    vi.mocked(api.get).mockResolvedValue([])
    expect(await useDesktopNotifications().checkNow()).toBe(0)
    expect(api.post).not.toHaveBeenCalled()
  })

  it('shares a check already running instead of showing twice', async () => {
    const desktop = useDesktopNotifications()
    await Promise.all([desktop.checkNow(), desktop.checkNow()])
    expect(api.get).toHaveBeenCalledTimes(1)
    expect(sendNotification).toHaveBeenCalledTimes(2)
  })

  it('checks at start and every few minutes, until stopped', async () => {
    vi.useFakeTimers()
    const desktop = useDesktopNotifications()
    desktop.start()
    desktop.start() // a second start doesn't add a timer
    await vi.advanceTimersByTimeAsync(0)
    expect(api.get).toHaveBeenCalledTimes(1)
    await vi.advanceTimersByTimeAsync(OUTBOX_CHECK_MS)
    expect(api.get).toHaveBeenCalledTimes(2)
    desktop.stop()
    await vi.advanceTimersByTimeAsync(OUTBOX_CHECK_MS * 3)
    expect(api.get).toHaveBeenCalledTimes(2)
  })
})

describe('permission', () => {
  it('is asked for only when not already granted', async () => {
    const desktop = useDesktopNotifications()
    expect(await desktop.askPermission()).toBe(true)
    expect(requestPermission).not.toHaveBeenCalled()

    vi.mocked(isPermissionGranted).mockResolvedValue(false)
    vi.mocked(requestPermission).mockResolvedValue('denied')
    expect(await desktop.askPermission()).toBe(false)
    expect(desktop.permission.value).toBe('denied')
  })

  it('is asked for when a notification is switched on, not off', () => {
    expect(switchesOn({ stale_valuation_enabled: true })).toBe(true)
    expect(switchesOn({ weekly_summary_enabled: true, weekly_summary_scope: 'mine' })).toBe(true)
    expect(switchesOn({ envelope_overspent_enabled: false })).toBe(false)
    expect(switchesOn({ stale_valuation_days: 30 })).toBe(false)
  })
})

describe('Settings', () => {
  const settings = (channels: string[]) => ({ channels }) as NotificationSettings

  it('offer "Send a test" only in the desktop app with its channel', () => {
    expect(showsDesktopControls(settings(['desktop']), true)).toBe(true)
    expect(showsDesktopControls(settings(['desktop']), false)).toBe(false)
    expect(showsDesktopControls(settings([]), true)).toBe(false)
  })
})
