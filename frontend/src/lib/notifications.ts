// What Settings › Notifications shows (#178): its options, and the rules the page follows.
import type { NotificationSettings } from '../api/types'

export const STALE_THRESHOLDS = [30, 60, 90] as const
export const ENVELOPES_APP_ID = 'envelopes'

type Editable = Omit<NotificationSettings, 'channels'>

/** The PUT body: everything but the read-only channels. */
export function editable(settings: NotificationSettings): Editable {
  return {
    weekly_summary_enabled: settings.weekly_summary_enabled,
    weekly_summary_day: settings.weekly_summary_day,
    weekly_summary_hour: settings.weekly_summary_hour,
    weekly_summary_scope: settings.weekly_summary_scope,
    envelope_overspent_enabled: settings.envelope_overspent_enabled,
    stale_valuation_enabled: settings.stale_valuation_enabled,
    stale_valuation_days: settings.stale_valuation_days,
  }
}

/** Monday first, as the API counts (0 = Monday), in the app's language. */
export function weekdayOptions(locale: string): { label: string; value: number }[] {
  const format = new Intl.DateTimeFormat(locale, { weekday: 'long', timeZone: 'UTC' })
  // 5 January 2026 is a Monday.
  return Array.from({ length: 7 }, (_, day) => {
    const label = format.format(new Date(Date.UTC(2026, 0, 5 + day)))
    return { label: label.charAt(0).toUpperCase() + label.slice(1), value: day }
  })
}

export function hourOptions(): { label: string; value: number }[] {
  return Array.from({ length: 24 }, (_, hour) => ({ label: `${String(hour).padStart(2, '0')}:00`, value: hour }))
}

/** The Mine / Household choice only shows in a household: outside one, the server uses Mine. */
export function showsSummaryScope(inHousehold: boolean): boolean {
  return inHousehold
}

/** Switching the summary on starts from the view the app shows; switching it off keeps the rest. */
export function toggleSummary(enabled: boolean, appScope: 'mine' | 'household'): Partial<Editable> {
  return enabled ? { weekly_summary_enabled: true, weekly_summary_scope: appScope } : { weekly_summary_enabled: false }
}

/** No channel can send yet: the choices are kept, nothing goes out. */
export function noChannel(settings: NotificationSettings): boolean {
  return settings.channels.length === 0
}

/** Whether a change switches a notification on: the moment to ask the system for permission. */
export function switchesOn(change: Partial<Editable>): boolean {
  return change.weekly_summary_enabled === true || change.envelope_overspent_enabled === true || change.stale_valuation_enabled === true
}

/** "Send a test" and the system's permission matter only where the desktop channel can show it. */
export function showsDesktopControls(settings: NotificationSettings, inDesktopApp: boolean): boolean {
  return inDesktopApp && settings.channels.includes('desktop')
}
