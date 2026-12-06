import { useI18n } from 'vue-i18n'
import type { Recurring } from '../api/types'
import { ordinalDay, rhythmParams, scheduleParams } from '../lib/recurring'
import { INTL_LOCALE } from '../lib/format'

/** "Monthly · day 5", "Weekly · Friday", "Yearly · 16 March", in the current language. */
export function useScheduleLabel(): (recurring: Pick<Recurring, 'interval' | 'anchor_day' | 'anchor_month'>) => string {
  const { t, locale } = useI18n()
  return (recurring) => {
    const intl = INTL_LOCALE[locale.value] ?? 'en-US'
    const { key, params } = scheduleParams(recurring, {
      // 1 January 2024 was a Monday, matching the API's weekday 0.
      weekday: (index) => new Intl.DateTimeFormat(intl, { weekday: 'long' }).format(new Date(2024, 0, 1 + index)),
      month: (index) => new Intl.DateTimeFormat(intl, { month: 'long' }).format(new Date(2024, index, 1)),
    })
    return t(key, params)
  }
}

/** A recurring payment's rhythm, short, as the Payees artboard writes it: "Monthly · 12th". */
export function useRhythmLabel(): (recurring: Pick<Recurring, 'interval' | 'anchor_day' | 'anchor_month'>) => string {
  const { t, locale } = useI18n()
  return (recurring) => {
    const intl = INTL_LOCALE[locale.value] ?? 'en-US'
    const { key, params } = rhythmParams(recurring, {
      // 1 January 2024 was a Monday, matching the API's weekday 0.
      weekday: (index) => new Intl.DateTimeFormat(intl, { weekday: 'long', timeZone: 'UTC' }).format(Date.UTC(2024, 0, 1 + index)),
      month: (index) => new Intl.DateTimeFormat(intl, { month: 'short', timeZone: 'UTC' }).format(Date.UTC(2024, index, 1)),
      ordinal: (day) => ordinalDay(day, intl),
    })
    return t(key, params)
  }
}
