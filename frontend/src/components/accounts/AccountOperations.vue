<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { OPERATION_TYPES, type Account, type OperationImport, type OperationType } from '../../api/types'
import { useImportUndo } from '../../composables/useImportUndo'
import { formatDate } from '../../lib/format'
import { formatLabel } from '../../lib/imports'
import { importPage } from '../../lib/importHub'
import { canChange } from '../../lib/sharing'
import { useOperationImportStore } from '../../stores/operationImport'
import OperationsTable from './operationImport/OperationsTable.vue'

// An investment account's operations ledger, at the end of its details (closed by default): its
// operations newest first, a type filter and "Show more", importing more from the broker's
// history, and the past imports with Undo.
const props = defineProps<{ account: Account }>()

const { t } = useI18n()
const store = useOperationImportStore()

const open = ref(false)
const types = ref<OperationType[]>([])
const list = computed(() => store.lists[props.account.id] ?? null)
const history = computed(() => store.history[props.account.id] ?? [])

// Another member's shared account (#206): its operations, without importing or its import history.
const editable = computed(() => canChange(props.account))

function load() {
  void store.fetchOperations(props.account.id, types.value).catch(() => undefined)
  if (editable.value) void store.fetchHistory(props.account.id).catch(() => undefined)
}
watch(
  () => props.account.id,
  () => {
    types.value = []
    load()
  },
  { immediate: true },
)
watch(types, () => void store.fetchOperations(props.account.id, types.value).catch(() => undefined))

const typeOptions = computed(() => OPERATION_TYPES.map((value) => ({ value, label: t(`operationImport.type_${value}`) })))
const remaining = computed(() => (list.value ? list.value.total - list.value.items.length : 0))

const undo = useImportUndo(store.undo, (record: OperationImport) =>
  t('operationImport.undoConfirm', { count: record.new_count, file: record.file_name }, record.new_count),
)
const imports = computed(() =>
  history.value.map((record) => ({
    record,
    when: `${formatDate(record.imported_at.slice(0, 10))} · ${formatLabel(record.format)}`,
    summary: record.undone_at
      ? t('operationImport.removedSummary', { count: record.removed_count ?? 0 }, record.removed_count ?? 0)
      : t('operationImport.addedSummary', { count: record.new_count }, record.new_count),
  })),
)
</script>

<template>
  <section class="border-t border-default pt-4">
    <button type="button" class="flex min-h-11 w-full cursor-pointer items-center justify-between gap-3 text-left" :aria-expanded="open" @click="open = !open">
      <span class="text-[15px] font-extrabold">{{ t('operationImport.sectionTitle', { count: list?.total ?? 0 }, list?.total ?? 0) }}</span>
      <UIcon name="i-lucide-chevron-down" class="size-4 text-muted transition-transform" :class="open ? 'rotate-180' : ''" aria-hidden="true" />
    </button>

    <div v-if="open" class="flex flex-col gap-3.5 pt-2">
      <div class="flex flex-wrap items-center justify-between gap-2">
        <USelect
          v-model="types"
          :items="typeOptions"
          multiple
          :placeholder="t('operationImport.allTypes')"
          :aria-label="t('operationImport.filterTypes')"
          class="w-56"
        />
        <UButton
          v-if="editable"
          :to="importPage({ account: account.id, kind: 'operations' })"
          variant="outline"
          color="neutral"
          icon="i-lucide-file-up"
          class="min-h-11 rounded-full px-4 font-bold"
        >
          {{ t('operationImport.entry') }}
        </UButton>
      </div>

      <template v-if="list?.items.length">
        <OperationsTable :rows="list.items" :currency="account.currency" />
        <UButton
          v-if="remaining > 0"
          variant="ghost"
          color="neutral"
          class="min-h-11 self-center rounded-full px-4 font-bold"
          :loading="list.loading"
          @click="store.fetchMoreOperations(account.id)"
        >
          {{ t('operationImport.showMore', { count: remaining }, remaining) }}
        </UButton>
      </template>
      <p v-else-if="list && !list.loading" class="text-sm text-muted">
        {{ types.length ? t('operationImport.noneOfType') : t('operationImport.empty') }}
      </p>

      <section v-if="editable && imports.length" aria-labelledby="operation-imports-title" class="flex flex-col gap-1">
        <h3 id="operation-imports-title" class="text-sm font-extrabold">{{ t('operationImport.historyTitle') }}</h3>
        <ul class="m-0 list-none p-0">
          <li
            v-for="row in imports"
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
        <p class="text-xs text-muted">{{ t('operationImport.undoNote') }}</p>
      </section>
    </div>
  </section>
</template>
