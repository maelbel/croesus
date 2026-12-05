<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useToast } from '@nuxt/ui/composables'
import type { TableColumn, TableRow } from '@nuxt/ui'
import type { Account, ImportPreview, ImportPreviewRow } from '../../api/types'
import { useCashflowStore } from '../../stores/cashflow'
import { useValuationsStore } from '../../stores/valuations'
import { errorMessage } from '../../lib/errors'
import { deltaColorClass, formatCurrency, formatDate } from '../../lib/format'
import ReconciliationAlert from './ReconciliationAlert.vue'

// Import an OFX/QFX file in two steps: pick a file to see what it would add (nothing is saved),
// then confirm. The server re-reads the file on confirm, so it's never kept in between.
const props = defineProps<{
  open: boolean
  accounts: Account[]
  /** Preselected account, e.g. when importing from an account's page. */
  accountId?: number
}>()

const emit = defineEmits<{ 'update:open': [value: boolean] }>()

const { t } = useI18n()
const toast = useToast()
const cashflowStore = useCashflowStore()
const valuationsStore = useValuationsStore()

const selectedAccountId = ref<number | undefined>(undefined)
const file = ref<File | null>(null)
const preview = ref<ImportPreview | null>(null)
const previewError = ref<string | null>(null)
const previewing = ref(false)
const importing = ref(false)
const useFileBalance = ref(true)

const account = computed(() => props.accounts.find((a) => a.id === selectedAccountId.value))
const accountOptions = computed(() => props.accounts.map((a) => ({ label: a.name, value: a.id })))

watch(
  () => props.open,
  (open) => {
    if (!open) return
    selectedAccountId.value = props.accountId ?? props.accounts[0]?.id
    file.value = null
    preview.value = null
    previewError.value = null
    useFileBalance.value = true
  },
  { immediate: true },
)

async function runPreview() {
  preview.value = null
  previewError.value = null
  if (!file.value || selectedAccountId.value === undefined) return
  previewing.value = true
  try {
    preview.value = await cashflowStore.previewImport(selectedAccountId.value, file.value)
  } catch (error) {
    previewError.value = errorMessage(error, t('cashflow.previewFailed'))
  } finally {
    previewing.value = false
  }
}

watch([file, selectedAccountId], runPreview)

const offerStartingBalance = computed(
  () => preview.value?.reconciliation.status === 'no_anchor' && preview.value.reconciliation.file_balance !== null,
)

async function confirmImport() {
  if (!file.value || selectedAccountId.value === undefined || !preview.value) return
  const accountId = selectedAccountId.value
  const reconciliation = preview.value.reconciliation
  importing.value = true
  try {
    const result = await cashflowStore.commitImport(accountId, file.value)
    if (offerStartingBalance.value && useFileBalance.value) {
      await valuationsStore.create({
        account_id: accountId,
        date: reconciliation.file_balance_date!,
        value: reconciliation.file_balance!,
        note: null,
      })
      await cashflowStore.refreshAfterLedgerChange(accountId)
    }
    toast.add({ title: t('cashflow.imported', { count: result.new_count }, result.new_count), color: 'primary' })
    emit('update:open', false)
  } catch (error) {
    toast.add({ title: t('cashflow.importFailed'), description: errorMessage(error), color: 'rust' })
  } finally {
    importing.value = false
  }
}

const STATUS_COLOR = { new: 'primary', duplicate: 'neutral', rejected: 'rust' } as const

const columns = computed<TableColumn<ImportPreviewRow>[]>(() => [
  { id: 'status', header: '' },
  { id: 'date', header: t('cashflow.columnDate') },
  { id: 'label', header: t('cashflow.columnLabel') },
  { id: 'amount', header: t('cashflow.columnAmount'), meta: { class: { th: 'text-right', td: 'text-right whitespace-nowrap' } } },
])
</script>

<template>
  <USlideover
    :open="open"
    side="right"
    :title="t('cashflow.importTitle')"
    :description="t('cashflow.importDescription')"
    :ui="{ content: 'sm:max-w-[720px]' }"
    @update:open="emit('update:open', $event)"
  >
    <template #body>
      <div class="flex flex-col gap-5">
        <UFormField :label="t('cashflow.fieldAccount')">
          <USelect v-model="selectedAccountId" :items="accountOptions" :disabled="accountId !== undefined" class="w-full" />
        </UFormField>

        <UFileUpload
          v-model="file"
          accept=".ofx,.qfx"
          :label="t('cashflow.dropFile')"
          :description="t('cashflow.dropFileHint')"
          class="min-h-32 w-full"
        />

        <p v-if="previewing" class="text-sm text-muted">{{ t('cashflow.reading') }}</p>
        <UAlert v-if="previewError" color="rust" variant="subtle" icon="i-lucide-file-x" :title="t('cashflow.fileRejected')" :description="previewError" />

        <template v-if="preview">
          <div class="flex flex-wrap gap-2">
            <UBadge color="primary" variant="subtle">{{ t('cashflow.countNew', { count: preview.new_count }, preview.new_count) }}</UBadge>
            <UBadge color="neutral" variant="subtle">{{ t('cashflow.countDuplicate', { count: preview.duplicate_count }, preview.duplicate_count) }}</UBadge>
            <UBadge v-if="preview.rejected_count" color="rust" variant="subtle">
              {{ t('cashflow.countRejected', { count: preview.rejected_count }, preview.rejected_count) }}
            </UBadge>
          </div>

          <ReconciliationAlert :reconciliation="preview.reconciliation" :currency="account?.currency" />
          <UCheckbox
            v-if="offerStartingBalance"
            v-model="useFileBalance"
            :label="t('cashflow.saveFileBalance', { amount: formatCurrency(preview.reconciliation.file_balance!, account?.currency), date: formatDate(preview.reconciliation.file_balance_date!) })"
            :description="t('cashflow.saveFileBalanceHint')"
          />

          <UTable :data="preview.rows" :columns="columns" class="max-h-[50vh]" sticky>
            <template #status-cell="{ row }: { row: TableRow<ImportPreviewRow> }">
              <UBadge :color="STATUS_COLOR[row.original.status]" variant="outline" size="sm">
                {{ t(`cashflow.status_${row.original.status}`) }}
              </UBadge>
            </template>
            <template #date-cell="{ row }: { row: TableRow<ImportPreviewRow> }">
              <span class="text-sm whitespace-nowrap text-muted">{{ row.original.date ? formatDate(row.original.date) : '—' }}</span>
            </template>
            <template #label-cell="{ row }: { row: TableRow<ImportPreviewRow> }">
              <span class="text-sm" :class="row.original.status === 'duplicate' ? 'text-muted' : ''">
                {{ row.original.label ?? row.original.reason }}
              </span>
            </template>
            <template #amount-cell="{ row }: { row: TableRow<ImportPreviewRow> }">
              <span v-if="row.original.amount !== null" class="text-sm font-semibold" :class="deltaColorClass(Number(row.original.amount))">
                {{ formatCurrency(row.original.amount, account?.currency) }}
              </span>
            </template>
          </UTable>
        </template>
      </div>
    </template>
    <template #footer>
      <div class="flex flex-1 justify-end gap-2.5">
        <UButton variant="ghost" color="neutral" :label="t('common.cancel')" @click="emit('update:open', false)" />
        <UButton
          :label="preview ? t('cashflow.confirmImport', { count: preview.new_count }, preview.new_count) : t('cashflow.confirmImportEmpty')"
          :disabled="!preview || preview.new_count === 0"
          :loading="importing"
          @click="confirmImport"
        />
      </div>
    </template>
  </USlideover>
</template>
