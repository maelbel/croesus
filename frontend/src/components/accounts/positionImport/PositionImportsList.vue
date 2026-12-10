<script setup lang="ts">
import { computed, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import type { Account, PositionImport } from '../../../api/types'
import { useDeleteAction } from '../../../composables/useDeleteAction'
import { formatDate } from '../../../lib/format'
import { formatLabel } from '../../../lib/imports'
import { usePositionImportStore } from '../../../stores/positionImport'

// An investment account's past positions imports, newest first: each file with what it added,
// changed and removed, and Undo while it's possible (30 days, most recent first). An undone import
// stays, greyed.
const props = defineProps<{ account: Account }>()

const { t } = useI18n()
const flow = usePositionImportStore()
const confirmUndo = useDeleteAction('import')

watch(
  () => props.account.id,
  (id) => void flow.fetchHistory(id).catch(() => undefined),
  { immediate: true },
)

const rows = computed(() =>
  (flow.history[props.account.id] ?? []).map((record) => ({
    record,
    when: `${formatDate(record.imported_at.slice(0, 10))} · ${formatLabel(record.format)}`,
    summary: [
      t('positionImport.addedCount', record.added_count),
      t('positionImport.changedCount', record.changed_count),
      t('positionImport.removedCount', record.removed_count),
    ].join(' · '),
  })),
)

function undo(record: PositionImport) {
  return confirmUndo(t('positionImport.undoConfirm', { file: record.file_name }), () => flow.undo(record))
}
</script>

<template>
  <section v-if="rows.length" aria-labelledby="position-imports-title" class="flex flex-col gap-1">
    <h3 id="position-imports-title" class="text-sm font-extrabold">{{ t('positionImport.historyTitle') }}</h3>
    <ul class="m-0 list-none p-0">
      <li
        v-for="row in rows"
        :key="row.record.id"
        class="flex flex-wrap items-center justify-between gap-x-3 border-t border-default py-2"
        :class="row.record.undone_at ? 'text-muted' : ''"
      >
        <div class="min-w-0">
          <p class="font-mono text-[13px] break-all">{{ row.record.file_name }}</p>
          <p class="text-xs text-muted">{{ row.when }} · {{ row.summary }}</p>
        </div>
        <span v-if="row.record.undone_at" class="text-[13px] text-muted">{{ t('positionImport.undone') }}</span>
        <UButton v-else-if="row.record.can_undo" variant="link" color="error" size="sm" class="min-h-11 font-bold" @click="undo(row.record)">
          {{ t('imports.undo') }}
        </UButton>
      </li>
    </ul>
    <p class="text-xs text-muted">{{ t('positionImport.undoNote') }}</p>
  </section>
</template>
