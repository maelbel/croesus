<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import type { ValuationImport } from '../../../api/types'
import { useImportUndo } from '../../../composables/useImportUndo'
import { importPage } from '../../../lib/importHub'
import { useValuationImportStore } from '../../../stores/valuationImport'

// Step 4, Saved: what the import added and changed, and in how many accounts, with Undo right
// there, and the way back.
const props = defineProps<{ saved: ValuationImport }>()

const { t } = useI18n()
const flow = useValuationImportStore()
const undoImport = useImportUndo(flow.undo, (record) => t('valuationImport.undoConfirm', { file: record.file_name }))

const summary = computed(() =>
  [
    t('valuationImport.addedCount', props.saved.added_count),
    t('valuationImport.changedCount', props.saved.changed_count),
    t('valuationImport.inAccounts', props.saved.account_ids.length),
  ].join(' · '),
)

function undo() {
  return undoImport(props.saved)
}
</script>

<template>
  <section aria-labelledby="valuations-saved-title" class="neu-surface flex flex-wrap items-center gap-5 bg-default px-7 py-6">
    <span aria-hidden="true" class="flex size-14 flex-none items-center justify-center rounded-2xl bg-accented text-primary">
      <UIcon :name="saved.undone_at ? 'i-lucide-undo-2' : 'i-lucide-circle-check'" class="size-6.5" />
    </span>
    <div class="min-w-0 flex-[1_1_320px]">
      <h2 id="valuations-saved-title" class="text-lg font-extrabold">
        {{ saved.undone_at ? t('valuationImport.undoneTitle') : t('valuationImport.savedTitle') }}
      </h2>
      <p class="mt-0.5 text-sm text-muted">{{ saved.undone_at ? t('positionImport.undoneHint') : summary }}</p>
    </div>
    <div class="flex flex-wrap gap-2.5">
      <UButton v-if="saved.can_undo && !saved.undone_at" variant="outline" color="neutral" class="min-h-11 rounded-full px-4.5" @click="undo">
        {{ t('imports.undo') }}
      </UButton>
      <UButton :to="importPage()" class="min-h-11 rounded-full px-5 font-extrabold">
        {{ t('valuationImport.backToImport') }}
      </UButton>
    </div>
  </section>
</template>
