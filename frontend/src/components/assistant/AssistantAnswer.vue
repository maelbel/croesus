<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import type { AssistantMessage, AssistantToolUse } from '../../api/types'
import { proposalText, toolChip } from '../../lib/assistant'
import { categoryPath } from '../../lib/categories'
import { useCategories } from '../../composables/useCategories'
import { renderAnswer } from '../../lib/markdown'
import { cashflowTab } from '../../lib/cashflowTabs'

// One answer: the model's text (markdown, rendered without HTML, links or images), where its
// figures come from, and what it proposes, to review in the app it belongs to.
const props = defineProps<{ message: AssistantMessage }>()

const { t, te } = useI18n()
const categories = useCategories()

/** The user's own (translated) name for a category, when this build knows it. */
function categoryLabel(id: unknown): string | null {
  const category = typeof id === 'number' ? categories.byId.get(id) : undefined
  return category ? categoryPath(category, categories.byId, t, te) : null
}

function chip(tool: AssistantToolUse): string {
  return toolChip(tool, categoryLabel(tool.arguments.category_id) ?? tool.subject)
}

const html = computed(() => renderAnswer(props.message.content))
// The same tool called twice for the same thing is cited once.
const chips = computed(() => [...new Set(props.message.tools.map(chip))])
</script>

<template>
  <div class="flex max-w-[760px] gap-3">
    <span aria-hidden="true" class="flex size-8 flex-none items-center justify-center rounded-[10px] bg-primary/12 text-primary">
      <UIcon name="i-lucide-sparkles" class="size-4" />
    </span>
    <div class="flex min-w-0 flex-1 flex-col gap-3">
      <!-- eslint-disable-next-line vue/no-v-html -- markdown-it with html, links and images off: see lib/markdown.ts -->
      <div class="assistant-answer text-[15px]" v-html="html" />
      <p v-if="chips.length" class="flex flex-wrap items-center gap-1.5 text-xs text-muted">
        <span>{{ t('assistant.figuresFrom') }}</span>
        <span v-for="label in chips" :key="label" class="rounded-md bg-accented px-2 py-0.5 font-mono text-toned">{{ label }}</span>
      </p>
      <div
        v-for="proposal in message.proposals"
        :key="proposal.transaction_id"
        class="flex flex-wrap items-center gap-3 rounded-[14px] border border-dashed border-primary/45 bg-primary/6 px-4 py-3.5"
      >
        <p class="m-0 min-w-0 flex-[1_1_280px] text-sm">
          <strong class="text-primary">{{ t('assistant.proposal.label') }}</strong> · {{ proposalText(proposal, categoryLabel(proposal.category_id) ?? proposal.category) }}
        </p>
        <UButton
          :to="cashflowTab('transactions', { transaction: String(proposal.transaction_id), category: String(proposal.category_id) })"
          color="primary"
          class="min-h-11 rounded-full px-4 text-[13px] font-extrabold"
        >
          {{ t('assistant.proposal.review') }}
        </UButton>
      </div>
    </div>
  </div>
</template>

<style scoped>
.assistant-answer :deep(p) {
  margin: 0;
}
.assistant-answer :deep(p + p),
.assistant-answer :deep(p + ul),
.assistant-answer :deep(p + ol),
.assistant-answer :deep(ul + p),
.assistant-answer :deep(ol + p),
.assistant-answer :deep(.answer-table),
.assistant-answer :deep(.answer-table + p) {
  margin-top: 12px;
}
.assistant-answer :deep(strong) {
  font-weight: 800;
}
.assistant-answer :deep(ul),
.assistant-answer :deep(ol) {
  margin: 0;
  padding-left: 20px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.assistant-answer :deep(ul) {
  list-style: disc;
}
.assistant-answer :deep(ol) {
  list-style: decimal;
}
/* As designed: the table sits on the page's ground, inside the card, and scrolls on a phone. */
.assistant-answer :deep(.answer-table) {
  overflow-x: auto;
  border-radius: 12px;
  background: var(--ui-bg);
}
.assistant-answer :deep(table) {
  width: 100%;
  min-width: 320px;
  border-collapse: collapse;
  font-size: 14px;
}
.assistant-answer :deep(th) {
  padding: 10px 14px;
  text-align: left;
  font-size: 12px;
  font-weight: 700;
  color: var(--ui-text-muted);
}
.assistant-answer :deep(td) {
  padding: 10px 14px;
  border-top: 1px solid var(--ui-border);
}
.assistant-answer :deep(th[style*='right']),
.assistant-answer :deep(td[style*='right']) {
  text-align: right;
}
.assistant-answer :deep(code) {
  font-family: var(--font-mono);
  font-size: 13px;
}
</style>
