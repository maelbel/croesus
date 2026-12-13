import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { defineComponent } from 'vue'
import { createMemoryHistory, createRouter, type RouteRecordRaw } from 'vue-router'
import { api } from '../src/api/client'
import type {
  Account,
  AppInfo,
  BankImport,
  OperationCsvLayout,
  OperationImport,
  PositionCsvLayout,
  PositionImport,
  ValuationImport,
} from '../src/api/types'
import { appForPath } from '../src/lib/apps'
import {
  filterHistory,
  importAccountIds,
  importableAccounts,
  importKindsFor,
  importPage,
  importStepsRoute,
  mergeHistory,
  resolveKind,
} from '../src/lib/importHub'
import { layoutSummary } from '../src/lib/imports'
import { routes } from '../src/router'
import { useAppsStore } from '../src/stores/apps'
import { useCashflowStore } from '../src/stores/cashflow'
import { useImportHubStore } from '../src/stores/importHub'

// The Import page (#195): which accounts and kinds of file it offers, the links that lead to it,
// and its one history of every kind of import.

vi.mock('../src/api/client', () => ({
  api: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), put: vi.fn(), delete: vi.fn(), postForm: vi.fn() },
}))
const mockedApi = vi.mocked(api)

beforeEach(() => {
  setActivePinia(createPinia())
  vi.clearAllMocks()
  mockedApi.get.mockResolvedValue([])
  mockedApi.delete.mockResolvedValue(undefined)
})

function account(id: number, type: Account['type'], name: string, holdingsFromOperations = false): Account {
  return { id, type, name, currency: 'EUR', holdings_from_operations: holdingsFromOperations } as Account
}

const CHECKING = account(1, 'checking', 'Checking')
const PEA = account(2, 'pea', 'PEA')
const DERIVED = account(3, 'brokerage', 'Brokerage', true)
const HOUSE = account(4, 'real_estate', 'House')

const bank = (id: number, accountId: number, at: string) =>
  ({ id, account_id: accountId, imported_at: at, file_name: `bank-${id}.ofx`, new_count: 3 }) as BankImport
const positions = (id: number, accountId: number, at: string) =>
  ({ id, account_id: accountId, imported_at: at, file_name: `positions-${id}.csv` }) as PositionImport
const operations = (id: number, accountId: number, at: string) =>
  ({ id, account_id: accountId, imported_at: at, file_name: `history-${id}.csv`, new_count: 5 }) as OperationImport
const spreadsheet = (id: number, accountIds: number[], at: string) =>
  ({ id, account_ids: accountIds, imported_at: at, file_name: `values-${id}.xlsx` }) as ValuationImport

describe('choosing the account and kind', () => {
  it('offers a bank file for a cash account, only while Cash flow is shown', () => {
    expect(importKindsFor(CHECKING, true)).toEqual(['bank'])
    expect(importKindsFor(CHECKING, false)).toEqual([])
  })

  it('offers positions or operations for an investment account, whatever Cash flow does', () => {
    expect(importKindsFor(PEA, true)).toEqual(['positions', 'operations'])
    expect(importKindsFor(PEA, false)).toEqual(['positions', 'operations'])
  })

  it('offers only operations once the holdings are computed from them', () => {
    expect(importKindsFor(DERIVED, true)).toEqual(['operations'])
  })

  it('leaves out accounts no file goes into, and sorts the rest by name', () => {
    expect(importableAccounts([PEA, HOUSE, CHECKING, DERIVED], true).map((a) => a.id)).toEqual([3, 1, 2])
    expect(importableAccounts([PEA, HOUSE, CHECKING], false).map((a) => a.id)).toEqual([2])
  })

  it('takes the only kind, or the one picked while the account takes it', () => {
    expect(resolveKind(['bank'], null)).toBe('bank')
    expect(resolveKind(['bank'], 'positions')).toBe('bank')
    expect(resolveKind(['positions', 'operations'], null)).toBeNull()
    expect(resolveKind(['positions', 'operations'], 'operations')).toBe('operations')
    expect(resolveKind(['positions', 'operations'], 'bank')).toBeNull()
    expect(resolveKind([], 'bank')).toBeNull()
  })

  it('continues in the chosen kind’s own steps', () => {
    expect(importStepsRoute('bank', 1)).toEqual({ name: 'import-bank', query: { account: '1' } })
    expect(importStepsRoute('positions', 2)).toEqual({ name: 'import-positions', params: { id: '2' } })
    expect(importStepsRoute('operations', 2)).toEqual({ name: 'import-operations', params: { id: '2' } })
  })

  it('links to the page with the account and kind already chosen', () => {
    expect(importPage()).toEqual({ name: 'import', query: {} })
    expect(importPage({ account: 2, kind: 'positions' })).toEqual({ name: 'import', query: { account: '2', kind: 'positions' } })
  })
})

describe('the history', () => {
  const rows = mergeHistory(
    [bank(1, 1, '2026-12-01T10:00:00')],
    [positions(1, 2, '2026-12-03T09:00:00')],
    [operations(1, 2, '2026-11-20T08:00:00'), operations(2, 3, '2026-12-01T10:00:00')],
  )

  it('lists every kind together, newest first', () => {
    expect(rows.map((row) => `${row.kind}-${row.record.id}`)).toEqual(['positions-1', 'operations-2', 'bank-1', 'operations-1'])
  })

  it('filters by account and by kind', () => {
    expect(filterHistory(rows, { account: 2, kind: null }).map((row) => row.kind)).toEqual(['positions', 'operations'])
    expect(filterHistory(rows, { account: null, kind: 'operations' }).map((row) => row.record.id)).toEqual([2, 1])
    expect(filterHistory(rows, { account: 2, kind: 'bank' })).toEqual([])
    expect(filterHistory(rows, { account: null, kind: null })).toHaveLength(4)
  })

  it('lists a spreadsheet import under each account it went into (#174)', () => {
    const all = mergeHistory([bank(1, 1, '2026-12-01T10:00:00')], [], [], [spreadsheet(5, [1, 4], '2026-12-02T10:00:00')])
    expect(all.map((row) => row.kind)).toEqual(['spreadsheet', 'bank'])
    expect(all.map(importAccountIds)).toEqual([[1, 4], [1]])
    expect(filterHistory(all, { account: 4, kind: null }).map((row) => row.kind)).toEqual(['spreadsheet'])
    expect(filterHistory(all, { account: 1, kind: null })).toHaveLength(2)
    expect(filterHistory(all, { account: null, kind: 'spreadsheet' }).map((row) => row.record.id)).toEqual([5])
    expect(filterHistory(all, { account: 2, kind: 'spreadsheet' })).toEqual([])
  })
})

describe('the store', () => {
  function showCashflow(enabled: boolean) {
    useAppsStore().apps = [{ id: 'cashflow', route: '/cashflow', enabled } as AppInfo]
  }

  it('loads every kind’s imports and layouts', async () => {
    showCashflow(true)
    await useImportHubStore().fetchAll()
    const paths = mockedApi.get.mock.calls.map(([path]) => path)
    expect(paths).toEqual(
      expect.arrayContaining([
        '/position-imports',
        '/operation-imports',
        '/valuation-imports',
        '/position-csv-layouts',
        '/operation-csv-layouts',
        '/cashflow/imports',
        '/cashflow/csv-layouts',
      ]),
    )
  })

  it('leaves bank imports and layouts out while Cash flow is hidden', async () => {
    showCashflow(false)
    const hub = useImportHubStore()
    await hub.fetchAll()
    expect(mockedApi.get.mock.calls.map(([path]) => path)).not.toContain('/cashflow/imports')

    const cashflow = useCashflowStore()
    cashflow.imports = [bank(1, 1, '2026-12-01T10:00:00')]
    cashflow.csvLayouts = [{ account_id: 1 } as never]
    hub.positionImports = [positions(1, 2, '2026-12-03T09:00:00')]
    expect(hub.history.map((row) => row.kind)).toEqual(['positions'])
    expect(hub.bankLayouts).toEqual([])

    showCashflow(true)
    expect(hub.history.map((row) => row.kind)).toEqual(['positions', 'bank'])
  })

  it('undoes each kind with its own endpoint, then reloads the history', async () => {
    showCashflow(true)
    const hub = useImportHubStore()
    await hub.undo({ kind: 'bank', record: bank(7, 1, '2026-12-01') })
    await hub.undo({ kind: 'positions', record: positions(8, 2, '2026-12-01') })
    await hub.undo({ kind: 'operations', record: operations(9, 2, '2026-12-01') })
    await hub.undo({ kind: 'spreadsheet', record: spreadsheet(10, [1, 2], '2026-12-01') })
    expect(mockedApi.delete.mock.calls.map(([path]) => path)).toEqual([
      '/cashflow/imports/7',
      '/accounts/2/position-imports/8',
      '/accounts/2/operation-imports/9',
      '/valuation-imports/10',
    ])
    expect(mockedApi.get).toHaveBeenCalledWith('/position-imports')
    expect(mockedApi.get).toHaveBeenCalledWith('/operation-imports')
    expect(mockedApi.get).toHaveBeenCalledWith('/valuation-imports')
  })
})

describe('saved layouts of every kind', () => {
  it('summarizes a broker’s layout: no amount split, and no dates for positions', () => {
    const position = { delimiter: ';', decimal_mark: ',', skip_rows: 2, has_header: true } as PositionCsvLayout
    expect(layoutSummary(position)).toEqual({
      delimiter: ';',
      decimalMark: ',',
      dateFormat: null,
      amountKey: null,
      skippedLines: 2,
      hasHeader: true,
    })
    const operation = { delimiter: ',', decimal_mark: '.', date_format: 'yyyy-mm-dd', skip_rows: 0, has_header: false } as OperationCsvLayout
    expect(layoutSummary(operation)).toMatchObject({ dateFormat: 'yyyy-mm-dd', amountKey: null })
  })
})

describe('links', () => {
  const Empty = defineComponent({ render: () => null })
  const stub = (records: RouteRecordRaw[]): RouteRecordRaw[] =>
    records.map((record) => ({
      ...record,
      ...('component' in record && record.component ? { component: Empty } : {}),
      ...(record.children ? { children: stub(record.children) } : {}),
    }) as RouteRecordRaw)
  const testRouter = () => createRouter({ history: createMemoryHistory(), routes: stub(routes) })

  it('send the old Cash flow › Imports links to /import', async () => {
    const router = testRouter()
    for (const old of ['/cashflow/imports', '/cashflow?tab=imports']) {
      await router.push('/')
      await router.push(old)
      expect(router.currentRoute.value.fullPath).toBe('/import')
    }
    await router.push('/cashflow/import?account=1')
    expect(router.currentRoute.value.name).toBe('import')
    expect(router.currentRoute.value.query).toEqual({ account: '1', kind: 'bank' })
  })

  it('send an account’s old import links to /import, with its account and kind', async () => {
    const router = testRouter()
    await router.push('/accounts/5/import-positions')
    expect(router.currentRoute.value.fullPath).toBe('/import?account=5&kind=positions')
    await router.push('/accounts/5/import-operations')
    expect(router.currentRoute.value.fullPath).toBe('/import?account=5&kind=operations')
  })

  it('open each kind’s steps under /import', async () => {
    const router = testRouter()
    await router.push('/import/bank?account=1')
    expect(router.currentRoute.value.name).toBe('import-bank')
    await router.push('/import/positions/2')
    expect(router.currentRoute.value).toMatchObject({ name: 'import-positions', params: { id: '2' } })
    await router.push('/import/operations/2')
    expect(router.currentRoute.value).toMatchObject({ name: 'import-operations', params: { id: '2' } })
  })

  it('hide the bank steps with Cash flow, but not the Import page', () => {
    const apps = [{ id: 'cashflow', route: '/cashflow', enabled: false } as AppInfo]
    expect(appForPath(apps, '/import/bank')?.id).toBe('cashflow')
    expect(appForPath(apps, '/import')).toBeNull()
    expect(appForPath(apps, '/import/positions/2')).toBeNull()
  })
})
