<script setup lang="ts">
import { computed, inject } from 'vue'
import { useI18n } from 'vue-i18n'
import { WIDGET_GRID_CONTEXT } from '../../lib/widgetGridContext'
import { widgetHeaderLink } from '../../lib/widgetHeaderLink'

// The small link at the right of a widget's header, as designed: "All" on upcoming bills,
// "Categories" on spending by category. Nothing for widgets without one.
const props = defineProps<{ widgetId: string }>()

const { t } = useI18n()
const ctx = inject(WIDGET_GRID_CONTEXT)
const link = computed(() => {
  const widget = ctx?.widgets.value.find((w) => w.id === props.widgetId)
  return widget ? widgetHeaderLink(widget) : null
})
</script>

<template>
  <RouterLink v-if="link" :to="link.to" class="text-[13px] font-bold text-primary hover:underline">{{ t(link.labelKey) }}</RouterLink>
</template>
