<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useAssistantStore } from '../../stores/assistant'
import { useCategoriesStore } from '../../stores/categories'
import { usePayeesStore } from '../../stores/payees'
import { useLabelTester } from '../../composables/useLabelTester'
import { useRuleText } from '../../composables/useRuleText'

// "Try a bank label": which rule would sort a label, as you type. The matching rule's id goes to
// `matchedRuleId`, so the rules list beside it can highlight it.
const matchedRuleId = defineModel<number | null>('matchedRuleId', { default: null })

const { t } = useI18n()
const categoriesStore = useCategoriesStore()
const payeesStore = usePayeesStore()
const assistant = useAssistantStore()
const { outcome } = useRuleText()

const { label, result, retest } = useLabelTester((text) => categoriesStore.testLabel(text))
const samples = ref<string[]>([])

// A rule edited, reordered or switched off can change the answer.
watch(() => categoriesStore.rules, retest)
watch(result, (value) => (matchedRuleId.value = value?.rule_id ?? null))

onMounted(async () => {
  assistant.ensureSettings().catch(() => undefined)
  samples.value = await categoriesStore.fetchSampleLabels().catch(() => [])
  if (!label.value && samples.value.length) label.value = samples.value[0]
})

const matchedIndex = computed(() => categoriesStore.rules.findIndex((rule) => rule.id === result.value?.rule_id))
const message = computed(() => {
  if (!label.value.trim() || !result.value) return t('rules.testEmpty')
  const payee = result.value.payee_id !== null ? payeesStore.byId.get(result.value.payee_id)?.name : undefined
  const payeeNote = payee ? ` ${t('rules.testPayee', { payee })}` : ''
  if (matchedIndex.value >= 0) {
    const rule = categoriesStore.rules[matchedIndex.value]
    return t('rules.testMatch', { n: matchedIndex.value + 1, outcome: outcome(rule) }) + payeeNote
  }
  return (assistant.suggestsCategories ? t('rules.testNoMatchAssistant') : t('rules.testNoMatch')) + payeeNote
})
</script>

<template>
  <section aria-labelledby="rule-test-title" class="neu-surface bg-default px-6 py-5">
    <h2 id="rule-test-title" class="mb-1 text-lg font-extrabold">{{ t('rules.testLabel') }}</h2>
    <p class="mb-3 text-sm text-muted">{{ t('rules.testDescription') }}</p>
    <label for="rule-test-input" class="sr-only">{{ t('rules.testInputLabel') }}</label>
    <UInput
      id="rule-test-input"
      v-model="label"
      class="w-full"
      :ui="{ base: 'min-h-12 rounded-xl bg-default px-3.5 font-mono text-sm ring-accented' }"
    />
    <div v-if="samples.length" class="mt-2.5 flex flex-wrap gap-2">
      <UButton
        v-for="sample in samples"
        :key="sample"
        variant="outline"
        color="neutral"
        class="min-h-11 rounded-full px-3 font-mono text-xs font-normal text-toned"
        @click="label = sample"
      >
        {{ sample }}
      </UButton>
    </div>
    <p
      role="status"
      class="neu-inset mt-3.5 px-3.5 py-3 text-sm"
      :class="matchedIndex >= 0 && label.trim() ? 'text-primary' : 'text-warning'"
    >
      {{ message }}
    </p>
  </section>
</template>
