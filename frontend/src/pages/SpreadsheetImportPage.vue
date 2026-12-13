<script setup lang="ts">
import { computed, onMounted, onUnmounted } from 'vue'
import { useI18n } from 'vue-i18n'
import { onBeforeRouteLeave, useRouter } from 'vue-router'
import { importPage } from '../lib/importHub'
import { SPREADSHEET_EXTENSIONS } from '../lib/imports'
import { useValuationImportStore } from '../stores/valuationImport'
import ImportSteps from '../components/cashflow/import/ImportSteps.vue'
import BrokerFileStep from '../components/accounts/brokerImport/BrokerFileStep.vue'
import SpreadsheetColumnsStep from '../components/import/spreadsheet/SpreadsheetColumnsStep.vue'
import SpreadsheetReviewStep from '../components/import/spreadsheet/SpreadsheetReviewStep.vue'
import SpreadsheetSavedStep from '../components/import/spreadsheet/SpreadsheetSavedStep.vue'

// Valuation history from a spreadsheet (#174): a CSV or XLSX file of values, into several of your
// own accounts, in the import's steps — File chosen, Columns, Review, Saved. The file stays in
// memory for the flow only: Cancel, leaving the page or reloading it drops it, and nothing is
// saved before Save.
const { t } = useI18n()
const router = useRouter()
const flow = useValuationImportStore()

// A file chosen on the Import page arrives with the flow: read it straight away.
onMounted(() => {
  if (flow.file && flow.step === 'file') void flow.read()
})
onBeforeRouteLeave(() => flow.reset())
onUnmounted(() => flow.reset())

function cancel() {
  router.push(importPage())
}

const heading = computed(() => {
  switch (flow.step) {
    case 'columns':
      return { title: t('importFlow.columnsTitle'), intro: t('valuationImport.columnsIntro') }
    case 'review':
      return { title: t('importFlow.reviewTitle'), intro: t('valuationImport.reviewIntro') }
    case 'saved':
      return { title: t('importFlow.savedHeading'), intro: '' }
    default:
      return { title: t('valuationImport.fileHeading'), intro: t('valuationImport.fileIntro') }
  }
})
</script>

<template>
  <div class="flex flex-col gap-6">
    <div>
      <RouterLink :to="importPage()" class="text-sm font-bold text-primary no-underline hover:text-(--app-link-hover)">
        ← {{ t('importHub.title') }}
      </RouterLink>
      <h1 class="mt-2.5 text-[32px] leading-[1.15] font-extrabold tracking-[-0.02em] sm:text-[40px]">{{ heading.title }}</h1>
      <p v-if="heading.intro" class="mt-1.5 text-[15px] text-muted">
        <span v-if="flow.file && flow.step === 'columns'" class="font-mono text-highlighted">{{ flow.file.name }}</span>
        {{ heading.intro }}
      </p>
    </div>

    <ImportSteps :step="flow.step" format="csv" />

    <BrokerFileStep
      v-if="flow.step === 'file'"
      v-model:file="flow.file"
      :busy="flow.busy"
      :error="flow.error"
      :drop-title="t('valuationImport.dropTitle')"
      :drop-hint="t('valuationImport.dropHint')"
      :hint="t('valuationImport.fileHint')"
      :extensions="SPREADSHEET_EXTENSIONS"
      @continue="flow.read()"
      @cancel="cancel"
    />
    <SpreadsheetColumnsStep v-else-if="flow.step === 'columns'" @cancel="cancel" />
    <SpreadsheetReviewStep v-else-if="flow.step === 'review'" @cancel="cancel" />
    <SpreadsheetSavedStep v-else-if="flow.step === 'saved' && flow.saved" :saved="flow.saved" />
  </div>
</template>
