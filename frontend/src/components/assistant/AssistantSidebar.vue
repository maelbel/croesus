<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useToast } from '@nuxt/ui/composables'
import type { AssistantReads } from '../../api/types'
import { useAssistantStore } from '../../stores/assistant'
import { groupConversations, providerLine } from '../../lib/assistant'
import { errorMessage } from '../../lib/errors'

// The left column: the Assistant's heading and model, its conversations, and what it may read.
const emit = defineEmits<{ open: [id: number]; new: [] }>()

const { t } = useI18n()
const toast = useToast()
const store = useAssistantStore()

const groups = computed(() => groupConversations(store.conversations))

const PERMISSIONS: { key: keyof AssistantReads; mode: string }[] = [
  { key: 'transactions', mode: 'assistant.mode.readPropose' },
  { key: 'accounts', mode: 'assistant.mode.read' },
  { key: 'envelopes', mode: 'assistant.mode.readPropose' },
  { key: 'liabilities', mode: 'assistant.mode.read' },
  { key: 'notes', mode: 'assistant.mode.offByDefault' },
]

const saving = ref(false)

async function toggle(key: keyof AssistantReads, on: boolean) {
  if (!store.settings) return
  saving.value = true
  try {
    await store.saveSwitches({ reads: { ...store.settings.reads, [key]: on } })
  } catch (error) {
    toast.add({ title: t('assistant.canDo.saveFailed'), description: errorMessage(error), color: 'rust' })
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <aside :aria-label="t('assistant.conversations')" class="flex min-w-0 flex-[1_1_300px] flex-col gap-4">
    <div class="neu-surface p-5">
      <h1 class="m-0 text-[28px] leading-tight font-extrabold tracking-tight">{{ t('router.assistant.title') }}</h1>
      <p v-if="store.settings?.configured" class="mt-1 flex items-start gap-1.5 font-mono text-xs text-muted">
        <span class="mt-1.5 size-1.5 flex-none rounded-full" :class="store.settings.is_cloud ? 'bg-warning' : 'bg-primary'" />
        {{ providerLine(store.settings) }}
      </p>
      <UButton
        block
        color="primary"
        icon="i-lucide-plus"
        class="mt-4 min-h-11 rounded-full text-sm font-extrabold"
        :disabled="!store.settings?.configured"
        @click="emit('new')"
      >
        {{ t('assistant.newConversation') }}
      </UButton>
      <template v-for="(group, index) in groups" :key="group.key">
        <p class="mb-1.5 text-xs font-bold tracking-wider text-muted uppercase" :class="index === 0 ? 'mt-[18px]' : 'mt-3.5'">
          {{ group.label }}
        </p>
        <button
          v-for="item in group.items"
          :key="item.conversation.id"
          type="button"
          :aria-current="store.current?.id === item.conversation.id ? 'true' : undefined"
          class="block min-h-11 w-full cursor-pointer rounded-xl px-3 py-2.5 text-left"
          :class="store.current?.id === item.conversation.id ? 'bg-accented' : 'hover:bg-accented/60'"
          @click="emit('open', item.conversation.id)"
        >
          <span class="block truncate text-sm font-bold">{{ item.conversation.title }}</span>
          <span class="block text-xs text-muted">{{ item.meta }}</span>
        </button>
      </template>
    </div>

    <section v-if="store.settings" aria-labelledby="assistant-can" class="neu-surface p-5">
      <h2 id="assistant-can" class="mb-2 text-xs font-bold tracking-wider text-muted uppercase">{{ t('assistant.canDo.title') }}</h2>
      <label
        v-for="permission in PERMISSIONS"
        :key="permission.key"
        class="flex min-h-11 cursor-pointer items-center gap-2.5 text-sm"
      >
        <UCheckbox
          :model-value="store.settings.reads[permission.key]"
          :disabled="saving"
          @update:model-value="toggle(permission.key, $event === true)"
        />
        <span class="flex-1 font-bold" :class="store.settings.reads[permission.key] ? '' : 'text-muted'">
          {{ t(`assistant.canDo.${permission.key}`) }}
        </span>
        <span class="text-xs text-muted">{{ t(permission.mode) }}</span>
      </label>
      <p class="mt-2.5 border-t border-default pt-3 text-[13px] text-muted">{{ t('assistant.canDo.footer') }}</p>
      <p class="mt-2 text-[13px]">
        <RouterLink :to="{ name: 'settings', query: { section: 'assistant' } }" class="font-bold text-primary no-underline hover:text-link-hover">
          {{ t('assistant.settingsLink') }}
        </RouterLink>
      </p>
    </section>
  </aside>
</template>
