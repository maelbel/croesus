// How a desktop notification reads (#178). The outbox gives the kind and amount-free params; the
// words come from here, in the app's language. A desktop notification is entirely on screen, so
// nothing here may show an amount: the weekly summary says only which way and by what percentage.
import type { OutboxItem } from '../api/types'

export interface DesktopText {
  title: string
  body: string
}

type Translate = (key: string, params?: Record<string, unknown>) => string

/** "up 3.4%", "down 10%" (the sign is the direction), "unchanged"; the direction alone without a percentage. */
export function change(direction: unknown, percent: unknown, t: Translate, locale: string): string {
  if (direction === 'flat') return t('notifications.desktop.flat')
  const key = direction === 'down' ? 'down' : 'up'
  if (percent === null || percent === undefined) return t(`notifications.desktop.${key}`)
  const value = new Intl.NumberFormat(locale, { maximumFractionDigits: 1 }).format(Math.abs(Number(percent)))
  return t(`notifications.desktop.${key}By`, { percent: value })
}

/** The words of an outbox item, or null for a kind this version doesn't know (it's marked shown anyway). */
export function desktopText(item: OutboxItem, t: Translate, locale: string): DesktopText | null {
  const p = item.params
  switch (item.kind) {
    case 'weekly_summary':
      return {
        title: t(p.scope === 'household' ? 'notifications.desktop.weeklyHouseholdTitle' : 'notifications.desktop.weeklyTitle'),
        body: t('notifications.desktop.weeklyBody', {
          week: change(p.week_direction, p.week_percent, t, locale),
          month: change(p.month_direction, p.month_percent, t, locale),
        }),
      }
    case 'envelope_overspent':
      return {
        title: t('notifications.desktop.overspentTitle', { name: p.envelope_name }),
        body: t('notifications.desktop.overspentBody'),
      }
    case 'stale_valuation':
      return {
        title: t('notifications.desktop.staleTitle', { name: p.account_name, days: p.threshold }),
        body: t('notifications.desktop.staleBody'),
      }
    case 'test':
      return { title: t('notifications.desktop.testTitle'), body: t('notifications.desktop.testBody') }
    default:
      return null
  }
}
