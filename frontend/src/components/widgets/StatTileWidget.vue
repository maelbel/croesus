<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { statTileData } from '../../lib/widgetSources'
import { sparklineDefinition } from '../../lib/chartDefinitions'
import { formatCurrency, formatPercent, deltaColorClass } from '../../lib/format'

const { t } = useI18n()

const props = withDefaults(defineProps<{ source?: string; w?: number; h?: number; label?: string }>(), { source: undefined, w: 6, h: 1, label: '' })

const data = computed(() => (props.source ? statTileData(props.source) : null))

// As designed: a tall tile is a card like the others — label on top, a 34px figure, its note
// under it, any sparkline below. A one-row tile keeps the figure beside its sparkline, sized to
// its width, and only a wide one has room for the note.
const tall = computed(() => props.h > 1)
const numSize = computed(() => (tall.value || props.w >= 6 ? '34px' : props.w >= 4 ? '26px' : '21px'))
const showNote = computed(() => tall.value || props.w >= 6)

// The arrow always follows the real sign of the change; only the color flips for a "downGood"
// metric like debt, where a decrease is the good direction.
const colorValue = computed(() => {
  if (!data.value || data.value.deltaRatio === null) return null
  return data.value.downGood ? -data.value.deltaRatio : data.value.deltaRatio
})

const sparkHeight = computed(() => (props.h > 1 ? 64 : 40))
const sparkColor = computed(() => (colorValue.value === null ? 'var(--ui-text-muted)' : colorValue.value >= 0 ? 'var(--ui-primary)' : 'var(--ui-rust)'))
const sparkline = computed(() => {
  const spark = data.value?.spark
  return spark && spark.length >= 2 ? sparklineDefinition(spark, sparkColor.value) : null
})
</script>

<template>
  <div v-if="data" class="flex h-full gap-3 px-6 py-[22px]" :class="tall ? 'flex-col' : 'items-end'">
    <div class="flex min-w-0 flex-col justify-center">
      <span class="truncate text-xs font-bold tracking-[0.06em] text-muted uppercase">{{ label }}</span>
      <span class="mt-1.5 font-heading leading-[1.1] font-extrabold tracking-tight" :style="{ fontSize: numSize }">
        {{ data.formatted ?? formatCurrency(data.value, data.currency) }}
      </span>
      <span v-if="data.deltaRatio !== null" class="mt-1 flex items-center gap-1 text-sm font-bold" :class="deltaColorClass(colorValue)">
        <UIcon :name="data.deltaRatio >= 0 ? 'i-lucide-chevron-up' : 'i-lucide-chevron-down'" class="size-3.5" />
        {{ formatPercent(data.deltaRatio) }}
        <span v-if="data.note && showNote" class="font-normal text-muted">{{ data.note }}</span>
      </span>
      <span v-else-if="data.note && showNote" class="mt-1 text-sm text-muted" :class="tall ? '' : 'truncate'">{{ data.note }}</span>
    </div>
    <UChart
      v-if="sparkline"
      :definition="sparkline"
      :height="sparkHeight"
      :tooltip="false"
      :aria-label="t('dashboardGrid.sparklineAriaLabel')"
      :class="['min-w-0', tall ? 'mt-auto w-full flex-none' : 'flex-1']"
    />
  </div>
</template>
