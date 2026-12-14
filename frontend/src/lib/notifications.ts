// What Settings › Notifications shows (#178): its options, and the rules the page follows.
import { ApiError } from '../api/client'
import type { NotificationSettings } from '../api/types'

export const STALE_THRESHOLDS = [30, 60, 90] as const
export const ENVELOPES_APP_ID = 'envelopes'

/** What PUT /notifications/settings takes: the switches and their options. The channels and the
 * e-mail fields are read-only here (the address has its own endpoints). */
export type Editable = Pick<
  NotificationSettings,
  | 'weekly_summary_enabled'
  | 'weekly_summary_day'
  | 'weekly_summary_hour'
  | 'weekly_summary_scope'
  | 'envelope_overspent_enabled'
  | 'stale_valuation_enabled'
  | 'stale_valuation_days'
>

/** The PUT body: the editable fields only. */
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

/** The "nothing is sent" notice: where e-mail could reach you, it says to confirm an address. */
export function noChannelKey(settings: NotificationSettings): 'notifications.noChannel' | 'notifications.noChannelEmail' {
  return settings.email_available && !settings.email_confirmed ? 'notifications.noChannelEmail' : 'notifications.noChannel'
}

export type EmailState = 'unavailable' | 'none' | 'pending' | 'confirmed'

/** The e-mail card: hidden where the server can't send e-mail, else where your address stands. */
export function emailState(settings: NotificationSettings): EmailState {
  if (!settings.email_available) return 'unavailable'
  if (settings.email === null) return 'none'
  return settings.email_confirmed ? 'confirmed' : 'pending'
}

/** The e-mails' language: the app's, English unless it's French. */
export function emailLanguage(locale: string): 'en' | 'fr' {
  return locale.toLowerCase().startsWith('fr') ? 'fr' : 'en'
}

const CODE_REFUSALS: Record<string, string> = {
  wrong_code: 'notifications.email.wrongCode',
  expired: 'notifications.email.expired',
  too_many_attempts: 'notifications.email.tooManyAttempts',
  no_code: 'notifications.email.noCode',
}

/** What to tell you when saving or confirming the address fails, from the server's answer. */
export function emailErrorKey(error: unknown): string {
  if (!(error instanceof ApiError)) return 'notifications.email.failed'
  switch (error.status) {
    case 409:
      return 'notifications.email.unavailable'
    case 429:
      return 'notifications.email.tooSoon'
    case 502:
      return 'notifications.email.notSent'
    case 422:
      return CODE_REFUSALS[error.message] ?? 'notifications.email.invalid'
    default:
      return 'notifications.email.failed'
  }
}

/** Whether a change switches a notification on: the moment to ask the system for permission. */
export function switchesOn(change: Partial<Editable>): boolean {
  return change.weekly_summary_enabled === true || change.envelope_overspent_enabled === true || change.stale_valuation_enabled === true
}

/** The system's permission matters only where the desktop channel can show a notification. */
export function showsDesktopControls(settings: NotificationSettings, inDesktopApp: boolean): boolean {
  return inDesktopApp && settings.channels.includes('desktop')
}

/** "Send a test" shows where a channel can reach you: desktop notifications, or a confirmed e-mail. */
export function showsTestButton(settings: NotificationSettings, inDesktopApp: boolean): boolean {
  return showsDesktopControls(settings, inDesktopApp) || settings.channels.includes('email')
}
