<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useToast } from '@nuxt/ui/composables'
import type { AssistantRecap } from '../../api/types'
import { useAssistantStore } from '../../stores/assistant'
import { usePulseStore } from '../../stores/pulse'
import { errorMessage } from '../../lib/errors'
import { formatMonth } from '../../lib/format'
import { renderAnswer } from '../../lib/markdown'

// A month's recap (opened from its Pulse item): written on request by the model, from figures
// Croesus computed.
const props = defineProps<{ month: string | null }>()
const emit = defineEmits<{ close: [] }>()

const { t, locale } = useI18n()
const toast = useToast()
const store = useAssistantStore()
const pulseStore = usePulseStore()

const recap = ref<AssistantRecap | null>(null)
const loading = ref(false)
const writing = ref(false)

const title = computed(() => (props.month ? t('assistant.recap.title', { month: formatMonth(props.month) }) : ''))
const html = computed(() => (recap.value ? renderAnswer(recap.value.text) : ''))

watch(
  () => props.month,
  async (month) => {
    recap.value = null
    if (!month) return
    loading.value = true
    try {
      recap.value = await store.fetchRecap(month)
    } catch (error) {
      toast.add({ title: t('assistant.loadFailed'), description: errorMessage(error), color: 'rust' })
    } finally {
      loading.value = false
    }
  },
  { immediate: true },
)

async function write() {
  if (!props.month) return
  writing.value = true
  try {
    recap.value = await store.writeRecap(props.month, locale.value)
    // Its Pulse item now says the recap is ready.
    pulseStore.fetch().catch(() => undefined)
  } catch (error) {
    toast.add({ title: t('assistant.recap.failed'), description: errorMessage(error), color: 'rust' })
  } finally {
    writing.value = false
  }
}
</script>

<template>
  <USlideover :open="month !== null" side="right" :title="title" @update:open="!$event && emit('close')">
    <template #body>
      <div class="flex flex-col gap-4">
        <USkeleton v-if="loading" class="h-24 w-full" />
        <template v-else-if="recap">
          <!-- eslint-disable-next-line vue/no-v-html -- markdown-it with html, links and images off: see lib/markdown.ts -->
          <div class="flex flex-col gap-3 text-[15px]" v-html="html" />
          <p class="text-xs text-muted">{{ t('assistant.recap.figures') }}</p>
        </template>
        <p v-else class="text-sm text-muted">{{ t('assistant.recap.empty') }}</p>
        <div>
          <UButton color="primary" :loading="writing" :variant="recap ? 'outline' : 'solid'" @click="write">
            {{ recap ? t('assistant.recap.rewrite') : t('assistant.recap.write') }}
          </UButton>
        </div>
      </div>
    </template>
  </USlideover>
</template>
