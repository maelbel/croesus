<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import type { TableColumn, TableRow } from '@nuxt/ui'
import type { Account, Transaction } from '../../api/types'
import { deltaColorClass, formatCurrency, formatDate } from '../../lib/format'
import EllipsisMenu from '../EllipsisMenu.vue'
import CategoryPicker from './CategoryPicker.vue'

const props = withDefaults(
  defineProps<{
    transactions: Transaction[]
    accounts: Account[]
    /** Show which account each row belongs to (the Cash flow page lists several). */
    showAccount?: boolean
  }>(),
  { showAccount: false },
)

const emit = defineEmits<{
  edit: [transaction: Transaction]
  remove: [transaction: Transaction]
  categorize: [transaction: Transaction, categoryId: number | null]
}>()

const { t } = useI18n()

const accountsById = computed(() => new Map(props.accounts.map((account) => [account.id, account])))

const columns = computed<TableColumn<Transaction>[]>(() => [
  { accessorKey: 'date', header: t('cashflow.columnDate') },
  { id: 'label', header: t('cashflow.columnLabel') },
  ...(props.showAccount ? [{ id: 'account', header: t('cashflow.columnAccount') }] : []),
  { id: 'category', header: t('cashflow.columnCategory') },
  { id: 'amount', header: t('cashflow.columnAmount'), meta: { class: { th: 'text-right', td: 'text-right whitespace-nowrap' } } },
  { id: 'actions', header: '', meta: { class: { td: 'text-right whitespace-nowrap' } } },
])

function menuItems(transaction: Transaction) {
  return [
    { label: t('common.edit'), icon: 'i-lucide-pencil', onSelect: () => emit('edit', transaction) },
    { label: t('common.delete'), icon: 'i-lucide-trash-2', color: 'rust' as const, onSelect: () => emit('remove', transaction) },
  ]
}
</script>

<template>
  <UTable :data="transactions" :columns="columns">
    <template #date-cell="{ row }: { row: TableRow<Transaction> }">
      <span class="text-sm whitespace-nowrap text-muted">{{ formatDate(row.original.date) }}</span>
    </template>
    <template #label-cell="{ row }: { row: TableRow<Transaction> }">
      <!-- Bank text is untrusted: always rendered as plain text, never as HTML. -->
      <div class="flex min-w-0 flex-col gap-0.5">
        <span class="truncate text-[15px] font-semibold" :title="row.original.label">{{ row.original.label_clean }}</span>
        <span v-if="row.original.note" class="truncate text-sm text-muted">{{ row.original.note }}</span>
      </div>
    </template>
    <template #account-cell="{ row }: { row: TableRow<Transaction> }">
      <span class="text-sm whitespace-nowrap text-muted">{{ accountsById.get(row.original.account_id)?.name ?? '—' }}</span>
    </template>
    <template #category-cell="{ row }: { row: TableRow<Transaction> }">
      <span class="inline-flex items-center gap-1">
        <CategoryPicker
          :model-value="row.original.category_id"
          size="xs"
          @update:model-value="emit('categorize', row.original, $event)"
        />
        <UTooltip v-if="row.original.category_source === 'rule'" :text="t('categories.setByRule')">
          <UIcon name="i-lucide-wand-sparkles" class="text-muted" />
        </UTooltip>
      </span>
    </template>
    <template #amount-cell="{ row }: { row: TableRow<Transaction> }">
      <span class="text-[15px] font-semibold" :class="deltaColorClass(Number(row.original.amount))">
        {{ formatCurrency(row.original.amount, accountsById.get(row.original.account_id)?.currency) }}
      </span>
    </template>
    <template #actions-cell="{ row }: { row: TableRow<Transaction> }">
      <EllipsisMenu :items="menuItems(row.original)" size="xs" />
    </template>
  </UTable>
</template>
