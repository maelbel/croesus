import type { AppInfo, Widget } from '../api/types'

export interface NavLink {
  label: string
  to: string
  icon: string
  count: number | null
}

/** The top bar's links for the enabled apps, in the server's order. `label` and `count` stay on
 * the frontend: labels are translated here, and counts come from the already-loaded stores. */
export function buildNavLinks(
  apps: AppInfo[],
  label: (app: AppInfo) => string,
  count: (app: AppInfo) => number | null,
): NavLink[] {
  return apps
    .filter((app) => app.enabled)
    .map((app) => ({ label: label(app), to: app.route, icon: app.icon, count: count(app) }))
}

// Pages outside an app's own route that still belong to it, and are hidden with it.
const PAGE_APPS: Record<string, string> = { '/import/bank': 'cashflow' }

/** The app owning a page: the one whose route is the path or a parent of it (/accounts/3 →
 * accounts), or the one PAGE_APPS names. The root route only matches itself, so it never claims
 * every page. */
export function appForPath(apps: AppInfo[], path: string): AppInfo | null {
  const owner = PAGE_APPS[path]
  if (owner) return apps.find((app) => app.id === owner) ?? null
  return (
    apps.find((app) => (app.route === '/' ? path === '/' : path === app.route || path.startsWith(`${app.route}/`))) ??
    null
  )
}

// Dashboard widget sources contributed by an app other than accounts (which can't be hidden).
const SOURCE_APPS: Record<string, string> = {
  total_debt: 'liabilities',
  liabilities: 'liabilities',
  debt_payoff: 'liabilities',
  envelopes_remaining: 'envelopes',
  envelopes: 'envelopes',
  envelope_allocation: 'envelopes',
  savings_rate: 'cashflow',
  emergency_fund_months: 'cashflow',
  upcoming_bills: 'cashflow',
  income_vs_spending: 'cashflow',
  spending_by_category: 'cashflow',
}

// Legacy fixed-type widgets that only show one app's data.
const TYPE_APPS: Partial<Record<Widget['type'], string>> = {
  liabilitiesVsAssets: 'liabilities',
}

/** The app a widget source belongs to, or null for sources every user always has. */
export function sourceAppId(source: string | undefined): string | null {
  if (!source) return null
  if (source.startsWith('liability:')) return 'liabilities'
  return SOURCE_APPS[source] ?? null
}

export function widgetAppId(widget: Pick<Widget, 'type' | 'source'>): string | null {
  return sourceAppId(widget.source) ?? TYPE_APPS[widget.type] ?? null
}

export function isWidgetHidden(widget: Pick<Widget, 'type' | 'source'>, hiddenAppIds: Set<string>): boolean {
  const appId = widgetAppId(widget)
  return appId !== null && hiddenAppIds.has(appId)
}

/** The full layout to save after the grid edits only the visible widgets: hidden apps' widgets
 * are kept as they were, so turning the app back on restores them. */
export function mergeHiddenWidgets(visible: Widget[], all: Widget[], hiddenAppIds: Set<string>): Widget[] {
  return [...visible, ...all.filter((widget) => isWidgetHidden(widget, hiddenAppIds))]
}
