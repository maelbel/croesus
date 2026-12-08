import type { RouteLocationRaw } from 'vue-router'
import type { Widget } from '../api/types'
import { cashflowTab } from './cashflowTabs'

/** The link at the right of a widget's header, as the Dashboard design draws it: "All" on
 * upcoming bills, "Categories" on spending by category; null for every other widget. */
export function widgetHeaderLink(widget: Pick<Widget, 'type' | 'source'>): { to: RouteLocationRaw; labelKey: string } | null {
  if (widget.type === 'list' && widget.source === 'upcoming_bills') return { to: cashflowTab('upcoming'), labelKey: 'dashboardGrid.linkAll' }
  if (widget.type === 'spendingByCategory') return { to: cashflowTab('categories'), labelKey: 'dashboardGrid.linkCategories' }
  return null
}
