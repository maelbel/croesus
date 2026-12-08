<script setup lang="ts">
import { PERIODS, useTrendPeriod, type Period } from '../../lib/trendPeriod'

const props = defineProps<{ widgetId: string }>()
const period = useTrendPeriod(props.widgetId)

// As designed: small pills in a rounded track, the chosen one raised.
const items = PERIODS.map((p) => ({
  label: p,
  value: p,
  class: 'cursor-pointer rounded-full px-2 py-1 text-[11.5px] font-semibold',
  activeClass: 'bg-default shadow-sm hover:bg-default',
}))

// A period is always chosen: pressing the current one again keeps it.
function choose(value: unknown) {
  if (value) period.value = value as Period
}
</script>

<template>
  <UToggleGroup
    :items="items"
    :model-value="period"
    color="neutral"
    variant="link"
    active-color="neutral"
    active-variant="ghost"
    :ui="{ root: 'flex flex-none items-center gap-1 rounded-full bg-elevated p-0.5' }"
    @update:model-value="choose"
  />
</template>
