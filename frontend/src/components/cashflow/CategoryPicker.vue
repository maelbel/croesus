<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useCategoriesStore } from '../../stores/categories'
import { categoryOptions, categoryPath } from '../../lib/categories'

// Searchable category picker: parents with their subcategories indented below, and an
// "Uncategorized" choice unless `required`. Typing filters by name.
const props = withDefaults(
  defineProps<{
    modelValue: number | null
    required?: boolean
    size?: 'xs' | 'sm' | 'md'
    placeholder?: string
    autofocus?: boolean
    /** Label of the empty choice: "Uncategorized" by default, e.g. "All categories" in a filter. */
    noneLabel?: string
  }>(),
  { required: false, size: 'sm', placeholder: undefined, autofocus: false, noneLabel: undefined },
)

const emit = defineEmits<{ 'update:modelValue': [value: number | null] }>()

const { t, te } = useI18n()
const categoriesStore = useCategoriesStore()

const NONE = -1

const items = computed(() => [
  ...(props.required ? [] : [{ label: props.noneLabel ?? t('categories.none'), value: NONE, depth: 0 as const }]),
  ...categoryOptions(categoriesStore.categories, t, te),
])

const selected = computed(() => props.modelValue ?? (props.required ? undefined : NONE))
const selectedLabel = computed(() => {
  const category = props.modelValue !== null ? categoriesStore.byId.get(props.modelValue) : undefined
  return category ? categoryPath(category, categoriesStore.byId, t, te) : undefined
})

function select(value: number) {
  emit('update:modelValue', value === NONE ? null : value)
}
</script>

<template>
  <USelectMenu
    :model-value="selected"
    :items="items"
    value-key="value"
    :size="size"
    :placeholder="placeholder ?? t('categories.pick')"
    :search-input="{ placeholder: t('categories.search'), autofocus }"
    :autofocus="autofocus"
    class="min-w-44"
    @update:model-value="select($event as number)"
  >
    <template #default>
      <span v-if="selectedLabel" class="truncate">{{ selectedLabel }}</span>
      <span v-else class="truncate text-dimmed">{{ placeholder ?? noneLabel ?? t('categories.none') }}</span>
    </template>
    <template #item-label="{ item }">
      <span :class="item.depth === 1 ? 'pl-4' : 'font-semibold'">{{ item.label }}</span>
    </template>
  </USelectMenu>
</template>
