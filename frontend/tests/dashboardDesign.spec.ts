import { beforeEach, describe, expect, it } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { i18n } from '../src/i18n'
import { formatAxisDate, formatDesignDay } from '../src/lib/format'
import { widgetHeaderLink } from '../src/lib/widgetHeaderLink'

beforeEach(() => {
  setActivePinia(createPinia())
  i18n.global.locale.value = 'en'
})

describe('chart axis dates', () => {
  it('names days over a short span, months with their year at the ends over a long one', () => {
    expect(formatAxisDate('2026-11-03', { span: 'days', edge: true })).toBe('3 Nov')
    expect(formatAxisDate('2025-11-14', { span: 'months', edge: true })).toBe('Nov 2025')
    expect(formatAxisDate('2026-02-14', { span: 'months', edge: false })).toBe('Feb')
  })

  it('writes the projection and suggestion dates day first', () => {
    expect(formatDesignDay('2026-12-02', { short: true })).toBe('2 Dec')
    expect(formatDesignDay('2026-09-10', { short: true })).toBe('10 Sep')
    i18n.global.locale.value = 'fr'
    expect(formatDesignDay('2026-12-02', { short: true })).toBe('2 déc.')
  })
})

describe('widget header links', () => {
  it('links upcoming bills to Upcoming and spending by category to Categories', () => {
    expect(widgetHeaderLink({ type: 'list', source: 'upcoming_bills' })).toEqual({ to: { name: 'cashflow-upcoming' }, labelKey: 'dashboardGrid.linkAll' })
    expect(widgetHeaderLink({ type: 'spendingByCategory', source: 'spending_by_category' })).toEqual({
      to: { name: 'cashflow-categories' },
      labelKey: 'dashboardGrid.linkCategories',
    })
  })

  it('leaves every other widget without one', () => {
    expect(widgetHeaderLink({ type: 'list', source: 'accounts' })).toBeNull()
    expect(widgetHeaderLink({ type: 'statTile', source: 'net_worth' })).toBeNull()
  })
})
