<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  IMPORT_KINDS,
  importableAccounts,
  importKindsFor,
  importStepsRoute,
  isImportKind,
  resolveKind,
  type HistoryFilter,
  type ImportKind,
} from '../lib/importHub'
import { useAccountsStore } from '../stores/accounts'
import { useImportFlowStore } from '../stores/importFlow'
import { useImportHubStore } from '../stores/importHub'
import { useOperationImportStore } from '../stores/operationImport'
import { usePositionImportStore } from '../stores/positionImport'
import ImportChooser from '../components/import/ImportChooser.vue'
import ImportHistory from '../components/import/ImportHistory.vue'
import ImportLayoutsPanel from '../components/import/ImportLayoutsPanel.vue'

// Import (#195): one place for every kind of file. Drop a file, pick its account (cash accounts
// while Cash flow is shown, investment accounts always) and, for a broker's file, whether it holds
// positions or operations; the file then goes through that kind's own steps. Below, the history
// of every import with Undo, and the CSV layouts Croesus has learnt. ?account=… and ?kind=…
// (from an account's page, Transactions…) preselect the account and kind.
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
const filterKinds = computed(() => IMPORT_KINDS.filter((item) => item !== 'bank' || hub.cashflowVisible))
// The accounts the history can be filtered by: those with imports, and the one asked for.
const historyAccounts = computed(() => {
  const used = new Set(hub.history.map((row) => row.record.account_id))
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
    />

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
