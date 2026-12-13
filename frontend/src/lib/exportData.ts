// What Settings › Export downloads (#175): the paths, the file names and the report's options.

export type ReportScope = 'mine' | 'household'
export type ReportLang = 'en' | 'fr'

export interface ReportOptions {
  scope: ReportScope
  lang: ReportLang
  charts: boolean
}

export const DATA_PATH = '/export/data.zip'

export function dataName(date: string): string {
  return `croesus-export-${date}.zip`
}

/** The report's options at first: the app's language and current view, with charts. */
export function initialReportOptions(locale: string, scope: ReportScope): ReportOptions {
  return { scope, lang: locale === 'fr' ? 'fr' : 'en', charts: true }
}

/** Household only in a household: the switch is hidden otherwise, and the API would fall back. */
export function reportScope(chosen: ReportScope, inHousehold: boolean): ReportScope {
  return inHousehold ? chosen : 'mine'
}

export function reportPath({ scope, lang, charts }: ReportOptions): string {
  return `/export/report.pdf?${new URLSearchParams({ scope, lang, charts: String(charts) })}`
}

export function reportName(scope: ReportScope, date: string): string {
  return `croesus-net-worth${scope === 'household' ? '-household' : ''}-${date}.pdf`
}
