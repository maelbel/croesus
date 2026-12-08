<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useToast } from '@nuxt/ui/composables'
import type { WrapperInsight, WrapperKey, WrappersInsight } from '../../api/types'
import { useInsightsStore } from '../../stores/insights'
import { heldWrappers, hiddenCount, toggleHidden, wrapperLines } from '../../lib/wrappers'
import { errorMessage } from '../../lib/errors'
import { formatCurrency, formatShare, intlLocale } from '../../lib/format'

// Wrappers you could open, as designed: the tax wrappers you don't have (or have empty), each with
// its ceiling and what it's for; "I'm eligible" on the income-tested LEP, "Not for me" on any.
const props = defineProps<{ wrappers: WrappersInsight }>()

const { t } = useI18n()
const toast = useToast()
const store = useInsightsStore()

const showHidden = ref(false)
const busy = ref<WrapperKey | null>(null)

const lines = computed(() => wrapperLines(props.wrappers.items, showHidden.value))
const hidden = computed(() => hiddenCount(props.wrappers.items))
const held = computed(() => {
  const names = heldWrappers(props.wrappers.items).map((key) => t(`insights.wrappers.name.${key}`))
  return names.length ? new Intl.ListFormat(intlLocale(), { type: 'conjunction' }).format(names) : null
})

function ceiling(w: WrapperInsight): { amount: string; note: string } {
  if (w.key === 'per') {
    const per = props.wrappers.per
    return {
      amount: t('insights.wrappers.perShare', { share: formatShare(Number(per.income_share)) }),
      note: t('insights.wrappers.perNote', { year: per.year, floor: formatCurrency(per.floor).replace(/[.,]00(?!\d)/, ''), cap: formatCurrency(per.cap).replace(/[.,]00(?!\d)/, '') }),
    }
  }
  if (w.ceiling === null) return { amount: t('insights.wrappers.noCeiling'), note: t('insights.wrappers.noCeilingNote') }
  return { amount: formatCurrency(w.ceiling).replace(/[.,]00(?!\d)/, ''), note: t('insights.wrappers.deposits') }
}

async function save(key: WrapperKey, choices: Parameters<typeof store.saveWrappers>[0]) {
  busy.value = key
  try {
    await store.saveWrappers(choices)
  } catch (error) {
    toast.add({ title: t('insights.wrappers.saveFailed'), description: errorMessage(error), color: 'rust' })
  } finally {
    busy.value = null
  }
}
</script>

<template>
  <section aria-labelledby="insights-wrappers" class="neu-surface min-w-0 flex-[1_1_100%] py-2">
    <div class="flex flex-wrap items-baseline justify-between gap-3 px-6 pt-3.5 pb-2">
      <h2 id="insights-wrappers" class="text-xs font-bold tracking-[0.06em] text-muted uppercase">{{ t('insights.wrappers.title') }}</h2>
      <span class="text-[13px] text-muted">{{ t('insights.wrappers.hint') }}</span>
    </div>

    <ul v-if="lines.length">
      <li
        v-for="w in lines"
        :key="w.key"
        class="grid grid-cols-1 items-center gap-x-5 gap-y-2 border-t border-default px-6 py-4 md:grid-cols-[minmax(150px,200px)_minmax(0,1fr)_minmax(120px,auto)_auto]"
        :class="w.hidden ? 'opacity-60' : ''"
      >
        <span class="flex min-w-0 flex-col">
          <span class="text-[15px] font-bold">{{ t(`insights.wrappers.name.${w.key}`) }}</span>
          <span class="text-[13px] text-muted">{{ t(`insights.wrappers.status.${w.status}`) }}</span>
        </span>
        <span class="text-sm text-toned">{{ t(`insights.wrappers.what.${w.key}`) }}</span>
        <span class="flex flex-col md:items-end">
          <span class="text-[15px] font-extrabold">{{ ceiling(w).amount }}</span>
          <span class="text-xs text-muted">{{ ceiling(w).note }}</span>
        </span>
        <span class="flex items-center gap-3.5 md:min-w-[210px] md:justify-end">
          <USwitch
            v-if="w.income_tested"
            :model-value="w.eligible === true"
            :label="t('insights.wrappers.eligible')"
            :disabled="busy === w.key"
            :ui="{ label: 'text-[13px] font-bold' }"
            @update:model-value="(value: boolean) => save(w.key, { lep_eligible: value })"
          />
          <UButton
            color="neutral"
            variant="outline"
            size="sm"
            class="min-h-9 rounded-full px-3 text-[13px] font-bold"
            :loading="busy === w.key"
            @click="save(w.key, { hidden: toggleHidden(wrappers.items, w.key, !w.hidden) })"
          >
            {{ w.hidden ? t('insights.wrappers.showAgain') : t('insights.wrappers.notForMe') }}
          </UButton>
        </span>
      </li>
    </ul>
    <p v-else class="border-t border-default px-6 py-4 text-sm text-muted">{{ t('insights.wrappers.noneLeft') }}</p>

    <p class="border-t border-default px-6 pt-3 pb-2.5 text-[13px] text-muted">
      {{ held ? t('insights.wrappers.have', { list: held }) : t('insights.wrappers.haveNone') }}
      <template v-if="hidden">
        {{ t('insights.wrappers.hidden', { count: hidden }, hidden) }} ·
        <UButton variant="link" size="xs" class="p-0 text-[13px] font-bold" @click="showHidden = !showHidden">
          {{ showHidden ? t('insights.wrappers.hide') : t('insights.wrappers.show') }}
        </UButton>
      </template>
    </p>
  </section>
</template>
