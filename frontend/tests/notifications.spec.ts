import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { api, ApiError } from '../src/api/client'
import type { NotificationSettings } from '../src/api/types'
import en from '../src/locales/en'
import fr from '../src/locales/fr'
import {
  STALE_THRESHOLDS,
  editable,
  emailErrorKey,
  emailLanguage,
  emailState,
  hourOptions,
  noChannel,
  noChannelKey,
  showsSummaryScope,
  showsTestButton,
  toggleSummary,
  weekdayOptions,
} from '../src/lib/notifications'
import { useNotificationsStore } from '../src/stores/notifications'

vi.mock('../src/api/client', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../src/api/client')>()),
  api: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), put: vi.fn(), delete: vi.fn(), postForm: vi.fn() },
}))

const DEFAULTS: NotificationSettings = {
  weekly_summary_enabled: false,
  weekly_summary_day: 0,
  weekly_summary_hour: 8,
  weekly_summary_scope: 'mine',
  envelope_overspent_enabled: false,
  stale_valuation_enabled: false,
  stale_valuation_days: 60,
  channels: [],
  email_available: false,
  email: null,
  email_confirmed: false,
  email_language: 'en',
}

/** A server that can send e-mail, with alice's address in each state. */
const EMAIL = { ...DEFAULTS, email_available: true }
const PENDING = { ...EMAIL, email: 'alice@example.com' }
const CONFIRMED = { ...PENDING, email_confirmed: true, channels: ['email'] }

beforeEach(() => {
  setActivePinia(createPinia())
  vi.clearAllMocks()
})

describe('the notifications store', () => {
  it('loads your settings, every notification off', async () => {
    vi.mocked(api.get).mockResolvedValue(DEFAULTS)
    const store = useNotificationsStore()
    await store.fetch()
    expect(api.get).toHaveBeenCalledWith('/notifications/settings')
    expect(store.settings).toEqual(DEFAULTS)
  })

  it('saves the whole choice, without the read-only channels', async () => {
    const store = useNotificationsStore()
    store.settings = { ...DEFAULTS, channels: ['email'] }
    vi.mocked(api.put).mockResolvedValue({ ...DEFAULTS, stale_valuation_enabled: true, channels: ['email'] })
    await store.save({ stale_valuation_enabled: true })
    expect(api.put).toHaveBeenCalledWith('/notifications/settings', editable({ ...DEFAULTS, stale_valuation_enabled: true }))
    expect(vi.mocked(api.put).mock.calls[0][1]).not.toHaveProperty('channels')
    expect(store.settings?.stale_valuation_enabled).toBe(true)
  })

  it('shows a change at once, and undoes it when the server refuses', async () => {
    const store = useNotificationsStore()
    store.settings = DEFAULTS
    let refuse!: (error: Error) => void
    vi.mocked(api.put).mockReturnValue(new Promise((_, reject) => (refuse = reject)))
    const saving = store.save({ envelope_overspent_enabled: true })
    expect(store.settings?.envelope_overspent_enabled).toBe(true)
    refuse(new ApiError(422, 'nope'))
    await expect(saving).rejects.toThrow()
    expect(store.settings).toEqual(DEFAULTS)
  })

  it('saves nothing before the settings are loaded', async () => {
    await useNotificationsStore().save({ weekly_summary_enabled: true })
    expect(api.put).not.toHaveBeenCalled()
  })
})

describe('the weekly summary', () => {
  it('starts from the view the app shows when switched on', () => {
    expect(toggleSummary(true, 'household')).toEqual({ weekly_summary_enabled: true, weekly_summary_scope: 'household' })
    expect(toggleSummary(true, 'mine')).toEqual({ weekly_summary_enabled: true, weekly_summary_scope: 'mine' })
  })

  it('keeps its scope when switched off', () => {
    expect(toggleSummary(false, 'mine')).toEqual({ weekly_summary_enabled: false })
  })

  it('offers Mine / Household only in a household', () => {
    expect(showsSummaryScope(true)).toBe(true)
    expect(showsSummaryScope(false)).toBe(false)
  })

  it('lists the days Monday first, as the API counts them, in the app language', () => {
    expect(weekdayOptions('en').map((d) => d.label)).toEqual([
      'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday',
    ])
    expect(weekdayOptions('fr')[0]).toEqual({ label: 'Lundi', value: 0 })
    expect(weekdayOptions('en')[6].value).toBe(6)
  })

  it('lists every hour', () => {
    const hours = hourOptions()
    expect(hours).toHaveLength(24)
    expect([hours[0], hours[8], hours[23]]).toEqual([
      { label: '00:00', value: 0 },
      { label: '08:00', value: 8 },
      { label: '23:00', value: 23 },
    ])
  })
})

describe('the page', () => {
  it('says nothing is sent while no channel is set up', () => {
    expect(noChannel(DEFAULTS)).toBe(true)
    expect(noChannel({ ...DEFAULTS, channels: ['email'] })).toBe(false)
  })

  it('offers the 30, 60 and 90-day thresholds the API accepts', () => {
    expect(STALE_THRESHOLDS).toEqual([30, 60, 90])
  })

  it('never sends the channels or the e-mail fields back', () => {
    expect(Object.keys(editable({ ...CONFIRMED, email_language: 'fr' })).sort()).toEqual([
      'envelope_overspent_enabled', 'stale_valuation_days', 'stale_valuation_enabled', 'weekly_summary_day',
      'weekly_summary_enabled', 'weekly_summary_hour', 'weekly_summary_scope',
    ])
  })

  it('says to confirm an address where e-mail could reach you', () => {
    expect(noChannelKey(DEFAULTS)).toBe('notifications.noChannel')
    expect(noChannelKey(EMAIL)).toBe('notifications.noChannelEmail')
    expect(noChannelKey(PENDING)).toBe('notifications.noChannelEmail')
    expect(noChannelKey(CONFIRMED)).toBe('notifications.noChannel')
  })

  it.each([
    ['in the desktop app', { ...DEFAULTS, channels: ['desktop'] }, true, true],
    ['with a confirmed address', CONFIRMED, false, true],
    ['with an address waiting for its code', PENDING, false, false],
    ['with no channel', DEFAULTS, false, false],
    ['with desktop listed outside the desktop app', { ...DEFAULTS, channels: ['desktop'] }, false, false],
  ])('offers "Send a test" %s: %s', (_, settings, inDesktopApp, expected) => {
    expect(showsTestButton(settings, inDesktopApp)).toBe(expected)
  })
})

describe('the e-mail card', () => {
  it('shows where your address stands', () => {
    expect(emailState(DEFAULTS)).toBe('unavailable')
    expect(emailState(EMAIL)).toBe('none')
    expect(emailState(PENDING)).toBe('pending')
    expect(emailState(CONFIRMED)).toBe('confirmed')
  })

  it("is hidden where the server can't send e-mail, even with an address saved", () => {
    expect(emailState({ ...CONFIRMED, email_available: false })).toBe('unavailable')
  })

  it.each([
    ['fr', 'fr'], ['fr-FR', 'fr'], ['FR', 'fr'], ['en', 'en'], ['en-GB', 'en'], ['de', 'en'],
  ])('writes e-mails for the %s app in %s', (locale, expected) => {
    expect(emailLanguage(locale)).toBe(expected)
  })

  it.each([
    [new ApiError(409, 'no'), 'notifications.email.unavailable'],
    [new ApiError(429, 'soon'), 'notifications.email.tooSoon'],
    [new ApiError(502, 'down'), 'notifications.email.notSent'],
    [new ApiError(422, 'wrong_code'), 'notifications.email.wrongCode'],
    [new ApiError(422, 'expired'), 'notifications.email.expired'],
    [new ApiError(422, 'too_many_attempts'), 'notifications.email.tooManyAttempts'],
    [new ApiError(422, 'no_code'), 'notifications.email.noCode'],
    [new ApiError(422, '[object Object]'), 'notifications.email.invalid'],
    [new ApiError(500, 'boom'), 'notifications.email.failed'],
    [new TypeError('Failed to fetch'), 'notifications.email.failed'],
  ])('words %s as %s', (error, key) => {
    expect(emailErrorKey(error)).toBe(key)
  })

  it('has every message in English and French', () => {
    expect(Object.keys(fr.notifications.email).sort()).toEqual(Object.keys(en.notifications.email).sort())
    expect(fr.notifications.noChannelEmail).toBeTruthy()
    for (const key of ['unavailable', 'tooSoon', 'notSent', 'invalid', 'wrongCode', 'expired', 'tooManyAttempts',
      'noCode', 'failed'] as const) {
      expect(en.notifications.email[key]).toBeTruthy()
    }
  })
})

describe('the e-mail address in the store', () => {
  it('saves it, then reloads the settings', async () => {
    const store = useNotificationsStore()
    store.settings = EMAIL
    vi.mocked(api.put).mockResolvedValue({ code_sent: true })
    vi.mocked(api.get).mockResolvedValue(PENDING)
    expect(await store.saveEmail('alice@example.com', 'fr')).toBe(true)
    expect(api.put).toHaveBeenCalledWith('/notifications/email', { email: 'alice@example.com', language: 'fr' })
    expect(api.get).toHaveBeenCalledWith('/notifications/settings')
    expect(store.settings).toEqual(PENDING)
  })

  it('says when no code was sent (a confirmed address changing language)', async () => {
    const store = useNotificationsStore()
    vi.mocked(api.put).mockResolvedValue({ code_sent: false })
    vi.mocked(api.get).mockResolvedValue({ ...CONFIRMED, email_language: 'fr' })
    expect(await store.saveEmail('alice@example.com', 'fr')).toBe(false)
  })

  it('confirms it with the code', async () => {
    const store = useNotificationsStore()
    store.settings = PENDING
    vi.mocked(api.post).mockResolvedValue(undefined)
    vi.mocked(api.get).mockResolvedValue(CONFIRMED)
    await store.confirmEmail('012345')
    expect(api.post).toHaveBeenCalledWith('/notifications/email/confirm', { code: '012345' })
    expect(store.settings).toEqual(CONFIRMED)
  })

  it('removes it', async () => {
    const store = useNotificationsStore()
    store.settings = CONFIRMED
    vi.mocked(api.delete).mockResolvedValue(undefined)
    vi.mocked(api.get).mockResolvedValue(EMAIL)
    await store.removeEmail()
    expect(api.delete).toHaveBeenCalledWith('/notifications/email')
    expect(store.settings).toEqual(EMAIL)
  })

  it.each([
    ['saving', (store: ReturnType<typeof useNotificationsStore>) => store.saveEmail('alice@example.com', 'en'), 'put'],
    ['confirming', (store: ReturnType<typeof useNotificationsStore>) => store.confirmEmail('000000'), 'post'],
    ['removing', (store: ReturnType<typeof useNotificationsStore>) => store.removeEmail(), 'delete'],
  ] as const)('leaves the settings as they were when %s fails', async (_, action, method) => {
    const store = useNotificationsStore()
    store.settings = PENDING
    vi.mocked(api[method]).mockRejectedValue(new ApiError(422, 'wrong_code'))
    await expect(action(store)).rejects.toThrow('wrong_code')
    expect(api.get).not.toHaveBeenCalled()
    expect(store.settings).toEqual(PENDING)
  })
})
