<script setup lang="ts" generic="Draft extends CsvDraftBase, Role extends string">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { CSV_DATE_FORMATS, CSV_DECIMAL_MARKS, CSV_DELIMITERS } from '../../api/types'
import { columnLetter, columnTitles, type ColumnMapping, type CsvDraftBase } from '../../lib/csvLayout'

// How to read a CSV file, as the CSV column mapping artboard draws it: the separator, decimal mark
// and (for a file with dates) date format as choices, then a role for each column ("Column A ·
// “Date”") above the file's own first lines. The roles depend on what the file holds, as `mapping`
// says: bank rows (CASH_COLUMNS) or broker positions. Lines before the header sit behind "Change",
// as they rarely need it. Cell text comes from the file and is rendered as plain text only. Without
// rows (editing a saved layout), only the columns' roles show. A workbook (XLSX) has no separator:
// `noDelimiter` leaves that choice out.
const props = defineProps<{
  modelValue: Draft
  mapping: ColumnMapping<Draft, Role>
  rows: string[][]
  columnCount: number
  noDelimiter?: boolean
}>()

const emit = defineEmits<{ 'update:modelValue': [value: Draft] }>()

const { t } = useI18n()

function update(patch: Partial<CsvDraftBase>) {
  emit('update:modelValue', { ...props.modelValue, ...patch })
}

const DELIMITER_NAMES = { ';': 'semicolon', ',': 'comma', '\t': 'tab', '|': 'pipe' } as const

const groups = computed(() => [
  ...(props.noDelimiter
    ? []
    : [
        {
          key: 'delimiter' as const,
          label: t('csv.delimiter'),
          options: CSV_DELIMITERS.map((value) => ({ value, text: value === '\t' ? t('csv.delimiter_tab') : value, title: t(`csv.delimiter_${DELIMITER_NAMES[value]}`) })),
        },
      ]),
  {
    key: 'decimal_mark' as const,
    label: t('csv.decimalMark'),
    options: CSV_DECIMAL_MARKS.map((value) => ({ value, text: value === ',' ? '1 234,56' : '1,234.56', title: value === ',' ? t('csv.decimalComma') : t('csv.decimalDot') })),
  },
  ...('date_format' in props.modelValue
    ? [
        {
          key: 'date_format' as const,
          label: t('csv.dateFormat'),
          options: CSV_DATE_FORMATS.map((value) => ({ value, text: value, title: value })),
        },
      ]
    : []),
])

const roleOptions = computed(() => props.mapping.roles.map((value) => ({ value, label: t(props.mapping.labelKey(value)) })))

const columns = computed(() => {
  const titles = columnTitles(props.rows, props.modelValue, props.columnCount)
  return titles.map((title, index) => {
    const letter = columnLetter(index)
    return { index, role: props.mapping.roleOf(props.modelValue, index), label: title === letter ? t('csv.columnLetter', { letter }) : t('csv.columnNamed', { letter, header: title }) }
  })
})

// The file's data lines: what's above the header, and the header itself, aren't data.
const dataRows = computed(() => props.rows.slice(props.modelValue.skip_rows + (props.modelValue.has_header ? 1 : 0)))

const changingHeader = ref(false)
const headerSummary = computed(() => {
  const parts = []
  if (props.modelValue.skip_rows) parts.push(t('csv.linesSkipped', { count: props.modelValue.skip_rows }, props.modelValue.skip_rows))
  parts.push(props.modelValue.has_header ? t('csv.oneHeaderRow') : t('csv.noHeaderRow'))
  return parts.join(' · ')
})

function setRole(column: number, role: Role) {
  emit('update:modelValue', props.mapping.withRole(props.modelValue, column, role))
}
</script>

<template>
  <div class="flex flex-col gap-6">
    <section :aria-label="t('csv.fileFormat')" class="neu-surface grid grid-cols-[repeat(auto-fit,minmax(220px,1fr))] gap-4 bg-default px-6 py-5">
      <div v-for="group in groups" :key="group.key">
        <p :id="`csv-${group.key}`" class="mb-2 text-[13px] font-bold text-toned">{{ group.label }}</p>
        <UToggleGroup
          :aria-labelledby="`csv-${group.key}`"
          :items="
            group.options.map((option) => ({
              label: option.text,
              value: option.value,
              title: option.title,
              class: 'min-h-11 cursor-pointer rounded-full px-3.5 font-mono text-[13px] font-medium',
            }))
          "
          :model-value="modelValue[group.key]"
          color="neutral"
          variant="outline"
          active-color="primary"
          active-variant="subtle"
          :ui="{ root: 'flex flex-wrap gap-1.5' }"
          @update:model-value="(value: unknown) => value != null && value !== '' && update({ [group.key]: value })"
        />
      </div>
      <div class="col-span-full flex flex-col gap-3 text-[13px] text-muted">
        <slot name="note" />
        <p class="flex flex-wrap items-center gap-x-2">
          <span>{{ headerSummary }}</span>
          <UButton variant="link" size="sm" class="min-h-11 px-0 font-bold" :aria-expanded="changingHeader" @click="changingHeader = !changingHeader">
            {{ t('csv.changeHeader') }}
          </UButton>
        </p>
        <div v-if="changingHeader" class="flex flex-wrap items-end gap-4">
          <UFormField :label="t('csv.skipRows')" :hint="t('csv.skipRowsHint')">
            <UInputNumber :model-value="modelValue.skip_rows" :min="0" :max="50" class="w-36" @update:model-value="update({ skip_rows: $event ?? 0 })" />
          </UFormField>
          <UCheckbox :model-value="modelValue.has_header" :label="t('csv.hasHeader')" class="min-h-11 items-center" @update:model-value="update({ has_header: $event === true })" />
        </div>
      </div>
    </section>

    <section aria-labelledby="csv-columns-title" class="neu-surface overflow-hidden bg-default">
      <h2 id="csv-columns-title" class="px-6 pt-4.5 pb-1 text-lg font-extrabold">{{ t('csv.columnsTitle') }}</h2>
      <p class="px-6 pb-3 text-sm text-muted">{{ t(mapping.hintKey) }}</p>
      <div class="overflow-x-auto">
        <table class="w-full border-collapse text-[13px]" :style="{ minWidth: `${Math.max(columnCount * 164, 320)}px` }">
          <thead>
            <tr>
              <th v-for="column in columns" :key="column.index" scope="col" class="px-3 py-2.5 text-left align-top">
                <label :for="`csv-column-${column.index}`" class="mb-1.5 block truncate text-xs font-bold text-muted" :title="column.label">{{ column.label }}</label>
                <USelect
                  :id="`csv-column-${column.index}`"
                  :model-value="column.role"
                  :items="roleOptions"
                  class="w-full min-w-32"
                  :ui="{ base: column.role === 'ignore' ? 'min-h-11 font-bold text-muted' : 'min-h-11 font-bold ring-primary' }"
                  @update:model-value="setRole(column.index, $event as Role)"
                />
              </th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(row, index) in dataRows" :key="index" class="border-t border-default">
              <td v-for="column in columnCount" :key="column" class="max-w-56 truncate px-3 py-2.5 font-mono whitespace-nowrap text-toned" :title="row[column - 1]">
                {{ row[column - 1] ?? '' }}
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
  </div>
</template>
