<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import type { Insights } from '../../api/types'
import { PULSE_LEVEL_STYLE, pulseEntries } from '../../lib/pulse'

// Checks, as designed: every rule-based observation that applies, warnings first — Insights' own and
// the other apps' stale valuations and overspent envelopes, with the same words as in Pulse, each
// with the rule that raised it and a link to resolve it.
const props = defineProps<{ checks: Insights['checks'] }>()

const { t, te } = useI18n()

const entries = computed(() => {
  const kinds = new Map(props.checks.map((check) => [check.id, check.kind]))
  return pulseEntries(props.checks).map((entry) => ({
    ...entry,
    rule: te(`insights.checks.rule.${kinds.get(entry.id)}`) ? t(`insights.checks.rule.${kinds.get(entry.id)}`) : '',
  }))
})
</script>

<template>
  <section aria-labelledby="insights-checks" class="neu-surface min-w-0 flex-[1_1_100%] py-2">
    <div class="flex flex-wrap items-baseline justify-between gap-3 px-6 pt-3.5 pb-2">
      <h2 id="insights-checks" class="text-xs font-bold tracking-[0.06em] text-muted uppercase">{{ t('insights.checks.title', { count: entries.length }) }}</h2>
      <span class="text-[13px] text-muted">{{ t('insights.checks.hint') }}</span>
    </div>
    <ul v-if="entries.length">
      <li v-for="entry in entries" :key="entry.id" class="flex flex-wrap items-center gap-x-3.5 gap-y-1 border-t border-default px-6 py-3.5 sm:flex-nowrap">
        <span class="flex size-[34px] flex-none items-center justify-center rounded-[10px] bg-accented" :class="PULSE_LEVEL_STYLE[entry.level].color">
          <UIcon :name="PULSE_LEVEL_STYLE[entry.level].icon" class="size-[18px]" />
          <span class="sr-only">{{ t(`pulse.level.${entry.level}`) }}</span>
        </span>
        <span class="min-w-0 flex-1">
          <span class="block text-[15px] font-bold">{{ entry.title }}</span>
          <span class="block text-[13px] text-muted">{{ entry.detail }}</span>
        </span>
        <span v-if="entry.rule" class="flex-none text-xs font-bold whitespace-nowrap text-muted">{{ entry.rule }}</span>
        <ULink :to="entry.to" class="flex-none text-[13px] font-bold whitespace-nowrap text-primary">{{ entry.action }}</ULink>
      </li>
    </ul>
    <div v-else class="border-t border-default px-6 py-4">
      <p class="text-[15px] font-bold">{{ t('insights.checks.allClear') }}</p>
      <p class="mt-1 text-[13px] text-muted">{{ t('insights.checks.allClearDetail') }}</p>
    </div>
  </section>
</template>
