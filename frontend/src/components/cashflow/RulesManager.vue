<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import { useToast } from '@nuxt/ui/composables'
import type { Rule } from '../../api/types'
import { useCategoriesStore } from '../../stores/categories'
import { useDeleteAction } from '../../composables/useDeleteAction'
import { useRuleText } from '../../composables/useRuleText'
import { errorMessage } from '../../lib/errors'
import EllipsisMenu from '../EllipsisMenu.vue'

// Categories & rules' rules, as the artboard draws them: in the order they're tried, each with
// how many transactions it's the first match for, the one the tester matches highlighted. Turning
// one off, moving and deleting it stay beside Edit.
defineProps<{ highlightId: number | null }>()
const emit = defineEmits<{ edit: [rule: Rule] }>()

const { t } = useI18n()
const toast = useToast()
const categoriesStore = useCategoriesStore()
const remove = useDeleteAction('rule')
const { when, extra, outcome } = useRuleText()

async function run(action: () => Promise<unknown>) {
  try {
    await action()
  } catch (error) {
    toast.add({ title: t('entities.rule.saveError'), description: errorMessage(error), color: 'rust' })
  }
}

function menu(rule: Rule, index: number) {
  return [
    ...(index > 0 ? [{ label: t('rules.moveUp'), icon: 'i-lucide-arrow-up', onSelect: () => run(() => categoriesStore.moveRule(rule.id, -1)) }] : []),
    ...(index < categoriesStore.rules.length - 1
      ? [{ label: t('rules.moveDown'), icon: 'i-lucide-arrow-down', onSelect: () => run(() => categoriesStore.moveRule(rule.id, 1)) }]
      : []),
    {
      label: t('common.delete'),
      icon: 'i-lucide-trash-2',
      color: 'rust' as const,
      onSelect: () =>
        remove(
          t('rules.deleteConfirm', { rule: t(`rules.describe_${rule.label_operator}`, { value: rule.label_value }) }),
          () => categoriesStore.deleteRule(rule.id),
        ),
    },
  ]
}
</script>

<template>
  <section aria-labelledby="rules-title" class="neu-surface overflow-hidden bg-default">
    <div class="flex flex-wrap items-baseline justify-between gap-3 px-6 pt-4.5 pb-2.5">
      <h2 id="rules-title" class="text-lg font-extrabold">{{ t('rules.title') }}</h2>
      <span class="text-[13px] text-muted">{{ t('rules.hint') }}</span>
    </div>

    <ol v-if="categoriesStore.rules.length" class="m-0 list-none p-0">
      <li
        v-for="(rule, index) in categoriesStore.rules"
        :key="rule.id"
        class="flex flex-wrap items-center gap-3 border-t border-default px-6 py-3.5"
        :class="[rule.id === highlightId ? 'bg-primary/8' : '', rule.enabled ? '' : 'opacity-60']"
      >
        <span class="w-6 flex-none text-[13px] font-extrabold text-muted">{{ index + 1 }}</span>
        <span class="min-w-0 flex-[1_1_320px] text-sm">
          <span class="text-muted">{{ `${when(rule)} ` }}</span>
          <span class="font-mono text-[13px] text-highlighted">{{ rule.label_value }}</span>
          <span class="text-muted">{{ extra(rule) }}</span>
          <span class="text-muted">{{ ' → ' }}</span>
          <strong>{{ outcome(rule) }}</strong>
        </span>
        <span class="flex-none text-[13px] text-muted">{{ t('rules.matched', { count: categoriesStore.matches.get(rule.id) ?? 0 }) }}</span>
        <USwitch
          :model-value="rule.enabled"
          size="sm"
          :aria-label="t('rules.enabledLabel')"
          @update:model-value="run(() => categoriesStore.updateRule(rule.id, { enabled: $event }))"
        />
        <UButton variant="link" size="sm" class="min-h-11 flex-none font-bold" @click="emit('edit', rule)">{{ t('common.edit') }}</UButton>
        <EllipsisMenu :items="menu(rule, index)" size="xs" />
      </li>
    </ol>
    <UEmpty
      v-else
      icon="i-lucide-wand-sparkles"
      :title="t('rules.emptyTitle')"
      :description="t('rules.emptyDescription')"
      class="border-t border-default"
    />
  </section>
</template>
