<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import type { Account, SavedCsvLayout } from '../../api/types'
import { layoutSummary } from '../../lib/imports'
import CsvLayoutModal from './CsvLayoutModal.vue'

// "Saved CSV layouts", as the Imports artboard draws it: one card per account whose CSV files
// Croesus has learnt to read, each with Edit layout. OFX files need none.
const props = defineProps<{ layouts: SavedCsvLayout[]; accounts: Account[] }>()

const { t } = useI18n()

const accountName = (id: number) => props.accounts.find((account) => account.id === id)?.name ?? '—'
const cards = computed(() =>
  props.layouts.map((saved) => ({ saved, account: accountName(saved.account_id), summary: layoutSummary(saved.layout) })),
)

const editing = ref<SavedCsvLayout | null>(null)
</script>

<template>
  <section aria-labelledby="csv-layouts-title" class="neu-surface min-w-0 flex-[1_1_320px] bg-default px-6 py-5">
    <h2 id="csv-layouts-title" class="mb-2.5 text-lg font-extrabold">{{ t('imports.layoutsTitle') }}</h2>

    <div class="flex flex-col gap-2.5">
      <div v-for="card in cards" :key="card.saved.account_id" class="neu-inset px-4 py-3.5">
        <p class="text-[15px] font-extrabold">{{ card.account }}</p>
        <p class="mt-1 text-[13px] text-toned">
          {{ t('imports.layoutSeparator') }}
          <code class="font-mono">{{ card.summary.delimiter ?? t('csv.delimiter_tab') }}</code>
          · {{ t('imports.layoutDecimals') }} <code class="font-mono">{{ card.summary.decimalMark }}</code>
          · {{ t('imports.layoutDates', { format: card.summary.dateFormat }) }}
          · {{ t(card.summary.amountKey) }}
          <template v-if="card.summary.skippedLines">
            · {{ t('imports.layoutSkipped', { count: card.summary.skippedLines }, card.summary.skippedLines) }}
          </template>
          · {{ card.summary.hasHeader ? t('imports.layoutHeader') : t('imports.layoutNoHeader') }}
        </p>
        <UButton variant="link" size="sm" class="mt-1 min-h-11 px-0 font-bold" @click="editing = card.saved">
          {{ t('imports.editLayout') }}
        </UButton>
      </div>
      <p v-if="!cards.length" class="text-sm text-muted">{{ t('imports.layoutsEmpty') }}</p>
    </div>

    <p class="mt-3 text-[13px] text-muted">{{ t('imports.ofxNote') }}</p>

    <CsvLayoutModal :saved="editing" :account-name="editing ? accountName(editing.account_id) : ''" @close="editing = null" />
  </section>
</template>
