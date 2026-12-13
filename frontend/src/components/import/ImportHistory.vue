<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import type { Account } from '../../api/types'
import { useImportUndo } from '../../composables/useImportUndo'
import { formatCurrency, formatDate, formatDayMonth } from '../../lib/format'
import { filterHistory, importAccountIds, type HistoryFilter, type HistoryKind, type ImportRecord } from '../../lib/importHub'
import { formatLabel, importCheck, type CheckTone } from '../../lib/imports'
import { useImportHubStore } from '../../stores/importHub'

// The Import page's history: every import of every kind, newest first, each with its file, kind,
// account, what it added or changed, and Undo while that's possible (each kind's own rules, which
// the server applies). An undone import stays, greyed. Filtered by account and kind.
const props = defineProps<{ history: ImportRecord[]; accounts: Account[]; kinds: HistoryKind[] }>()
const filter = defineModel<HistoryFilter>('filter', { required: true })

const { t } = useI18n()
const hub = useImportHubStore()

const accountsById = computed(() => new Map(props.accounts.map((account) => [account.id, account])))
const thisYear = String(new Date().getFullYear())
const TONE_CLASS: Record<CheckTone, string> = { ok: 'text-primary font-bold', warn: 'text-warning font-bold', muted: 'text-muted' }

const ALL = 'all'
const accountOptions = computed(() => [
  { label: t('importHub.allAccounts'), value: ALL },
  ...props.accounts.map((account) => ({ label: account.name, value: String(account.id) })),
])
const kindOptions = computed(() => [
  { label: t('importHub.allKinds'), value: ALL },
  ...props.kinds.map((kind) => ({ label: t(`importHub.kind_${kind}`), value: kind })),
])
const accountFilter = computed({
  get: () => (filter.value.account === null ? ALL : String(filter.value.account)),
  set: (value: string) => (filter.value = { ...filter.value, account: value === ALL ? null : Number(value) }),
})
const kindFilter = computed({
  get: () => filter.value.kind ?? ALL,
  set: (value: string) => (filter.value = { ...filter.value, kind: value === ALL ? null : (value as HistoryKind) }),
})

/** What the import did, as its own kind words it, and (for a bank file) its balance check. */
function result(row: ImportRecord): { summary: string; check: { text: string; class: string } | null } {
  switch (row.kind) {
    case 'bank': {
      const { record } = row
      const check = importCheck(record)
      const currency = accountsById.value.get(record.account_id)?.currency
      const params = 'amount' in check.params ? { amount: formatCurrency(check.params.amount, currency) } : check.params
      return {
        summary: t('importHub.bankSummary', { added: record.new_count, skipped: record.duplicate_count }),
        check: { text: check.count !== undefined ? t(check.key, params, check.count) : t(check.key, params), class: TONE_CLASS[check.tone] },
      }
    }
    case 'positions': {
      const { record } = row
      const counts = [
        t('positionImport.addedCount', record.added_count),
        t('positionImport.changedCount', record.changed_count),
        t('positionImport.removedCount', record.removed_count),
      ]
      return { summary: counts.join(' · '), check: null }
    }
    case 'operations':
      return { summary: t('operationImport.addedSummary', { count: row.record.new_count }, row.record.new_count), check: null }
    case 'spreadsheet': {
      const { record } = row
      const counts = [t('valuationImport.addedCount', record.added_count), t('valuationImport.changedCount', record.changed_count)]
      return { summary: counts.join(' · '), check: null }
    }
  }
}

/** The account an import went into, or each of a spreadsheet's. */
function accountNames(row: ImportRecord): string {
  const names = importAccountIds(row).map((id) => accountsById.value.get(id)?.name ?? '—')
  return names.length ? names.join(', ') : '—'
}

function undoneText(row: ImportRecord): string {
  if (row.kind === 'positions' || row.kind === 'spreadsheet') return t('positionImport.undone')
  const removed = row.record.removed_count ?? row.record.new_count
  return t('importHub.undone', { count: removed }, removed)
}

const rows = computed(() =>
  filterHistory(props.history, filter.value).map((row) => {
    const day = row.record.imported_at.slice(0, 10)
    return {
      row,
      key: `${row.kind}-${row.record.id}`,
      when: day.startsWith(thisYear) ? formatDayMonth(day) : formatDate(day),
      format: formatLabel(row.record.format),
      account: accountNames(row),
      ...result(row),
      undone: row.record.undone_at !== null,
    }
  }),
)

const undo = useImportUndo<ImportRecord>(hub.undo, (row) => {
  const { file_name: file } = row.record
  switch (row.kind) {
    case 'bank':
      return t('imports.undoConfirm', { count: row.record.new_count, file }, row.record.new_count)
    case 'positions':
      return t('positionImport.undoConfirm', { file })
    case 'operations':
      return t('operationImport.undoConfirm', { count: row.record.new_count, file }, row.record.new_count)
    case 'spreadsheet':
      return t('valuationImport.undoConfirm', { file })
  }
})
</script>

<template>
  <section aria-labelledby="imports-history-title" class="neu-surface min-w-0 flex-[999_1_680px] overflow-hidden bg-default">
    <div class="flex flex-wrap items-center justify-between gap-3 px-6 pt-4.5 pb-2.5">
      <h2 id="imports-history-title" class="text-lg font-extrabold">{{ t('imports.historyTitle') }}</h2>
      <div class="flex flex-wrap gap-2">
        <USelect v-model="accountFilter" :items="accountOptions" :aria-label="t('importHub.filterAccount')" class="w-48" />
        <USelect v-if="kinds.length > 1" v-model="kindFilter" :items="kindOptions" :aria-label="t('importHub.filterKind')" class="w-40" />
      </div>
    </div>
    <div v-if="rows.length" class="overflow-x-auto">
      <table class="w-full min-w-180 border-collapse text-sm">
        <thead>
          <tr class="text-left text-xs text-muted">
            <th scope="col" class="px-6 py-2 font-bold">{{ t('imports.columnFile') }}</th>
            <th scope="col" class="px-3 py-2 font-bold">{{ t('importHub.columnKind') }}</th>
            <th scope="col" class="px-3 py-2 font-bold">{{ t('imports.columnAccount') }}</th>
            <th scope="col" class="px-3 py-2 font-bold">{{ t('importHub.columnResult') }}</th>
            <th scope="col" class="px-6 py-2"><span class="sr-only">{{ t('imports.columnActions') }}</span></th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="item in rows" :key="item.key" class="border-t border-default" :class="item.undone ? 'text-muted' : ''">
            <td class="px-6 py-3">
              <span class="block font-mono text-[13px] break-all">{{ item.row.record.file_name }}</span>
              <span class="block text-xs text-muted">{{ item.when }} · {{ item.format }}</span>
            </td>
            <td class="px-3 py-3 whitespace-nowrap">{{ t(`importHub.kind_${item.row.kind}`) }}</td>
            <td class="max-w-60 px-3 py-3">{{ item.account }}</td>
            <td class="px-3 py-3">
              <span class="block">{{ item.summary }}</span>
              <span v-if="item.check && !item.undone" class="block text-xs" :class="item.check.class">{{ item.check.text }}</span>
            </td>
            <td class="px-6 py-3 text-right whitespace-nowrap">
              <span v-if="item.undone" class="text-[13px] text-muted">{{ undoneText(item.row) }}</span>
              <UButton v-else-if="item.row.record.can_undo" variant="link" color="error" size="sm" class="min-h-11 font-bold" @click="undo(item.row)">
                {{ t('imports.undo') }}
              </UButton>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <p v-else class="border-t border-default px-6 py-4 text-sm text-muted">
      {{ history.length ? t('importHub.historyNoMatch') : t('imports.historyEmpty') }}
    </p>
    <p class="border-t border-default px-6 py-3 text-[13px] text-muted">{{ t('importHub.undoNote') }}</p>
  </section>
</template>
