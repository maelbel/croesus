<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { stepBar, type ImportStep } from '../../../lib/importFlow'

// The import's step bar, as the artboards draw it: done steps ticked, the current one outlined.
const props = defineProps<{ step: ImportStep; format: 'ofx' | 'csv' | null }>()

const { t } = useI18n()
const steps = computed(() => stepBar(props.step, props.format))
</script>

<template>
  <ol :aria-label="t('importFlow.steps')" class="m-0 flex list-none flex-wrap gap-2 p-0">
    <li
      v-for="item in steps"
      :key="item.step"
      :aria-current="item.state === 'current' ? 'step' : undefined"
      class="flex items-center gap-2 rounded-full py-2 pr-3.5 pl-2 text-sm"
      :class="item.state === 'current' ? 'border border-primary bg-accented font-extrabold text-highlighted' : 'bg-elevated font-bold text-muted'"
    >
      <span
        aria-hidden="true"
        class="flex size-6 items-center justify-center rounded-full text-xs font-extrabold"
        :class="item.state === 'current' ? 'bg-primary text-inverted' : item.state === 'done' ? 'bg-accented text-primary' : 'bg-accented'"
      >
        <UIcon v-if="item.state === 'done'" name="i-lucide-check" class="size-3.5" />
        <template v-else>{{ item.number }}</template>
      </span>
      {{ item.notNeeded ? t('importFlow.stepColumnsNotNeeded') : t(`importFlow.step_${item.step}`) }}
      <span v-if="item.state === 'done'" class="sr-only">{{ t('importFlow.stepDone') }}</span>
    </li>
  </ol>
</template>
