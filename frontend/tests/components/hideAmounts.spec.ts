// "Hide amounts" (#176): with it on, no amount appears anywhere in a shared picture: not in the text,
// not in an attribute that carries words, not in a chart's tooltip. Every Dashboard widget type and
// both Insights charts, each mounted as the app does, with figures that look like nothing else.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h, nextTick, provide, computed, type Component } from 'vue'
import { createPinia, setActivePinia, type Pinia } from 'pinia'
import { mountInApp } from './mountInApp'
import { i18n } from '../../src/i18n'
import { CATALOG_WIDGET_TYPES, LEGACY_WIDGET_TYPES, type Widget, type WidgetType } from '../../src/api/types'
import { WIDGET_GRID_CONTEXT } from '../../src/lib/widgetGridContext'
import { lastCompleteMonth, localToday } from '../../src/lib/cashflowStats'
import { shareIncludes } from '../../src/lib/chartShare'
import WidgetCard from '../../src/components/WidgetCard.vue'
import BenchmarkSection from '../../src/components/insights/BenchmarkSection.vue'
import ProjectionSection from '../../src/components/insights/ProjectionSection.vue'
import { useAmountsStore } from '../../src/stores/amounts'
import { useNetWorthStore } from '../../src/stores/networth'
import { useAccountsStore } from '../../src/stores/accounts'
import { useValuationsStore } from '../../src/stores/valuations'
import { useLiabilitiesStore } from '../../src/stores/liabilities'
import { useEnvelopesStore } from '../../src/stores/envelopes'
import { useCashflowStatsStore } from '../../src/stores/cashflowStats'
import { useFxRatesStore } from '../../src/stores/fxRates'
import { useRecurringStore } from '../../src/stores/recurring'
import { useInsightsStore } from '../../src/stores/insights'

// --- Figures -------------------------------------------------------------------------------------

const today = localToday()
const month = (offset: number) => {
  const d = new Date(`${today.slice(0, 7)}-01T00:00:00`)
  d.setMonth(d.getMonth() + offset)
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-01`
}
const day = (offset: number) => {
  const d = new Date(`${today}T00:00:00`)
  d.setDate(d.getDate() + offset)
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}
const stamp = '2026-01-01T00:00:00'

const account = (id: number, name: string, type: string, extra: object = {}) => ({
  id, name, type, currency: 'EUR', institution: 'Bank', opened_at: null, savings_kind: null, is_emergency_fund: false,
  emergency_fund_target: null, notes: null, holdings_from_operations: false, shared: false, owner: null, read_only: false,
  created_at: stamp, updated_at: stamp, ...extra,
})

function fill() {
  const history = Array.from({ length: 14 }, (_, i) => ({
    date: day(-13 * 30 + i * 30),
    total_assets: 123456.78 + i * 1111.11,
    total_liabilities: 45678.91 - i * 111.11,
    net_worth: 77777.87 + i * 1222.22,
  }))
  useNetWorthStore().$patch({
    current: { total_assets: 138901.32, total_liabilities: 44234.48, net_worth: 94666.84, unconverted_accounts: [], unconverted_liabilities: [] },
    history,
  } as never)
  useAccountsStore().$patch({
    allAccounts: [
      account(1, 'Current account', 'checking'),
      account(2, 'Brokerage', 'brokerage'),
      account(3, 'Rainy day', 'savings', { is_emergency_fund: true, emergency_fund_target: '24680.00' }),
    ],
  } as never)
  useValuationsStore().$patch({
    valuations: [1, 2, 3].flatMap((accountId) =>
      Array.from({ length: 6 }, (_, i) => ({
        id: accountId * 10 + i, account_id: accountId, date: day(-150 + i * 30),
        value: String(13579.24 * accountId + i * 2468.13), note: null, created_at: stamp,
      })),
    ),
  } as never)
  useLiabilitiesStore().$patch({
    allLiabilities: [
      { id: 1, name: 'Mortgage', type: 'mortgage', currency: 'EUR', initial_amount: '98765.43', remaining_amount: '44234.48',
        monthly_payment: '1357.91', interest_rate: '1.85', start_date: '2020-01-01', end_date: '2040-01-01', linked_account_id: null,
        shared: false, owner: null, read_only: false, created_at: stamp, updated_at: stamp },
    ],
  } as never)
  useEnvelopesStore().$patch({
    envelopes: [
      { id: 1, name: 'Holidays', target_amount: '3456.78', current_amount: '1234.56', color: null, icon: null, category_ids: [],
        linked: false, spent_this_month: null, created_at: stamp, updated_at: stamp },
      { id: 2, name: 'Groceries', target_amount: '6543.21', current_amount: '2345.67', color: null, icon: null, category_ids: [7],
        linked: true, spent_this_month: '4197.54', created_at: stamp, updated_at: stamp },
    ],
  } as never)
  const months = [-5, -4, -3, -2, -1, 0].map((offset, i) => ({
    month: month(offset), income: String(5432.19 + i * 11.11), spending: String(4321.98 + i * 22.22),
    net: String(1110.21 - i * 11.11), savings_rate: '0.2044',
  }))
  useCashflowStatsStore().$patch({
    monthly: { currency: 'EUR', months, average_income: '5476.63', average_spending: '4410.86' },
    byCategory: {
      [lastCompleteMonth()]: { currency: 'EUR', month: lastCompleteMonth(), total: '4387.53',
        categories: [{ category_id: 7, amount: '2468.13' }, { category_id: null, amount: '1919.40' }] },
    },
  } as never)
  useFxRatesStore().$patch({ base: 'EUR', rates: {} } as never)
  useRecurringStore().$patch({
    items: [
      { id: 1, account_id: 1, payee_id: 1, payee_name: 'Landlord', kind: 'bill', savings: false, status: 'confirmed', interval: 'monthly',
        anchor_day: 5, anchor_month: null, amount: '-1357.91', monthly_amount: '1357.91', yearly_amount: '16294.92',
        next_date: day(5), last_paid: day(-25), payment_dates: [day(-25)], last_price_change: null },
    ],
  } as never)
  useInsightsStore().$patch({
    benchmark: {
      choice: { kind: 'index', index: 'msci_world', symbol: null, rate: null }, label: 'MSCI World', symbol: 'URTH', currency: 'EUR',
      account_id: null, accounts: [{ account_id: 2, account_name: 'Brokerage', account_type: 'brokerage' }], since: day(-400),
      yearly: true, yours: '0.0712', benchmark_return: '0.0645', gap: '0.0067', value: '41975.38', paid_in: '35791.46',
      opening: '12345.67', benchmark_value: '40864.27', available: true,
      points: Array.from({ length: 12 }, (_, i) => ({
        date: month(i - 11), value: String(30864.27 + i * 1011.01), paid_in: String(29753.16 + i * 503.03), benchmark: String(30753.16 + i * 919.19),
      })),
    },
  } as never)
}

// --- What a picture would hold -------------------------------------------------------------------

// Attributes that hold words (geometry such as `d` or `viewBox` is only numbers by nature).
const WORDED_ATTRIBUTES = ['aria-label', 'aria-valuetext', 'aria-description', 'title', 'alt', 'placeholder', 'value', 'data-value']

/** Text kept for screen readers only (clipped to nothing): never drawn, so never in a picture. */
function visuallyHidden(node: Node): boolean {
  if (!(node instanceof HTMLElement)) return false
  return node.classList.contains('sr-only') || node.style.clip === 'rect(0px, 0px, 0px, 0px)' || node.style.clipPath === 'inset(50%)'
}

/** Everything readable in the picture of `root`: its text and worded attributes, skipping what the
 * share leaves out (controls, fields) and what's never drawn. */
function readable(root: Element): string[] {
  const found: string[] = []
  const walk = (node: Node) => {
    if (!shareIncludes(node) || visuallyHidden(node)) return
    if (node.nodeType === Node.TEXT_NODE) found.push(node.textContent ?? '')
    if (node instanceof Element) {
      for (const name of WORDED_ATTRIBUTES) {
        const value = node.getAttribute(name)
        if (value) found.push(value)
      }
    }
    node.childNodes.forEach(walk)
  }
  walk(root)
  return found.filter((text) => text.trim())
}

// An amount as any locale writes it: a currency symbol or code beside a figure, a figure with a
// thousands separator, or one of the fixtures' raw figures (five digits or more).
const AMOUNT = /[€$£]\s?[−-]?\d|\d[\s  ]?[€$£]|\bEUR\b\s?\d|\d,\d{3}|\d{5,}/

function amountsIn(texts: string[]): string[] {
  return texts.filter((text) => AMOUNT.test(text))
}

/** Opens the tooltip of every chart, as hovering a point would. */
async function openTooltips() {
  for (const svg of Array.from(document.querySelectorAll('svg.ts-chart'))) {
    ;(svg as SVGElement).focus()
    svg.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight', bubbles: true }))
    await settle()
  }
}

async function settle() {
  await nextTick()
  await new Promise((resolve) => setTimeout(resolve, 20))
}

/** What the card shows with amounts, then with them hidden. Tooltips are rendered in a portal, so
 * the whole page is read. */
async function readBoth(mountIt: (pinia: Pinia) => Mounted, pinia: Pinia): Promise<{ shown: string[]; hidden: string[] }> {
  mounted.push(mountIt(pinia))
  await settle()
  await openTooltips()
  const shown = amountsIn(readable(document.body))
  useAmountsStore().setHidden(true)
  await settle()
  await openTooltips()
  return { shown, hidden: amountsIn(readable(document.body)) }
}

// --- The cases -----------------------------------------------------------------------------------

/** Every Dashboard widget type, with every source it can show (one case each). */
const WIDGETS: Record<WidgetType, (string | undefined)[]> = {
  netWorthRings: [undefined],
  composition: [undefined],
  assetsByClass: [undefined],
  liabilitiesVsAssets: [undefined],
  recentValuations: [undefined],
  statTile: ['net_worth', 'total_debt', 'envelopes_remaining', 'emergency_fund', 'emergency_fund_months', 'account:2', 'liability:1'],
  trendChart: ['net_worth', 'account:2'],
  breakdownDonut: ['assets_by_class'],
  list: ['accounts', 'liabilities', 'envelopes', 'upcoming_bills'],
  payoffStatus: ['debt_payoff', 'envelope_allocation'],
  incomeVsSpending: ['income_vs_spending'],
  spendingByCategory: ['spending_by_category'],
}

type Mounted = ReturnType<typeof mountInApp>
const mounted: Mounted[] = []

function mountWidget(widget: Widget) {
  return (pinia: Pinia): Mounted => {
    const Grid = defineComponent({
      setup() {
        provide(WIDGET_GRID_CONTEXT, { widgets: computed(() => [widget]), editMode: computed(() => false), removeWidget: () => {} })
        return () => h(WidgetCard as Component, { widgetId: widget.id })
      },
    })
    return mountInApp(Grid, {}, pinia)
  }
}

beforeEach(() => {
  document.body.innerHTML = ''
  i18n.global.locale.value = 'en'
  // Nothing is fetched: the stores hold the figures above.
  vi.stubGlobal('fetch', vi.fn(() => new Promise(() => {})))
  setActivePinia(createPinia())
})

afterEach(() => {
  mounted.splice(0).forEach((wrapper) => wrapper.unmount())
  vi.unstubAllGlobals()
})

describe('every widget type has a case', () => {
  it('lists each one', () => {
    expect(Object.keys(WIDGETS).sort()).toEqual([...LEGACY_WIDGET_TYPES, ...CATALOG_WIDGET_TYPES].sort())
  })
})

describe.each(['en', 'fr'])('Hide amounts, in %s', (lang) => {
  const cases = Object.entries(WIDGETS).flatMap(([type, sources]) => sources.map((source) => ({ type: type as WidgetType, source })))

  it.each(cases)('$type ($source): no amount once hidden', async ({ type, source }) => {
    i18n.global.locale.value = lang
    const pinia = createPinia()
    setActivePinia(pinia)
    fill()
    const widget: Widget = { id: 'w1', type, source, x: 0, y: 0, w: type === 'statTile' ? 3 : 6, h: type === 'statTile' ? 2 : 4 }
    const { shown, hidden } = await readBoth(mountWidget(widget), pinia)
    expect(shown.length, 'the widget shows amounts when they are not hidden').toBeGreaterThan(0)
    expect(hidden).toEqual([])
  })

  it.each([
    ['benchmark', BenchmarkSection, {}],
    ['projection', ProjectionSection, { projection: { target: '150000.00', saving: '1234.56', rate: '0.05', default_rate: '0.04' }, showCashflow: true }],
  ] as const)('the Insights %s chart: no amount once hidden', async (_, section, props) => {
    i18n.global.locale.value = lang
    const pinia = createPinia()
    setActivePinia(pinia)
    fill()
    const { shown, hidden } = await readBoth((p) => mountInApp(section as Component, props, p), pinia)
    expect(shown.length).toBeGreaterThan(0)
    expect(hidden).toEqual([])
  })
})
