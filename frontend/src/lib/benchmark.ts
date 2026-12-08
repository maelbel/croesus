import type { BenchmarkComparison, BenchmarkIndex } from '../api/types'
import { intlLocale } from './format'

export const BENCHMARK_INDEXES: { key: BenchmarkIndex; label: string; symbol: string }[] = [
  { key: 'cac40', label: 'CAC 40', symbol: '^FCHI' },
  { key: 'sp500', label: 'S&P 500', symbol: '^GSPC' },
  { key: 'msci_world', label: 'MSCI World', symbol: 'IWDA.AS' },
]

/** A return as a percentage with one decimal: 0.056 → "5.6%", or "+5.6%" when `signed`. */
export function formatReturn(ratio: number, signed = false): string {
  return new Intl.NumberFormat(intlLocale(), {
    style: 'percent',
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
    signDisplay: signed ? 'exceptZero' : 'auto',
  }).format(ratio)
}

/** The gap between two returns in percentage points, unsigned, and whether yours is ahead. */
export function gapPoints(gap: number): { points: string; ahead: boolean } {
  const points = new Intl.NumberFormat(intlLocale(), { minimumFractionDigits: 1, maximumFractionDigits: 1 }).format(Math.abs(gap * 100))
  return { points, ahead: gap >= 0 }
}

/** The rows the chart draws: one per month end, in numbers. */
export function benchmarkRows(comparison: BenchmarkComparison | null) {
  return (comparison?.points ?? []).map((point) => ({
    date: point.date,
    value: Number(point.value),
    paidIn: Number(point.paid_in),
    benchmark: point.benchmark === null ? null : Number(point.benchmark),
  }))
}

/** Up to `max` evenly spread labels for the chart's x axis: years over long spans, months otherwise. */
export function benchmarkTicks(dates: string[], max = 8): string[] {
  if (dates.length < 2) return []
  const years = [...new Set(dates.map((day) => day.slice(0, 4)))]
  if (years.length >= 3) {
    const step = Math.ceil(years.length / max)
    return years.filter((_, i) => i % step === 0 || i === years.length - 1)
  }
  const step = Math.max(1, Math.ceil(dates.length / max))
  const month = new Intl.DateTimeFormat(intlLocale(), { month: 'short' })
  return dates
    .filter((_, i) => i % step === 0 || i === dates.length - 1)
    .map((day) => month.format(new Date(`${day}T00:00:00`)))
}
