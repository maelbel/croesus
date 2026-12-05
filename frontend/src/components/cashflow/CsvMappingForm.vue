<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { CSV_DATE_FORMATS, CSV_DECIMAL_MARKS, CSV_DELIMITERS, type CsvLayoutDraft } from '../../api/types'
import { COLUMN_ROLES, columnRole, columnTitles, missingChoices, withColumnRole, type ColumnRole } from '../../lib/csvLayout'

// How to read a CSV file: reading settings, then a role for each column, shown on the file's own
// first lines so the user sees what they're mapping. Cell text comes from the bank and is
// rendered as plain text only.
const props = defineProps<{
  modelValue: CsvLayoutDraft
  rows: string[][]
  columnCount: number
}>()

const emit = defineEmits<{ 'update:modelValue': [value: CsvLayoutDraft] }>()

const { t } = useI18n()

function update(patch: Partial<CsvLayoutDraft>) {
  emit('update:modelValue', { ...props.modelValue, ...patch })
}

const delimiterOptions = computed(() =>
  CSV_DELIMITERS.map((value) => ({ value, label: t(`csv.delimiter_${{ ';': 'semicolon', ',': 'comma', '\t': 'tab', '|': 'pipe' }[value]}`) })),
)
const decimalOptions = computed(() =>
  CSV_DECIMAL_MARKS.map((value) => ({ value, label: value === ',' ? t('csv.decimalComma') : t('csv.decimalDot') })),
)
const dateOptions = CSV_DATE_FORMATS.map((value) => ({ value, label: value }))
const roleOptions = computed(() => COLUMN_ROLES.map((value) => ({ value, label: t(`csv.role_${value}`) })))

const titles = computed(() => columnTitles(props.rows, props.modelValue, props.columnCount))
const missing = computed(() => missingChoices(props.modelValue))

function setRole(column: number, role: ColumnRole) {
  emit('update:modelValue', withColumnRole(props.modelValue, column, role))
}

function rowClass(index: number) {
  if (index < props.modelValue.skip_rows) return 'text-dimmed line-through'
  if (props.modelValue.has_header && index === props.modelValue.skip_rows) return 'font-semibold text-toned'
  return ''
}
</script>

<template>
  <div class="flex flex-col gap-4">
    <div class="grid grid-cols-2 gap-3 sm:grid-cols-3">
      <UFormField :label="t('csv.delimiter')">
        <USelect :model-value="modelValue.delimiter ?? undefined" :items="delimiterOptions" class="w-full" @update:model-value="update({ delimiter: $event })" />
      </UFormField>
      <UFormField :label="t('csv.decimalMark')">
        <USelect :model-value="modelValue.decimal_mark ?? undefined" :items="decimalOptions" class="w-full" @update:model-value="update({ decimal_mark: $event })" />
      </UFormField>
      <UFormField :label="t('csv.dateFormat')">
        <USelect :model-value="modelValue.date_format ?? undefined" :items="dateOptions" class="w-full" @update:model-value="update({ date_format: $event })" />
      </UFormField>
      <UFormField :label="t('csv.skipRows')" :hint="t('csv.skipRowsHint')">
        <UInputNumber :model-value="modelValue.skip_rows" :min="0" :max="50" class="w-full" @update:model-value="update({ skip_rows: $event ?? 0 })" />
      </UFormField>
      <UFormField :label="t('csv.header')" class="sm:col-span-2">
        <UCheckbox :model-value="modelValue.has_header" :label="t('csv.hasHeader')" @update:model-value="update({ has_header: $event === true })" />
      </UFormField>
    </div>

    <div class="neu-inset max-h-[40vh] overflow-auto">
      <table class="w-full text-left text-sm">
        <thead class="sticky top-0 bg-default">
          <tr>
            <th v-for="(title, column) in titles" :key="column" class="min-w-36 p-2 align-top">
              <div class="flex flex-col gap-1.5">
                <span class="truncate text-xs text-muted" :title="title">{{ title }}</span>
                <USelect
                  :model-value="columnRole(modelValue, column)"
                  :items="roleOptions"
                  size="xs"
                  :aria-label="t('csv.columnRole', { column: title })"
                  @update:model-value="setRole(column, $event as ColumnRole)"
                />
              </div>
            </th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="(row, index) in rows" :key="index" :class="rowClass(index)" class="border-t border-default">
            <td v-for="column in columnCount" :key="column" class="max-w-56 truncate p-2" :title="row[column - 1]">{{ row[column - 1] ?? '' }}</td>
          </tr>
        </tbody>
      </table>
    </div>

    <p v-if="missing.length" class="text-sm text-muted">
      {{ t('csv.stillNeeded') }} {{ missing.map((key) => t(key)).join(', ') }}
    </p>
  </div>
</template>
