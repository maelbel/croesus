<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useCashAccounts } from '../../../composables/useCashAccounts'
import { usePageTitle } from '../../../composables/usePageTitle'
import { CASHFLOW_TAB_LABELS } from '../../../lib/cashflowTabs'
import { useCashflowStore } from '../../../stores/cashflow'
import CsvLayoutsPanel from '../CsvLayoutsPanel.vue'
import ImportDropZone from '../ImportDropZone.vue'
import ImportSlideover from '../ImportSlideover.vue'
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

const importOpen = ref(false)
const droppedFile = ref<File | null>(null)
function openImport(file: File) {
  droppedFile.value = file
  importOpen.value = true
}
</script>

<template>
  <div class="flex flex-col gap-6">
    <ImportDropZone @file="openImport" />

    <div class="flex flex-wrap items-start gap-5">
      <ImportsList :imports="cashflowStore.imports" :accounts="accounts" />
      <CsvLayoutsPanel :layouts="cashflowStore.csvLayouts" :accounts="accounts" />
    </div>

    <ImportSlideover v-model:open="importOpen" :accounts="accounts" :initial-file="droppedFile" />
  </div>
</template>
