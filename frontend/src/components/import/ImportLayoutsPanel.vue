<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import type { Account, CsvLayout, OperationCsvLayout, PositionCsvLayout, SavedCsvLayout } from '../../api/types'
import type { ImportKind } from '../../lib/importHub'
import { layoutSummary } from '../../lib/imports'
import CsvLayoutModal from '../cashflow/CsvLayoutModal.vue'

// "Saved CSV layouts", as the Imports artboard draws it: one card per account and kind of file
// whose CSV files Croesus has learnt to read. A bank layout can be edited here; a broker's is
// chosen again on its next file. OFX files need none.
const props = defineProps<{
  bank: SavedCsvLayout[]
  positions: { account_id: number; layout: PositionCsvLayout }[]
  operations: { account_id: number; layout: OperationCsvLayout }[]
  accounts: Account[]
}>()

const { t } = useI18n()

const accountName = (id: number) => props.accounts.find((account) => account.id === id)?.name ?? '—'

interface Card {
  key: string
  kind: ImportKind
  account: string
  summary: ReturnType<typeof layoutSummary>
  bank: SavedCsvLayout | null
}

const cards = computed<Card[]>(() => {
  const card = (kind: ImportKind, saved: { account_id: number; layout: CsvLayout | PositionCsvLayout | OperationCsvLayout }, bank: SavedCsvLayout | null) => ({
    key: `${kind}-${saved.account_id}`,
    kind,
    account: accountName(saved.account_id),
    summary: layoutSummary(saved.layout),
    bank,
  })
  return [
    ...props.bank.map((saved) => card('bank', saved, saved)),
    ...props.positions.map((saved) => card('positions', saved, null)),
    ...props.operations.map((saved) => card('operations', saved, null)),
  ].sort((a, b) => a.account.localeCompare(b.account))
})

const editing = ref<SavedCsvLayout | null>(null)
</script>

<template>
  <section aria-labelledby="csv-layouts-title" class="neu-surface min-w-0 flex-[1_1_320px] bg-default px-6 py-5">
    <h2 id="csv-layouts-title" class="mb-2.5 text-lg font-extrabold">{{ t('imports.layoutsTitle') }}</h2>

    <div class="flex flex-col gap-2.5">
      <div v-for="card in cards" :key="card.key" class="neu-inset px-4 py-3.5">
        <p class="text-[15px] font-extrabold">
          {{ card.account }} <span class="text-[13px] font-bold text-muted">· {{ t(`importHub.kind_${card.kind}`) }}</span>
        </p>
        <p class="mt-1 text-[13px] text-toned">
          {{ t('imports.layoutSeparator') }}
          <code class="font-mono">{{ card.summary.delimiter ?? t('csv.delimiter_tab') }}</code>
          · {{ t('imports.layoutDecimals') }} <code class="font-mono">{{ card.summary.decimalMark }}</code>
          <template v-if="card.summary.dateFormat">· {{ t('imports.layoutDates', { format: card.summary.dateFormat }) }}</template>
          <template v-if="card.summary.amountKey">· {{ t(card.summary.amountKey) }}</template>
          <template v-if="card.summary.skippedLines">
            · {{ t('imports.layoutSkipped', { count: card.summary.skippedLines }, card.summary.skippedLines) }}
          </template>
          · {{ card.summary.hasHeader ? t('imports.layoutHeader') : t('imports.layoutNoHeader') }}
        </p>
        <UButton v-if="card.bank" variant="link" size="sm" class="mt-1 min-h-11 px-0 font-bold" @click="editing = card.bank">
          {{ t('imports.editLayout') }}
        </UButton>
      </div>
      <p v-if="!cards.length" class="text-sm text-muted">{{ t('imports.layoutsEmpty') }}</p>
    </div>

    <p class="mt-3 text-[13px] text-muted">{{ t('imports.ofxNote') }}</p>

    <CsvLayoutModal :saved="editing" :account-name="editing ? accountName(editing.account_id) : ''" @close="editing = null" />
  </section>
</template>
