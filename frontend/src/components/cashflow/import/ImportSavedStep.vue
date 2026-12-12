<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import type { BankImport } from '../../../api/types'
import { cashflowTab } from '../../../lib/cashflowTabs'
import { importPage } from '../../../lib/importHub'

// Step 4, Saved: what went into the ledger, and where to go next.
defineProps<{ saved: BankImport; accountName: string }>()

const { t } = useI18n()
</script>

<template>
  <section aria-labelledby="import-saved-title" class="neu-surface flex flex-wrap items-center gap-5 bg-default px-7 py-6">
    <span aria-hidden="true" class="flex size-14 flex-none items-center justify-center rounded-2xl bg-accented text-primary">
      <UIcon name="i-lucide-circle-check" class="size-6.5" />
    </span>
    <div class="min-w-0 flex-[1_1_320px]">
      <h2 id="import-saved-title" class="text-lg font-extrabold">
        {{ t('importFlow.savedTitle', { count: saved.new_count, account: accountName }, saved.new_count) }}
      </h2>
      <p class="mt-0.5 text-sm text-muted">{{ t('importFlow.savedHint') }}</p>
    </div>
    <div class="flex flex-wrap gap-2.5">
      <UButton :to="importPage()" variant="outline" color="neutral" class="min-h-11 rounded-full px-4.5">{{ t('importFlow.backToImports') }}</UButton>
      <UButton :to="cashflowTab('transactions')" class="min-h-11 rounded-full px-5 font-extrabold">{{ t('importFlow.seeTransactions') }}</UButton>
    </div>
  </section>
</template>
