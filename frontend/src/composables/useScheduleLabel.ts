import { useI18n } from 'vue-i18n'
import type { Recurring } from '../api/types'
import { scheduleParams } from '../lib/recurring'

const INTL_LOCALE: Record<string, string> = { en: 'en-US', fr: 'fr-FR' }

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
