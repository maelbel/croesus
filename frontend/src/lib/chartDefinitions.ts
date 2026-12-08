// TanStack chart definitions for the charts UChart's plain props can't express: a dashed €0 line and
// a marked lowest point (cash flow projection), or a line drawn over stacked areas (composition).
import { areaY, defineChart, dot, lineY, ruleX, ruleY } from '@tanstack/charts'
import { crosshair } from '@tanstack/charts/crosshair'
import { decorative } from '@tanstack/charts/mark/decorative'
import { scaleLinear } from '@tanstack/charts/scales/linear'
import { scalePoint } from '@tanstack/charts/scales/point'

export interface ProjectionRow {
  date: string
  balance: number
}

/** The projected balance as an area, €0 as a dashed line (always in view), the lowest day as a red dot. */
export function projectionDefinition(rows: ProjectionRow[], lowestDate?: string | null) {
  const lowest = rows.filter((row) => row.date === lowestDate)
  return defineChart({
    marks: [
      decorative(areaY(rows, { x: 'date', y: 'balance', fill: 'var(--ui-primary)', fillOpacity: 0.1 })),
      ruleY([0], { stroke: 'var(--ui-border-accented)', strokeWidth: 1, strokeDasharray: '4 4' }),
      lineY(rows, { x: 'date', y: 'balance', stroke: 'var(--ui-primary)', strokeWidth: 2.5, lineCap: 'round', lineJoin: 'round' }),
      decorative(dot(lowest, { x: 'date', y: 'balance', r: 6, fill: 'var(--ui-rust)', stroke: 'var(--ui-bg-elevated)', strokeWidth: 4 })),
      crosshair({ x: true, y: false }),
    ],
    scales: {
      x: { scale: () => scalePoint().padding(0), axis: false },
      y: { scale: scaleLinear, axis: false, grid: false },
    },
    focus: 'group-x',
    maxFocusDistance: Number.POSITIVE_INFINITY,
  })
}

export interface CompositionBand {
  key: string
  label: string
  color: string
}

export interface CompositionRow {
  date: string
  /** Each band's value on that date, by band key. */
  values: Record<string, number>
  liabilities: number
}

interface StackedPoint {
  date: string
  band: string
  base: number
  top: number
}

/** Account types stacked as areas, largest at the bottom, with liabilities as a red line over them. */
export function compositionDefinition(rows: CompositionRow[], bands: CompositionBand[]) {
  const stacked: StackedPoint[][] = bands.map(() => [])
  for (const row of rows) {
    let base = 0
    bands.forEach((band, i) => {
      const top = base + (row.values[band.key] ?? 0)
      stacked[i]!.push({ date: row.date, band: band.key, base, top })
      base = top
    })
  }
  return defineChart({
    marks: [
      ...bands.map((band, i) =>
        decorative(areaY(stacked[i]!, { x: 'date', y1: 'base', y2: 'top', fill: band.color, fillOpacity: 1 })),
      ),
      // A thick line in the background colour first, so the red line stays readable over the bands.
      decorative(lineY(rows, { x: 'date', y: 'liabilities', stroke: 'var(--ui-bg)', strokeWidth: 6 })),
      lineY(rows, { x: 'date', y: 'liabilities', stroke: 'var(--ui-rust)', strokeWidth: 2.5 }),
      crosshair({ x: true, y: false }),
    ],
    scales: {
      x: { scale: () => scalePoint().padding(0), axis: false },
      y: { scale: scaleLinear, axis: false, grid: true, nice: true },
    },
    focus: 'group-x',
    maxFocusDistance: Number.POSITIVE_INFINITY,
  })
}

/** A sparkline: the line over a fading area, scaled to its own low and high (not to zero), no axes. */
export function sparklineDefinition(values: number[], color: string) {
  const rows = values.map((value, i) => ({ i, value }))
  const low = Math.min(...values)
  return defineChart({
    marks: [
      decorative(areaY(rows, { x: 'i', y1: low, y2: 'value', fill: 'url(#spark-fill)', fillOpacity: 1 })),
      decorative(lineY(rows, { x: 'i', y: 'value', stroke: color, strokeWidth: 1.5, lineCap: 'round', lineJoin: 'round' })),
    ],
    scales: {
      x: { scale: () => scalePoint().padding(0), axis: false },
      y: { scale: scaleLinear, axis: false, grid: false },
    },
    gradients: [
      { id: 'spark-fill', x1: 0, y1: 0, x2: 0, y2: 1, stops: [{ offset: 0, color, opacity: 0.3 }, { offset: 1, color, opacity: 0 }] },
    ],
    focus: false,
  })
}

export interface BenchmarkRow {
  date: string
  value: number
  paidIn: number
  benchmark: number | null
}

/** Performance vs index: your accounts (a line over a light area), the same money in the
 * benchmark, and what was paid in (dashed), with the y axis in money. */
export function benchmarkDefinition(rows: BenchmarkRow[], format: (value: number) => string) {
  const theirs = rows.filter((row) => row.benchmark !== null)
  return defineChart({
    marks: [
      decorative(areaY(rows, { x: 'date', y: 'value', fill: 'var(--ui-primary)', fillOpacity: 0.1 })),
      lineY(rows, { x: 'date', y: 'paidIn', stroke: 'var(--app-chart-muted)', strokeWidth: 2, strokeDasharray: '4 4' }),
      lineY(theirs, { x: 'date', y: 'benchmark', stroke: 'var(--app-chart-benchmark)', strokeWidth: 2.5 }),
      lineY(rows, { x: 'date', y: 'value', stroke: 'var(--ui-primary)', strokeWidth: 3, lineJoin: 'round' }),
      crosshair({ x: true, y: false }),
    ],
    scales: {
      x: { scale: () => scalePoint().padding(0), axis: false },
      y: { scale: scaleLinear, nice: true, grid: true, axis: { ticks: { format } } },
    },
    focus: 'group-x',
    maxFocusDistance: Number.POSITIVE_INFINITY,
  })
}

/** Where net worth is heading: actual net worth (a line over a light area), the projection
 * dashed from today, and the target as a horizontal line when there is one. */
export function netWorthProjectionDefinition(
  rows: { date: string; actual: number | null; projected: number | null }[],
  target: number | null,
  format: (value: number) => string,
  today: string,
) {
  const actual = rows.filter((row) => row.actual !== null)
  const projected = rows.filter((row) => row.projected !== null)
  return defineChart({
    marks: [
      decorative(areaY(actual, { x: 'date', y: 'actual', fill: 'var(--ui-primary)', fillOpacity: 0.1 })),
      ruleX([today], { stroke: 'var(--ui-border-accented)', strokeWidth: 1, strokeDasharray: '2 4' }),
      ...(target === null ? [] : [ruleY([target], { stroke: 'var(--ui-warning)', strokeWidth: 2, strokeDasharray: '6 5' })]),
      lineY(projected, { x: 'date', y: 'projected', stroke: 'var(--ui-primary)', strokeWidth: 3, strokeDasharray: '7 6' }),
      lineY(actual, { x: 'date', y: 'actual', stroke: 'var(--ui-primary)', strokeWidth: 3, lineJoin: 'round' }),
      crosshair({ x: true, y: false }),
    ],
    scales: {
      x: { scale: () => scalePoint().padding(0), axis: false },
      y: { scale: scaleLinear, nice: true, grid: true, axis: { ticks: { format } } },
    },
    focus: 'group-x',
    maxFocusDistance: Number.POSITIVE_INFINITY,
  })
}
