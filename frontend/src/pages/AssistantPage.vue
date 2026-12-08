<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { useToast } from '@nuxt/ui/composables'
import { useAssistantStore } from '../stores/assistant'
import { useConfirm } from '../composables/useConfirm'
import { chatThread, providerName } from '../lib/assistant'
import { errorMessage } from '../lib/errors'
import AssistantSidebar from '../components/assistant/AssistantSidebar.vue'
import AssistantAnswer from '../components/assistant/AssistantAnswer.vue'
import RecapSlideover from '../components/assistant/RecapSlideover.vue'
import ActivitySlideover from '../components/assistant/ActivitySlideover.vue'
import PageLoadingSkeleton from '../components/PageLoadingSkeleton.vue'

const { t } = useI18n()
const toast = useToast()
const confirm = useConfirm()
const route = useRoute()
const router = useRouter()
const store = useAssistantStore()

const loading = ref(true)
const draft = ref('')
/** The question waiting for its answer, shown meanwhile. */
const pending = ref<string | null>(null)
const thread = ref<HTMLElement | null>(null)

const IDEAS = ['assistant.idea1', 'assistant.idea2', 'assistant.idea3']

onMounted(async () => {
  try {
    await store.fetchSettings()
    if (store.settings?.configured) await store.fetchConversations()
  } catch (error) {
    toast.add({ title: t('assistant.loadFailed'), description: errorMessage(error), color: 'rust' })
  } finally {
    loading.value = false
  }
})

const messages = computed(() => chatThread(store.current?.messages ?? [], pending.value))
const heading = computed(() => store.current?.title ?? t('assistant.newConversation'))

// Opened from Pulse (?recap=2026-10-01) or from Settings' activity log link (?activity=1).
const recapMonth = computed(() => (typeof route.query.recap === 'string' ? route.query.recap : null))
const activityOpen = computed(() => route.query.activity !== undefined)
function closeQuery(key: string) {
  const query = { ...route.query }
  delete query[key]
  router.replace({ query })
}

function scrollToEnd() {
  nextTick(() => thread.value?.scrollTo({ top: thread.value.scrollHeight, behavior: 'smooth' }))
}

async function openConversation(id: number) {
  try {
    await store.open(id)
    scrollToEnd()
  } catch (error) {
    toast.add({ title: t('assistant.loadFailed'), description: errorMessage(error), color: 'rust' })
  }
}

async function send() {
  const question = draft.value.trim()
  if (!question || pending.value !== null) return
  pending.value = question
  draft.value = ''
  scrollToEnd()
  try {
    await store.ask(question)
  } catch (error) {
    draft.value = question
    toast.add({ title: t('assistant.askFailed'), description: errorMessage(error), color: 'rust' })
  } finally {
    pending.value = null
    scrollToEnd()
  }
}

async function removeCurrent() {
  const conversation = store.current
  if (!conversation) return
  if (!(await confirm(t('assistant.deleteConfirm', { title: conversation.title }), { confirmColor: 'rust' }))) return
  try {
    await store.remove(conversation.id)
  } catch (error) {
    toast.add({ title: t('assistant.loadFailed'), description: errorMessage(error), color: 'rust' })
  }
}
</script>

<template>
  <div class="flex w-full flex-wrap items-start gap-5">
    <PageLoadingSkeleton v-if="loading" :rows="6" class="w-full" />

    <template v-else>
      <AssistantSidebar @open="openConversation" @new="store.startNew()" />

      <section
        v-if="!store.settings?.configured"
        :aria-label="t('assistant.conversation')"
        class="neu-surface flex min-w-0 flex-[999_1_640px] flex-col items-start gap-3 p-6"
      >
        <h2 class="text-lg font-extrabold">{{ t('assistant.notSetUp.title') }}</h2>
        <p class="text-sm text-muted">{{ t('assistant.notSetUp.description') }}</p>
        <UButton :to="{ name: 'settings', query: { section: 'assistant' } }" color="primary" class="min-h-11 rounded-full px-4 font-extrabold">
          {{ t('assistant.notSetUp.action') }}
        </UButton>
      </section>

      <main v-else :aria-label="t('assistant.conversation')" class="neu-surface flex min-w-0 flex-[999_1_640px] flex-col overflow-hidden">
        <div class="flex items-center justify-between gap-3 border-b border-default px-6 py-4">
          <h2 class="m-0 min-w-0 truncate text-base font-extrabold">{{ heading }}</h2>
          <div class="flex flex-none items-center gap-1">
            <span class="flex items-center gap-1.5 rounded-full bg-accented px-2.5 py-1 text-xs font-bold text-toned">
              <UIcon name="i-lucide-shield" class="size-3" :class="store.settings.is_cloud ? 'text-warning' : 'text-primary'" />
              {{ store.settings.is_cloud ? t('assistant.sentTo', { provider: providerName(store.settings.provider) }) : t('assistant.nothingLeaves') }}
            </span>
            <UButton
              v-if="store.current"
              icon="i-lucide-trash-2"
              color="neutral"
              variant="ghost"
              size="sm"
              :aria-label="t('assistant.deleteConversation')"
              @click="removeCurrent"
            />
          </div>
        </div>

        <div ref="thread" class="flex max-h-[calc(100vh-320px)] min-h-[320px] flex-col gap-[22px] overflow-y-auto p-6">
          <p v-if="!messages.length" class="text-sm text-muted">{{ t('assistant.empty') }}</p>
          <!-- As designed: your questions in a bubble on the right, answers under the sparkles on the left. -->
          <UChatMessages
            v-else
            :messages="messages"
            :status="pending !== null ? 'submitted' : 'ready'"
            :auto-scroll="false"
            :user="{ side: 'right', variant: 'naked', ui: { content: 'rounded-[16px_16px_4px_16px] bg-accented px-4 py-3 text-[15px]' } }"
            :assistant="{
              side: 'left',
              variant: 'naked',
              icon: 'i-lucide-sparkles',
              ui: { leading: 'size-8 flex-none justify-center rounded-[10px] bg-primary/12 text-primary', leadingIcon: 'size-4', container: 'gap-3' },
            }"
            :ui="{ root: 'gap-[22px]' }"
          >
            <template #content="{ message }">
              <AssistantAnswer v-if="message.role === 'assistant' && message.source" :message="message.source" />
              <span v-else class="whitespace-pre-wrap">{{ message.parts[0]?.text }}</span>
            </template>
            <template #indicator>
              <div role="status" class="flex items-center gap-3 text-sm">
                <span aria-hidden="true" class="flex size-8 items-center justify-center rounded-[10px] bg-primary/12 text-primary">
                  <UIcon name="i-lucide-sparkles" class="size-4" />
                </span>
                <UChatShimmer :text="t('assistant.thinking')" />
              </div>
            </template>
          </UChatMessages>
        </div>

        <div class="mt-auto flex flex-col gap-3 border-t border-default px-6 pt-4 pb-6">
          <div role="group" :aria-label="t('assistant.ideas')" class="flex flex-wrap gap-2">
            <button
              v-for="idea in IDEAS"
              :key="idea"
              type="button"
              class="min-h-11 cursor-pointer rounded-full border border-accented px-3.5 text-[13px] font-bold text-toned hover:bg-accented"
              @click="draft = t(idea)"
            >
              {{ t(idea) }}
            </button>
          </div>
          <UChatPrompt
            v-model="draft"
            :placeholder="t('assistant.askPlaceholder')"
            :aria-label="t('assistant.askLabel')"
            :rows="1"
            :maxrows="6"
            autoresize
            variant="outline"
            :status="pending !== null ? 'submitted' : 'ready'"
            class="assistant-prompt"
            :ui="{ root: 'rounded-[14px]', base: 'text-[15px]' }"
            maxlength="4000"
            @submit="send"
          >
            <UChatPromptSubmit
              :status="pending !== null ? 'submitted' : 'ready'"
              icon="i-lucide-arrow-right"
              submitted-icon="i-lucide-loader-circle"
              submitted-color="primary"
              submitted-variant="solid"
              :aria-label="t('assistant.send')"
              :disabled="!draft.trim() && pending === null"
              class="size-10 justify-center rounded-[12px]"
              :ui="{ leadingIcon: pending !== null ? 'animate-spin' : '' }"
            />
          </UChatPrompt>
        </div>
      </main>
    </template>

    <RecapSlideover :month="recapMonth" @close="closeQuery('recap')" />
    <ActivitySlideover :open="activityOpen" @close="closeQuery('activity')" />
  </div>
</template>

<style scoped>
/* As designed: the question box is outlined, not filled like the app's other inputs (style.css). */
.assistant-prompt :deep(textarea[data-slot='base']) {
  background: transparent;
}
</style>
