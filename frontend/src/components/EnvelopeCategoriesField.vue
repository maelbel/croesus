<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useCategoriesStore } from '../stores/categories'
import { categoryOptions } from '../lib/categories'

// Which cash flow categories fill an envelope. Empty: the envelope's amount is typed by hand, as
// before. Linked: it's what's left of the monthly target after this month's spending.
defineProps<{ modelValue: number[] }>()
const emit = defineEmits<{ 'update:modelValue': [value: number[]] }>()

const { t, te } = useI18n()
const categoriesStore = useCategoriesStore()
const items = computed(() => categoryOptions(categoriesStore.categories, t, te))
</script>

<template>
  <UFormField :label="t('envelopes.fieldCategories')" :hint="t('envelopes.fieldCategoriesHint')" class="sm:col-span-2">
    <USelectMenu
      :model-value="modelValue"
      :items="items"
      value-key="value"
      multiple
      :placeholder="t('envelopes.fieldCategoriesPlaceholder')"
      :search-input="{ placeholder: t('categories.search') }"
      class="w-full"
      @update:model-value="emit('update:modelValue', $event as number[])"
    >
      <template #item-label="{ item }">
        <span :class="item.depth === 1 ? 'pl-4' : 'font-semibold'">{{ item.label }}</span>
      </template>
    </USelectMenu>
  </UFormField>
</template>
