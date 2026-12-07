<script setup lang="ts">
import { onMounted } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import { useCashAccounts } from '../../../composables/useCashAccounts'
import { usePageTitle } from '../../../composables/usePageTitle'
import { CASHFLOW_TAB_LABELS } from '../../../lib/cashflowTabs'
import { useCashflowStore } from '../../../stores/cashflow'
import { useImportFlowStore } from '../../../stores/importFlow'
import CsvLayoutsPanel from '../CsvLayoutsPanel.vue'
import ImportDropZone from '../ImportDropZone.vue'
import ImportsList from '../ImportsList.vue'

// Cash flow › Imports, as the artboard draws it: a drop zone for a new bank file, the history of
// imports with their balance check, and the CSV layouts Croesus has learnt for each account.
const { t } = useI18n()
const accounts = useCashAccounts()
const cashflowStore = useCashflowStore()

usePageTitle(
  () => t('imports.kicker'),
  () => t(CASHFLOW_TAB_LABELS.imports),
)

onMounted(() => cashflowStore.fetchCsvLayouts().catch(() => undefined))

// A dropped or chosen file opens the import flow with it.
const router = useRouter()
const flow = useImportFlowStore()
function openImport(file: File) {
  flow.start(file)
  router.push({ name: 'import' })
}
</script>

<template>
  <div class="flex flex-col gap-6">
    <ImportDropZone @file="openImport" />

    <div class="flex flex-wrap items-start gap-5">
      <ImportsList :imports="cashflowStore.imports" :accounts="accounts" />
      <CsvLayoutsPanel :layouts="cashflowStore.csvLayouts" :accounts="accounts" />
    </div>
  </div>
</template>
