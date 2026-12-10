<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { OPERATION_TYPES, type OperationTypeChoice, type TypeLabel } from '../../../api/types'

// The broker's own type labels in the file ("Achat comptant", "Coupon"…), each with the type its
// rows get: Croesus's guess, or the user's choice. A label without one is flagged: its rows are
// rejected until it gets a type or is ignored. Labels come from the file: plain text only.
defineProps<{ labels: TypeLabel[] }>()
const emit = defineEmits<{ map: [label: string, choice: OperationTypeChoice] }>()

const { t } = useI18n()

const options = computed(() => [
  ...OPERATION_TYPES.map((value) => ({ value, label: t(`operationImport.type_${value}`) })),
  { value: 'ignore' as const, label: t('operationImport.ignoreRows') },
])
</script>

<template>
  <section aria-labelledby="operation-labels-title" class="neu-surface overflow-hidden bg-default">
    <h2 id="operation-labels-title" class="px-6 pt-4.5 pb-1 text-lg font-extrabold">{{ t('operationImport.labelsTitle') }}</h2>
    <p class="px-6 pb-3 text-sm text-muted">{{ t('operationImport.labelsHint') }}</p>
    <ul class="m-0 list-none p-0">
      <li
        v-for="item in labels"
        :key="item.label"
        :data-label="item.label"
        class="flex flex-wrap items-center justify-between gap-3 border-t border-default px-6 py-2.5"
      >
        <span class="min-w-0">
          <span class="font-mono text-[13px] break-all">{{ item.label }}</span>
          <span class="ml-2 text-xs text-muted">{{ t('operationImport.rowCount', { count: item.count }, item.count) }}</span>
          <span v-if="item.type === null" class="ml-2 text-xs font-bold text-warning">{{ t('operationImport.needsType') }}</span>
          <span v-else-if="item.guessed" class="ml-2 text-xs text-muted">{{ t('operationImport.guessed') }}</span>
        </span>
        <USelect
          :model-value="item.type ?? undefined"
          :items="options"
          :placeholder="t('operationImport.chooseType')"
          :aria-label="t('operationImport.typeFor', { label: item.label })"
          class="w-48"
          @update:model-value="emit('map', item.label, $event as OperationTypeChoice)"
        />
      </li>
    </ul>
  </section>
</template>
