<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import type { Account, Currency, ImportPreviewRow } from '../../../api/types'
import { useImportFlowStore } from '../../../stores/importFlow'
import { useAccountsStore } from '../../../stores/accounts'
import { useCategoriesStore } from '../../../stores/categories'
import { useLiabilitiesStore } from '../../../stores/liabilities'
import { categoryPath } from '../../../lib/categories'
import { formatCurrency, formatDate, formatDayMonth } from '../../../lib/format'
import { formatLabel } from '../../../lib/imports'
import { dayBefore, fileSize, rowCategory, visibleRows } from '../../../lib/importFlow'
import TransactionFormModal from '../TransactionFormModal.vue'

// Step 3, Review, as the Review before saving artboard draws it: the file, what it adds, how the
// balances compare, and every row with the category it will get (and where that comes from).
// What's shown is what Save does: the server rehearsed the save to tell.
const props = defineProps<{ account: Account; currency?: Currency }>()
const emit = defineEmits<{ cancel: [] }>()

const { t, te } = useI18n()
const flow = useImportFlowStore()
const accountsStore = useAccountsStore()
const categoriesStore = useCategoriesStore()
const liabilitiesStore = useLiabilitiesStore()

const review = computed(() => flow.review)
const money = (value: string | number | null) => (value === null ? '—' : formatCurrency(value, props.currency))

const fileLine = computed(() => {
  const preview = review.value
  if (!preview || !flow.file) return ''
  const parts = [formatLabel(flow.inspection?.format === 'csv' ? 'csv' : preview.format)]
  if (preview.date_from && preview.date_to) parts.push(`${formatDayMonth(preview.date_from)} – ${formatDate(preview.date_to)}`)
  parts.push(t('importFlow.rowCount', { count: preview.rows.length }, preview.rows.length))
  parts.push(fileSize(flow.file.size))
  parts.push(t('importFlow.readOnce'))
  return parts.join(' · ')
})

const cards = computed(() => {
  const preview = review.value
  if (!preview) return []
  return [
    { value: preview.new_count, label: t('importFlow.cardNew'), hint: t('importFlow.cardNewHint'), accent: true },
    { value: preview.duplicate_count, label: t('importFlow.cardDuplicate'), hint: t('importFlow.cardDuplicateHint'), accent: false },
    {
      value: preview.sorted_by_rules ?? 0,
      label: t('importFlow.cardRules'),
      hint: t('importFlow.cardRulesHint', { count: preview.left_to_categorize ?? 0 }, preview.left_to_categorize ?? 0),
      accent: false,
    },
    {
      value: preview.rejected_count,
      label: t('importFlow.cardRejected'),
      hint: preview.rejected_count ? t('importFlow.cardRejectedHint') : t('importFlow.cardRejectedNone'),
      accent: false,
    },
  ]
})

const reconciliation = computed(() => review.value?.reconciliation ?? null)

// --- Rows ---

const showDuplicates = ref(false)

const accountName = (id: number) => accountsStore.accounts.find((a) => a.id === id)?.name ?? '—'
function categoryCell(row: ImportPreviewRow) {
  const category = rowCategory(row)
  const via = category.via ? `· ${t(`importFlow.via_${category.via}`)}` : ''
  switch (category.kind) {
    case 'transfer':
      return { text: t('importFlow.transferTo', { name: accountName(category.id) }), via, missing: false }
    case 'contribution':
      return { text: t('importFlow.contributionTo', { name: accountName(category.id) }), via, missing: false }
    case 'repayment': {
      const name = liabilitiesStore.liabilities.find((l) => l.id === category.id)?.name ?? '—'
      return { text: t('importFlow.repaymentOf', { name }), via, missing: false }
    }
    case 'category': {
      const found = categoriesStore.byId.get(category.id)
      return { text: found ? categoryPath(found, categoriesStore.byId, t, te) : '—', via, missing: false }
    }
    default:
      return { text: t('categories.none'), via, missing: row.status === 'new' }
  }
}

const rows = computed(() =>
  visibleRows(review.value?.rows ?? [], showDuplicates.value).map((row) => ({
    row,
    category: row.status === 'rejected' ? null : categoryCell(row),
  })),
)

const STATUS_CHIP = {
  new: 'border-primary/50 text-primary',
  duplicate: 'border-accented text-muted',
  rejected: 'border-error/50 text-error',
} as const

// --- Add the missing one ---

const transactionForm = ref<InstanceType<typeof TransactionFormModal> | null>(null)
function addMissing() {
  const r = reconciliation.value
  const preview = review.value
  if (!r?.difference || !preview?.date_from) return
  transactionForm.value?.openCreate(props.account.id, { amount: r.difference, date: dayBefore(preview.date_from) })
}
</script>

<template>
  <div v-if="!review" class="flex flex-col gap-6">
    <UAlert v-if="flow.error" color="rust" variant="subtle" icon="i-lucide-file-x" :title="t('importFlow.fileRejected')" :description="flow.error" />
    <p v-else class="text-sm text-muted">{{ t('importFlow.reading') }}</p>
    <div class="flex flex-wrap justify-end gap-2.5">
      <UButton variant="outline" color="neutral" class="min-h-11 rounded-full px-4.5" @click="emit('cancel')">{{ t('common.cancel') }}</UButton>
    </div>
  </div>

  <div v-else class="flex flex-col gap-6">
    <TransactionFormModal ref="transactionForm" :accounts="[account]" @saved="flow.loadReview()" />

    <section :aria-label="t('importFlow.fileTitle')" class="neu-surface flex flex-wrap items-center gap-4 bg-default px-6 py-5">
      <span aria-hidden="true" class="flex size-12 flex-none items-center justify-center rounded-[14px] bg-accented text-primary">
        <UIcon name="i-lucide-file-text" class="size-5.5" />
      </span>
      <div class="min-w-0 flex-[1_1_260px]">
        <p class="font-mono text-[15px] font-medium break-all">{{ flow.file?.name }}</p>
        <p class="mt-0.5 text-sm text-muted">{{ fileLine }}</p>
      </div>
      <UButton variant="outline" color="neutral" class="min-h-11 rounded-full px-4" @click="flow.start(null, account.id)">
        {{ t('importFlow.chooseAnother') }}
      </UButton>
    </section>

    <section :aria-label="t('importFlow.summary')" class="grid grid-cols-[repeat(auto-fit,minmax(200px,1fr))] gap-4">
      <div v-for="card in cards" :key="card.label" class="neu-surface bg-default px-5 py-4.5">
        <p class="text-[30px] leading-tight font-extrabold" :class="card.accent ? 'text-primary' : ''">{{ card.value }}</p>
        <p class="text-sm font-bold">{{ card.label }}</p>
        <p class="mt-0.5 text-[13px] text-muted">{{ card.hint }}</p>
      </div>
    </section>

    <section
      v-if="reconciliation?.status === 'mismatch'"
      aria-labelledby="import-balance-title"
      class="flex flex-wrap gap-4 rounded-2xl border border-warning/45 bg-warning/7 px-6 py-5"
    >
      <UIcon name="i-lucide-circle-alert" class="size-6 flex-none text-warning" aria-hidden="true" />
      <div class="min-w-0 flex-[1_1_420px]">
        <h2 id="import-balance-title" class="text-base font-extrabold text-warning">{{ t('importFlow.mismatchTitle') }}</h2>
        <p class="mt-1 mb-3.5 text-sm text-toned">
          {{ t('importFlow.mismatchHint', { date: review.date_from ? formatDayMonth(review.date_from) : '' }) }}
        </p>
        <div class="grid grid-cols-[repeat(auto-fit,minmax(160px,1fr))] gap-3">
          <div>
            <p class="text-xs text-muted">{{ t('importFlow.bankBalance') }}</p>
            <p class="text-lg font-extrabold">{{ money(reconciliation.file_balance) }}</p>
          </div>
          <div>
            <p class="text-xs text-muted">{{ t('importFlow.ledgerAfter') }}</p>
            <p class="text-lg font-extrabold">{{ money(reconciliation.ledger_balance) }}</p>
          </div>
          <div>
            <p class="text-xs text-muted">{{ t('importFlow.difference') }}</p>
            <p class="text-lg font-extrabold text-warning">{{ money(reconciliation.difference !== null ? -Number(reconciliation.difference) : null) }}</p>
          </div>
        </div>
      </div>
      <UButton
        variant="outline"
        color="warning"
        class="min-h-11 self-center rounded-full px-4 font-bold"
        :disabled="!review.date_from"
        @click="addMissing"
      >
        {{ t('importFlow.addMissing') }}
      </UButton>
    </section>
    <p v-else-if="reconciliation?.status === 'matched'" class="flex items-center gap-2 text-sm font-bold text-primary">
      <UIcon name="i-lucide-circle-check" class="size-5" aria-hidden="true" />
      {{ t('importFlow.matched', { amount: money(reconciliation.file_balance), date: reconciliation.file_balance_date ? formatDate(reconciliation.file_balance_date) : '' }) }}
    </p>
    <section v-else-if="reconciliation?.status === 'no_anchor' && reconciliation.file_balance !== null" class="neu-surface bg-default px-6 py-5">
      <UCheckbox
        v-model="flow.useFileBalance"
        :label="t('importFlow.useFileBalance', { amount: money(reconciliation.file_balance), date: reconciliation.file_balance_date ? formatDate(reconciliation.file_balance_date) : '' })"
        :description="t('importFlow.useFileBalanceHint')"
      />
    </section>
    <p v-else-if="reconciliation?.status === 'no_file_balance' && !reconciliation.has_anchor" class="neu-inset flex items-start gap-2 px-5 py-4 text-sm">
      <UIcon name="i-lucide-info" class="mt-0.5 size-5 flex-none text-muted" aria-hidden="true" />
      <span>{{ t('importFlow.noStartingBalance') }}</span>
    </p>

    <section aria-labelledby="import-rows-title" class="neu-surface overflow-hidden bg-default">
      <div class="flex flex-wrap items-center justify-between gap-3 border-b border-default px-5 py-4">
        <h2 id="import-rows-title" class="text-lg font-extrabold">{{ t('importFlow.rowsTitle') }}</h2>
        <UCheckbox
          v-if="review.duplicate_count"
          v-model="showDuplicates"
          :label="t('importFlow.showDuplicates', { count: review.duplicate_count }, review.duplicate_count)"
          class="min-h-11 items-center font-bold"
        />
      </div>
      <div class="overflow-x-auto">
        <table class="w-full min-w-190 border-collapse text-sm">
          <thead>
            <tr class="text-left text-xs text-muted">
              <th scope="col" class="px-5 py-2.5 font-bold">{{ t('importFlow.columnStatus') }}</th>
              <th scope="col" class="px-3 py-2.5 font-bold">{{ t('importFlow.columnDate') }}</th>
              <th scope="col" class="px-3 py-2.5 font-bold">{{ t('importFlow.columnBankLabel') }}</th>
              <th scope="col" class="px-3 py-2.5 font-bold">{{ t('importFlow.columnCategory') }}</th>
              <th scope="col" class="px-5 py-2.5 text-right font-bold">{{ t('importFlow.columnAmount') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="({ row, category }, index) in rows" :key="index" class="border-t border-default" :class="row.status === 'new' ? '' : 'text-muted'">
              <td class="px-5 py-3">
                <span class="inline-block rounded-full border px-2.5 py-0.5 text-xs font-extrabold whitespace-nowrap" :class="STATUS_CHIP[row.status]">
                  {{ t(`importFlow.status_${row.status}`) }}
                </span>
              </td>
              <td class="px-3 py-3 whitespace-nowrap">{{ row.date ? formatDayMonth(row.date) : '—' }}</td>
              <td class="px-3 py-3 font-mono text-[13px]">{{ row.label ?? row.reason }}</td>
              <td class="px-3 py-3 whitespace-nowrap">
                <template v-if="category">
                  <span :class="category.missing ? 'text-warning' : ''">{{ category.text }}</span>
                  <span v-if="category.via" class="ml-1 text-xs text-muted">{{ category.via }}</span>
                </template>
              </td>
              <td
                class="px-5 py-3 text-right font-extrabold whitespace-nowrap"
                :class="row.status === 'new' && Number(row.amount) > 0 ? 'text-primary' : ''"
              >
                {{ row.amount !== null ? formatCurrency(row.amount, currency) : '' }}
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <p class="border-t border-default px-5 py-3.5 text-[13px] text-muted">
        {{ t('importFlow.showing', { shown: rows.length, total: review.rows.length }) }}
      </p>
    </section>

    <UAlert v-if="flow.error" color="rust" variant="subtle" icon="i-lucide-circle-x" :title="t('importFlow.saveFailed')" :description="flow.error" />

    <div class="flex flex-wrap items-center justify-end gap-2.5 pt-1">
      <UButton v-if="flow.format === 'csv'" variant="ghost" color="neutral" class="min-h-11 rounded-full px-4" @click="flow.backToColumns()">
        {{ t('importFlow.backToColumns') }}
      </UButton>
      <UButton variant="outline" color="neutral" class="min-h-11 rounded-full px-4.5" @click="emit('cancel')">{{ t('common.cancel') }}</UButton>
      <UButton class="min-h-11 rounded-full px-5 font-extrabold" :disabled="review.new_count === 0" :loading="flow.busy" @click="flow.save()">
        {{ review.new_count ? t('importFlow.save', { count: review.new_count }, review.new_count) : t('importFlow.nothingToSave') }}
      </UButton>
    </div>
  </div>
</template>
