import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { api } from '../api/client'
import type { OperationImport, PositionImport, SavedOperationCsvLayout, SavedPositionCsvLayout, ValuationImport } from '../api/types'
import { mergeHistory, type ImportRecord } from '../lib/importHub'
import { useAppsStore } from './apps'
import { useCashflowStore } from './cashflow'
import { useOperationImportStore } from './operationImport'
import { usePositionImportStore } from './positionImport'
import { useValuationImportStore } from './valuationImport'

// The Import page's history and saved CSV layouts, of every kind of file, across accounts. Bank
// imports and layouts stay in the Cash flow store (Transactions links to them too); they're left
// out while Cash flow is hidden.
export const useImportHubStore = defineStore('importHub', () => {
  const cashflowStore = useCashflowStore()
  const appsStore = useAppsStore()

  const positionImports = ref<PositionImport[]>([])
  const operationImports = ref<OperationImport[]>([])
  const spreadsheetImports = ref<ValuationImport[]>([])
  const positionLayouts = ref<SavedPositionCsvLayout[]>([])
  const operationLayouts = ref<SavedOperationCsvLayout[]>([])

  const cashflowVisible = computed(() => !appsStore.hiddenAppIds.has('cashflow'))

  const history = computed<ImportRecord[]>(() =>
    mergeHistory(cashflowVisible.value ? cashflowStore.imports : [], positionImports.value, operationImports.value, spreadsheetImports.value),
  )
  const bankLayouts = computed(() => (cashflowVisible.value ? cashflowStore.csvLayouts : []))

  /** The imports this store lists itself: broker files and spreadsheets (bank ones are Cash flow's). */
  async function fetchOwn() {
    ;[positionImports.value, operationImports.value, spreadsheetImports.value] = await Promise.all([
      api.get<PositionImport[]>('/position-imports'),
      api.get<OperationImport[]>('/operation-imports'),
      api.get<ValuationImport[]>('/valuation-imports'),
    ])
  }

  async function fetchAll() {
    await Promise.all([
      fetchOwn(),
      api.get<SavedPositionCsvLayout[]>('/position-csv-layouts').then((list) => (positionLayouts.value = list)),
      api.get<SavedOperationCsvLayout[]>('/operation-csv-layouts').then((list) => (operationLayouts.value = list)),
      ...(cashflowVisible.value ? [cashflowStore.fetchImports(), cashflowStore.fetchCsvLayouts()] : []),
    ])
  }

  /** Undo an import with its own kind's rules (the server refuses what can't be undone). */
  async function undo(row: ImportRecord) {
    switch (row.kind) {
      case 'bank':
        await cashflowStore.undoImport(row.record) // which reloads the bank imports
        return
      case 'positions':
        await usePositionImportStore().undo(row.record)
        break
      case 'operations':
        await useOperationImportStore().undo(row.record)
        break
      case 'spreadsheet':
        await useValuationImportStore().undo(row.record)
        break
    }
    await fetchOwn()
  }

  return { positionImports, operationImports, spreadsheetImports, positionLayouts, operationLayouts, cashflowVisible, history, bankLayouts, fetchAll, undo }
})
