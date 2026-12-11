<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import type { OperationImport } from '../../../api/types'
import { useImportUndo } from '../../../composables/useImportUndo'
import { useOperationImportStore } from '../../../stores/operationImport'

// Step 4, Saved: how many operations went into the account's ledger, with Undo right there, and
// the way back.
defineProps<{ saved: OperationImport; accountName: string }>()

const { t } = useI18n()
const flow = useOperationImportStore()
const undo = useImportUndo(flow.undo, (record) => t('operationImport.undoConfirm', { count: record.new_count, file: record.file_name }, record.new_count))
</script>

<template>
  <section aria-labelledby="operations-saved-title" class="neu-surface flex flex-wrap items-center gap-5 bg-default px-7 py-6">
    <span aria-hidden="true" class="flex size-14 flex-none items-center justify-center rounded-2xl bg-accented text-primary">
      <UIcon :name="saved.undone_at ? 'i-lucide-undo-2' : 'i-lucide-circle-check'" class="size-6.5" />
    </span>
    <div class="min-w-0 flex-[1_1_320px]">
      <h2 id="operations-saved-title" class="text-lg font-extrabold">
        <template v-if="saved.undone_at">{{ t('operationImport.undoneTitle', { account: accountName }) }}</template>
        <template v-else>{{ t('operationImport.savedTitle', { count: saved.new_count, account: accountName }, saved.new_count) }}</template>
      </h2>
      <p class="mt-0.5 text-sm text-muted">{{ saved.undone_at ? t('operationImport.undoneHint') : t('operationImport.savedHint') }}</p>
    </div>
    <div class="flex flex-wrap gap-2.5">
      <UButton v-if="saved.can_undo && !saved.undone_at" variant="outline" color="neutral" class="min-h-11 rounded-full px-4.5" @click="undo(saved)">
        {{ t('imports.undo') }}
      </UButton>
      <UButton :to="{ name: 'account', params: { id: saved.account_id } }" class="min-h-11 rounded-full px-5 font-extrabold">
        {{ t('positionImport.backToAccount') }}
      </UButton>
    </div>
  </section>
</template>
