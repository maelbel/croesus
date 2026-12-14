import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { api, ApiError } from '../src/api/client'
import type { NotificationSettings } from '../src/api/types'
import {
  STALE_THRESHOLDS,
  editable,
  hourOptions,
  noChannel,
  showsSummaryScope,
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
}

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

  it('never sends the channels back', () => {
    expect(editable({ ...DEFAULTS, channels: ['desktop'] })).not.toHaveProperty('channels')
  })
})
