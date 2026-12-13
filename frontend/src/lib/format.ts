import { i18n } from '../i18n'
import { useAmountsStore } from '../stores/amounts'
import { useCurrencyStore } from '../stores/currency'
import type { Currency } from '../api/types'

export const INTL_LOCALE: Record<string, string> = { en: 'en-US', fr: 'fr-FR' }

export function intlLocale(): string {
  return INTL_LOCALE[i18n.global.locale.value] ?? 'en-US'
}

const currencyFormatters = new Map<string, Intl.NumberFormat>()
function currencyFormatter(currency?: Currency): Intl.NumberFormat {
  const code = currency ?? useCurrencyStore().referenceCurrency
  const locale = intlLocale()
  const key = `${locale}:${code}`
  let formatter = currencyFormatters.get(key)
  if (!formatter) {
    formatter = new Intl.NumberFormat(locale, { style: 'currency', currency: code })
    currencyFormatters.set(key, formatter)
  }
  return formatter
}

const percentFormatters = new Map<string, Intl.NumberFormat>()
function percentFormatter(): Intl.NumberFormat {
  const locale = intlLocale()
  let formatter = percentFormatters.get(locale)
  if (!formatter) {
    formatter = new Intl.NumberFormat(locale, {
      style: 'percent',
      minimumFractionDigits: 1,
      maximumFractionDigits: 1,
      signDisplay: 'always',
    })
    percentFormatters.set(locale, formatter)
  }
  return formatter
}

const dateFormatters = new Map<string, Intl.DateTimeFormat>()
function dateFormatter(): Intl.DateTimeFormat {
  const locale = intlLocale()
  let formatter = dateFormatters.get(locale)
  if (!formatter) {
    formatter = new Intl.DateTimeFormat(locale, { day: 'numeric', month: 'short', year: 'numeric' })
    dateFormatters.set(locale, formatter)
  }
  return formatter
}

/** What stands for an amount while amounts are hidden (#176). */
export const HIDDEN_AMOUNT = '••••'

const NUMBER_PARTS = new Set<Intl.NumberFormatPartTypes>(['integer', 'group', 'decimal', 'fraction', 'minusSign', 'plusSign'])

/** The amount as `formatter` writes it, or, while amounts are hidden, the same with its figures
 * (and sign) replaced by dots: the currency symbol keeps its place for the locale ("•••• €",
 * "€••••"). */
function formatAmount(formatter: Intl.NumberFormat, value: number): string {
  if (!useAmountsStore().hidden) return formatter.format(value)
  let dotted = false
  return formatter
    .formatToParts(value)
    .map((part) => {
      if (!NUMBER_PARTS.has(part.type)) return part.value
      // The dots go where the figures start; the sign goes too, so "−€6.40" is "€••••".
      if (dotted || part.type !== 'integer') return ''
      dotted = true
      return HIDDEN_AMOUNT
    })
    .join('')
}

export function formatCurrency(value: number | string, currency?: Currency): string {
  return formatAmount(currencyFormatter(currency), Number(value))
}

const currencyRoundedFormatters = new Map<string, Intl.NumberFormat>()
function currencyRoundedFormatter(currency?: Currency): Intl.NumberFormat {
  const code = currency ?? useCurrencyStore().referenceCurrency
  const locale = intlLocale()
  const key = `${locale}:${code}`
  let formatter = currencyRoundedFormatters.get(key)
  if (!formatter) {
    formatter = new Intl.NumberFormat(locale, { style: 'currency', currency: code, maximumFractionDigits: 0 })
    currencyRoundedFormatters.set(key, formatter)
  }
  return formatter
}

/** Whole-unit currency, no cents — for chart annotations (axis labels, hover tooltips) where
 * exact-to-the-cent precision only adds visual noise a glance doesn't need. */
export function formatCurrencyRounded(value: number | string, currency?: Currency): string {
  return formatAmount(currencyRoundedFormatter(currency), Number(value))
}

/** An amount with its sign, as the design writes it: "+€2,450.00", "−€6.40" (a true minus sign). */
export function formatSignedCurrency(value: number, currency?: Currency): string {
  const formatted = formatAmount(currencyFormatter(currency), Math.abs(value))
  if (useAmountsStore().hidden) return formatted
  if (value > 0) return `+${formatted}`
  if (value < 0) return `−${formatted}`
  return formatted
}

export function formatPercent(ratio: number): string {
  return percentFormatter().format(ratio)
}

/** An already-in-percent number (e.g. an interest_rate of 2.01 means "2.01%"), not a 0-1 ratio. */
export function formatRate(percent: number): string {
  return `${percent.toFixed(2)}%`
}

export function formatDate(value: string): string {
  return dateFormatter().format(new Date(value))
}

export function deltaColorClass(value: number | null): string {
  if (value === null || value === 0) return 'text-muted'
  return value > 0 ? 'text-primary' : 'text-rust'
}

const monthFormatters = new Map<string, Intl.DateTimeFormat>()

/** A month's name from any of its days (YYYY-MM-DD), e.g. "October". */
export function formatMonth(value: string): string {
  const locale = intlLocale()
  let formatter = monthFormatters.get(locale)
  if (!formatter) {
    // UTC: the date string is a calendar day, so a timezone west of UTC mustn't roll the 1st back.
    formatter = new Intl.DateTimeFormat(locale, { month: 'long', timeZone: 'UTC' })
    monthFormatters.set(locale, formatter)
  }
  return formatter.format(new Date(`${value.slice(0, 10)}T00:00:00Z`))
}

const shareFormatters = new Map<string, Intl.NumberFormat>()

/** A plain share, 0-1, as a whole percentage without a sign (e.g. 0.2325 → "23%"), where
 * formatPercent shows a change. */
export function formatShare(ratio: number): string {
  const locale = intlLocale()
  let formatter = shareFormatters.get(locale)
  if (!formatter) {
    formatter = new Intl.NumberFormat(locale, { style: 'percent', maximumFractionDigits: 0 })
    shareFormatters.set(locale, formatter)
  }
  return formatter.format(ratio)
}

const dayMonthFormatters = new Map<string, Intl.DateTimeFormat>()

/** A calendar day without its year (YYYY-MM-DD → "Dec 8"), for lists of the coming days. */
export function formatDayMonth(value: string): string {
  const locale = intlLocale()
  let formatter = dayMonthFormatters.get(locale)
  if (!formatter) {
    formatter = new Intl.DateTimeFormat(locale, { day: 'numeric', month: 'short', timeZone: 'UTC' })
    dayMonthFormatters.set(locale, formatter)
  }
  return formatter.format(new Date(`${value.slice(0, 10)}T00:00:00Z`))
}

// Calendar days (YYYY-MM-DD) are read in UTC, so a timezone west of UTC can't roll them back a day.
const calendarFormatters = new Map<string, Intl.DateTimeFormat>()
function calendarFormat(value: string, key: string, options: Intl.DateTimeFormatOptions): string {
  const locale = intlLocale()
  let formatter = calendarFormatters.get(`${locale}:${key}`)
  if (!formatter) {
    formatter = new Intl.DateTimeFormat(locale, { ...options, timeZone: 'UTC' })
    calendarFormatters.set(`${locale}:${key}`, formatter)
  }
  return formatter.format(new Date(`${value.slice(0, 10)}T00:00:00Z`))
}

/** A day with its weekday, as the design writes it: "Mon 3 Nov" (day before month, no comma, in
 * English too), "lun. 3 nov." in French. Heads a day's transactions and the transaction panel. */
export function formatDayHeading(value: string): string {
  const locale = intlLocale() === 'en-US' ? 'en-GB' : intlLocale()
  const formatter = new Intl.DateTimeFormat(locale, { weekday: 'short', day: 'numeric', month: 'short', timeZone: 'UTC' })
  return formatter.format(new Date(`${value.slice(0, 10)}T00:00:00Z`))
}

/** A calendar day as the design writes it in a sentence, day before month: "Monday 3 November",
 * "27 Nov" with `short` (English too); "lundi 3 novembre", "27 nov." in French. */
export function formatDesignDay(value: string, { short = false } = {}): string {
  const locale = intlLocale() === 'en-US' ? 'en-GB' : intlLocale()
  const options: Intl.DateTimeFormatOptions = short
    ? { day: 'numeric', month: 'short', timeZone: 'UTC' }
    : { weekday: 'long', day: 'numeric', month: 'long', timeZone: 'UTC' }
  const formatted = new Intl.DateTimeFormat(locale, options).format(new Date(`${value.slice(0, 10)}T00:00:00Z`))
  // British English shortens September to "Sept"; the design keeps every month to three letters.
  return short && locale === 'en-GB' ? formatted.replace('Sept', 'Sep') : formatted
}

/** A chart axis label, as the design writes them: "3 Nov" over a short span; over a longer one the
 * month, with its year at either end of the axis ("Nov 2025", "Feb", …, "Nov 2026"). */
export function formatAxisDate(value: string, { span, edge }: { span: 'days' | 'months'; edge: boolean }): string {
  if (span === 'days') return formatDesignDay(value, { short: true })
  return edge ? calendarFormat(value, 'shortMonthYear', { month: 'short', year: 'numeric' }) : formatShortMonth(value)
}

/** A calendar day's short weekday: "Wed", "mer.". */
export function formatShortWeekday(value: string): string {
  return calendarFormat(value, 'shortWeekday', { weekday: 'short' })
}

/** The time of day of an API timestamp (naive, UTC): "15:00". */
export function formatTime(timestamp: string): string {
  const utc = /(?:[zZ]|[+-]\d\d:?\d\d)$/.test(timestamp) ? timestamp : `${timestamp}Z`
  return new Intl.DateTimeFormat(intlLocale(), { hour: '2-digit', minute: '2-digit' }).format(new Date(utc))
}

/** A month with its year (YYYY-MM-DD → "November 2026"). */
export function formatMonthYear(value: string): string {
  return calendarFormat(value, 'monthYear', { month: 'long', year: 'numeric' })
}

/** A month's short name (YYYY-MM-DD → "Nov"). */
export function formatShortMonth(value: string): string {
  return calendarFormat(value, 'shortMonth', { month: 'short' })
}
