<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'
import {
  HISTORY_KINDS,
  importAccountIds,
  importableAccounts,
  importKindsFor,
  importStepsRoute,
  isImportKind,
  resolveKind,
  type HistoryFilter,
  type ImportKind,
} from '../lib/importHub'
import { isWorkbook } from '../lib/imports'
import { useAccountsStore } from '../stores/accounts'
import { useImportFlowStore } from '../stores/importFlow'
import { useImportHubStore } from '../stores/importHub'
import { useOperationImportStore } from '../stores/operationImport'
import { usePositionImportStore } from '../stores/positionImport'
import { useValuationImportStore } from '../stores/valuationImport'
import ImportChooser from '../components/import/ImportChooser.vue'
import ImportHistory from '../components/import/ImportHistory.vue'
import ImportLayoutsPanel from '../components/import/ImportLayoutsPanel.vue'

// Import (#195): one place for every kind of file. Drop a file, pick its account (cash accounts
// while Cash flow is shown, investment accounts always) and, for a broker's file, whether it holds
// positions or operations; the file then goes through that kind's own steps. Below, the history
// of every import with Undo, and the CSV layouts Croesus has learnt. ?account=… and ?kind=…
// (from an account's page, Transactions…) preselect the account and kind. Valuation history from
// a spreadsheet (#174) goes into several accounts, so it has its own entry: an XLSX workbook goes
// there as soon as it's chosen.
const { t } = useI18n()
const route = useRoute()
const router = useRouter()
const accountsStore = useAccountsStore()
const hub = useImportHubStore()

onMounted(() => hub.fetchAll().catch(() => undefined))

const accounts = computed(() => importableAccounts(accountsStore.accounts, hub.cashflowVisible))

const file = ref<File | null>(null)
const accountId = ref<number | null>(null)
/** The kind picked, or asked for by the link; only kept while the account takes it. */
const chosenKind = ref<ImportKind | null>(null)
const kinds = computed(() => {
  const account = accounts.value.find((item) => item.id === accountId.value)
  return account ? importKindsFor(account, hub.cashflowVisible) : []
})
const kind = computed(() => resolveKind(kinds.value, chosenKind.value))

const filter = ref<HistoryFilter>({ account: null, kind: null })
const filterKinds = computed(() => HISTORY_KINDS.filter((item) => item !== 'bank' || hub.cashflowVisible))
// The accounts the history can be filtered by: those with imports, and the one asked for.
const historyAccounts = computed(() => {
  const used = new Set(hub.history.flatMap(importAccountIds))
  if (filter.value.account !== null) used.add(filter.value.account)
  return accountsStore.accounts.filter((account) => used.has(account.id)).sort((a, b) => a.name.localeCompare(b.name))
})

// What the link asks for, once the accounts are known: the account (also filtering the history)
// and the kind. With a single account to import into, it's chosen.
watch(
  [accounts, () => route.query],
  ([list, query]) => {
    if (!list.length) return
    const asked = list.find((account) => account.id === Number(query.account))
    if (asked) {
      accountId.value = asked.id
      filter.value = { ...filter.value, account: asked.id }
    } else if (accountId.value === null && list.length === 1) {
      accountId.value = list[0].id
    }
    if (isImportKind(query.kind)) chosenKind.value = query.kind
  },
  { immediate: true },
)

// The file goes on in its kind's own steps, already loaded: they read it straight away.
const bankFlow = useImportFlowStore()
const positionFlow = usePositionImportStore()
const operationFlow = useOperationImportStore()
function proceed() {
  if (!file.value || accountId.value === null || kind.value === null) return
  const [chosen, account, chosenKindNow] = [file.value, accountId.value, kind.value]
  if (chosenKindNow === 'bank') {
    bankFlow.start(chosen, account)
  } else {
    const flow = chosenKindNow === 'positions' ? positionFlow : operationFlow
    flow.start(account)
    flow.file = chosen
  }
  router.push(importStepsRoute(chosenKindNow, account))
}

const spreadsheetFlow = useValuationImportStore()
function importSpreadsheet() {
  spreadsheetFlow.start(file.value)
  router.push({ name: 'import-spreadsheet' })
}
watch(file, (chosen) => {
  if (chosen && isWorkbook(chosen.name)) importSpreadsheet()
})
</script>

<template>
  <div class="flex flex-col gap-6">
    <ImportChooser
      v-model:file="file"
      v-model:account="accountId"
      :kind="kind"
      :accounts="accounts"
      :kinds="kinds"
      @update:kind="chosenKind = $event"
      @continue="proceed"
      @spreadsheet="importSpreadsheet"
    />

    <section v-if="!file" aria-labelledby="import-spreadsheet-title" class="neu-surface flex flex-wrap items-center gap-5 bg-default px-6 py-5">
      <span aria-hidden="true" class="flex size-12 flex-none items-center justify-center rounded-[14px] bg-accented text-primary">
        <UIcon name="i-lucide-sheet" class="size-5.5" />
      </span>
      <div class="min-w-0 flex-[1_1_320px]">
        <h2 id="import-spreadsheet-title" class="text-base font-extrabold">{{ t('importHub.spreadsheetTitle') }}</h2>
        <p class="mt-0.5 text-sm text-muted">{{ t('importHub.spreadsheetHint') }}</p>
      </div>
      <UButton variant="outline" color="neutral" class="min-h-11 rounded-full px-4.5 font-bold" @click="importSpreadsheet">
        {{ t('importHub.spreadsheetAction') }}
      </UButton>
    </section>

    <div class="flex flex-wrap items-start gap-5">
      <ImportHistory v-model:filter="filter" :history="hub.history" :accounts="historyAccounts" :kinds="filterKinds" />
      <ImportLayoutsPanel
        :bank="hub.bankLayouts"
        :positions="hub.positionLayouts"
        :operations="hub.operationLayouts"
        :accounts="accountsStore.accounts"
      />
    </div>
  </div>
</template>
