<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import type { PositionImport } from '../../../api/types'
import { useDeleteAction } from '../../../composables/useDeleteAction'
import { usePositionImportStore } from '../../../stores/positionImport'

// Step 4, Saved: what changed in the account's holdings, with Undo right there, and the way back.
const props = defineProps<{ saved: PositionImport; accountName: string }>()

const { t } = useI18n()
const flow = usePositionImportStore()
const confirmUndo = useDeleteAction('import')

const summary = computed(() =>
  [
    t('positionImport.addedCount', props.saved.added_count),
    t('positionImport.changedCount', props.saved.changed_count),
    t('positionImport.removedCount', props.saved.removed_count),
  ].join(' · '),
)

function undo() {
  return confirmUndo(t('positionImport.undoConfirm', { file: props.saved.file_name }), () => flow.undo(props.saved))
}
</script>

<template>
  <section aria-labelledby="positions-saved-title" class="neu-surface flex flex-wrap items-center gap-5 bg-default px-7 py-6">
    <span aria-hidden="true" class="flex size-14 flex-none items-center justify-center rounded-2xl bg-accented text-primary">
      <UIcon :name="saved.undone_at ? 'i-lucide-undo-2' : 'i-lucide-circle-check'" class="size-6.5" />
    </span>
    <div class="min-w-0 flex-[1_1_320px]">
      <h2 id="positions-saved-title" class="text-lg font-extrabold">
        {{ saved.undone_at ? t('positionImport.undoneTitle', { account: accountName }) : t('positionImport.savedTitle', { account: accountName }) }}
      </h2>
      <p class="mt-0.5 text-sm text-muted">{{ saved.undone_at ? t('positionImport.undoneHint') : summary }}</p>
    </div>
    <div class="flex flex-wrap gap-2.5">
      <UButton v-if="saved.can_undo && !saved.undone_at" variant="outline" color="neutral" class="min-h-11 rounded-full px-4.5" @click="undo">
        {{ t('imports.undo') }}
      </UButton>
      <UButton :to="{ name: 'account', params: { id: saved.account_id } }" class="min-h-11 rounded-full px-5 font-extrabold">
        {{ t('positionImport.backToAccount') }}
      </UButton>
    </div>
  </section>
</template>
