<script setup lang="ts">
import { ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useToast } from '@nuxt/ui/composables'
import { useAssistantStore } from '../../stores/assistant'
import { parseServerTime, providerName } from '../../lib/assistant'
import { errorMessage } from '../../lib/errors'
import { intlLocale } from '../../lib/format'

// Every request sent to the model (never the data itself), and how many proposals were accepted.
const props = defineProps<{ open: boolean }>()
const emit = defineEmits<{ close: [] }>()

const { t } = useI18n()
const toast = useToast()
const store = useAssistantStore()
const loading = ref(false)

watch(
  () => props.open,
  async (open) => {
    if (!open) return
    loading.value = true
    try {
      await store.fetchActivity()
    } catch (error) {
      toast.add({ title: t('assistant.activity.loadFailed'), description: errorMessage(error), color: 'rust' })
    } finally {
      loading.value = false
    }
  },
  { immediate: true },
)

function when(value: string): string {
  return new Intl.DateTimeFormat(intlLocale(), { dateStyle: 'medium', timeStyle: 'short' }).format(parseServerTime(value))
}
</script>

<template>
  <USlideover
    :open="open"
    side="right"
    :title="t('assistant.activity.title')"
    :description="t('assistant.activity.description')"
    @update:open="!$event && emit('close')"
  >
    <template #body>
      <div class="flex flex-col gap-4">
        <p v-if="store.confirmedThisMonth !== null" class="text-sm font-bold">
          {{ t('assistant.activity.confirmed', { count: store.confirmedThisMonth }, store.confirmedThisMonth) }}
        </p>
        <USkeleton v-if="loading && !store.activity.length" class="h-24 w-full" />
        <p v-else-if="!store.activity.length" class="text-sm text-muted">{{ t('assistant.activity.empty') }}</p>
        <ul v-else class="flex flex-col divide-y divide-default">
          <li v-for="entry in store.activity" :key="entry.id" class="flex flex-col gap-0.5 py-3">
            <span class="flex flex-wrap items-center gap-2 text-sm font-bold">
              {{ t(`assistant.activity.kind.${entry.kind}`) }}
              <UBadge v-if="!entry.ok" color="error" variant="subtle" size="sm">{{ t('assistant.activity.failed') }}</UBadge>
            </span>
            <span class="text-xs text-muted">
              {{ when(entry.created_at) }} · {{ providerName(entry.provider) }} · <span class="font-mono">{{ entry.model }}</span>
            </span>
            <span v-if="entry.tools.length" class="font-mono text-xs text-toned">{{ entry.tools.join(', ') }}</span>
            <span v-if="entry.error" class="text-xs text-rust">{{ entry.error }}</span>
          </li>
        </ul>
      </div>
    </template>
  </USlideover>
</template>
