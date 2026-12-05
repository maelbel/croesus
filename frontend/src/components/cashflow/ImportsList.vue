<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import type { TableColumn, TableRow } from '@nuxt/ui'
import type { Account, BankImport } from '../../api/types'
import { useCashflowStore } from '../../stores/cashflow'
import { useDeleteAction } from '../../composables/useDeleteAction'
import { formatDate } from '../../lib/format'

const props = defineProps<{ imports: BankImport[]; accounts: Account[] }>()

const { t } = useI18n()
const cashflowStore = useCashflowStore()
const remove = useDeleteAction('import')

const accountsById = computed(() => new Map(props.accounts.map((account) => [account.id, account])))

const columns = computed<TableColumn<BankImport>[]>(() => [
  { id: 'imported', header: t('cashflow.columnImportedAt') },
  { id: 'file', header: t('cashflow.columnFile') },
  { id: 'counts', header: t('cashflow.columnRows') },
  { id: 'actions', header: '', meta: { class: { td: 'text-right whitespace-nowrap' } } },
])

function undo(bankImport: BankImport) {
  return remove(t('cashflow.undoConfirm', { count: bankImport.new_count, file: bankImport.file_name }, bankImport.new_count), () =>
    cashflowStore.undoImport(bankImport),
  )
}
</script>

<template>
  <UTable :data="imports" :columns="columns">
    <template #imported-cell="{ row }: { row: TableRow<BankImport> }">
      <span class="text-sm whitespace-nowrap text-muted">{{ formatDate(row.original.imported_at.slice(0, 10)) }}</span>
    </template>
    <template #file-cell="{ row }: { row: TableRow<BankImport> }">
      <div class="flex min-w-0 flex-col gap-0.5">
        <span class="truncate text-[15px] font-semibold">{{ row.original.file_name }}</span>
        <span class="text-sm text-muted">{{ accountsById.get(row.original.account_id)?.name ?? '—' }}</span>
      </div>
    </template>
    <template #counts-cell="{ row }: { row: TableRow<BankImport> }">
      <span class="text-sm whitespace-nowrap text-muted">
        {{ t('cashflow.importCounts', { added: row.original.new_count, skipped: row.original.duplicate_count, rejected: row.original.rejected_count }) }}
      </span>
    </template>
    <template #actions-cell="{ row }: { row: TableRow<BankImport> }">
      <UTooltip :text="row.original.can_undo ? t('cashflow.undoHint') : t('cashflow.undoExpired')">
        <UButton
          variant="ghost"
          color="neutral"
          size="xs"
          icon="i-lucide-undo-2"
          :disabled="!row.original.can_undo"
          :label="t('cashflow.undo')"
          @click="undo(row.original)"
        />
      </UTooltip>
    </template>
  </UTable>
</template>
