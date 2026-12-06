<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useToast } from '@nuxt/ui/composables'
import type { AssistantExtras, AssistantProvider, AssistantReads, AssistantSettingsUpdate } from '../../api/types'
import { useAssistantStore } from '../../stores/assistant'
import { PROVIDERS, PROVIDER_DEFAULTS, providerName } from '../../lib/assistant'
import { errorMessage } from '../../lib/errors'

// Settings › Assistant: where its model runs, what it can read and what it adds to the other apps.
// There's no Save button (as designed): a successful "Test connection" saves the provider — the
// note about what leaves the server is on screen at that point — and each switch saves at once.
const { t } = useI18n()
const toast = useToast()
const store = useAssistantStore()

const provider = ref<AssistantProvider>('ollama')
const baseUrl = ref('')
const model = ref('')
const apiKey = ref('')
const reads = ref<AssistantReads>({ transactions: true, accounts: true, envelopes: true, liabilities: true, notes: false })
const extras = ref<AssistantExtras>({ category_suggestions: true, monthly_recap: true, payee_cleanup: false })

const testing = ref(false)
const testMessage = ref('')
const testOk = ref<boolean | null>(null)
const savingSwitch = ref(false)

const isCloud = computed(() => provider.value !== 'ollama')
const needsKey = computed(() => provider.value === 'anthropic')
const savedProvider = computed(() => (store.settings?.configured ? store.settings.provider : null))
const keyStored = computed(() => store.settings?.has_api_key === true && savedProvider.value === provider.value)

function fromSettings() {
  const settings = store.settings
  if (!settings) return
  provider.value = settings.provider
  baseUrl.value = settings.base_url ?? PROVIDER_DEFAULTS[settings.provider].baseUrl
  model.value = settings.model
  reads.value = { ...settings.reads }
  extras.value = { ...settings.extras }
}

onMounted(async () => {
  try {
    await store.fetchSettings()
    fromSettings()
    if (store.settings?.configured) await store.fetchConfirmedThisMonth()
  } catch (error) {
    toast.add({ title: t('assistant.loadFailed'), description: errorMessage(error), color: 'rust' })
  }
})

function pick(id: AssistantProvider) {
  testMessage.value = ''
  testOk.value = null
  apiKey.value = ''
  provider.value = id
  if (id === savedProvider.value && store.settings) {
    baseUrl.value = store.settings.base_url ?? PROVIDER_DEFAULTS[id].baseUrl
    model.value = store.settings.model
  } else {
    baseUrl.value = PROVIDER_DEFAULTS[id].baseUrl
    model.value = PROVIDER_DEFAULTS[id].model
  }
}

function update(): AssistantSettingsUpdate {
  return {
    provider: provider.value,
    model: model.value.trim(),
    base_url: needsKey.value ? null : baseUrl.value.trim() || null,
    // Empty keeps the stored key (for the same provider); the server drops it on a provider change.
    api_key: apiKey.value.trim() ? apiKey.value.trim() : null,
    reads: reads.value,
    extras: extras.value,
    acknowledged_outbound: isCloud.value,
  }
}

async function test() {
  testing.value = true
  testMessage.value = ''
  testOk.value = null
  try {
    const result = await store.testConnection(update())
    testOk.value = result.ok
    if (!result.ok) {
      testMessage.value = t('settings.assistantTestFailed', { error: result.error ?? '' })
      return
    }
    await store.saveSettings(update())
    apiKey.value = ''
    testMessage.value = needsKey.value
      ? t('settings.assistantTestOkKey')
      : t('settings.assistantTestOk', { model: model.value.trim(), seconds: (result.elapsedMs / 1000).toFixed(1) })
  } catch (error) {
    testOk.value = false
    testMessage.value = t('settings.assistantTestFailed', { error: errorMessage(error) })
  } finally {
    testing.value = false
  }
}

async function toggleRead(key: keyof AssistantReads, on: boolean) {
  reads.value = { ...reads.value, [key]: on }
  await saveSwitches({ reads: reads.value })
}

async function toggleExtra(key: keyof AssistantExtras, on: boolean) {
  extras.value = { ...extras.value, [key]: on }
  await saveSwitches({ extras: extras.value })
}

/** Until a provider is saved, the switches wait for that first save. */
async function saveSwitches(change: { reads?: AssistantReads; extras?: AssistantExtras }) {
  if (!store.settings?.configured) return
  savingSwitch.value = true
  try {
    await store.saveSwitches(change)
  } catch (error) {
    fromSettings()
    toast.add({ title: t('settings.assistantSaveFailed'), description: errorMessage(error), color: 'rust' })
  } finally {
    savingSwitch.value = false
  }
}

const READS: { key: keyof AssistantReads; mode: string }[] = [
  { key: 'transactions', mode: 'assistant.mode.readPropose' },
  { key: 'accounts', mode: 'assistant.mode.read' },
  { key: 'envelopes', mode: 'assistant.mode.readPropose' },
  { key: 'liabilities', mode: 'assistant.mode.read' },
  { key: 'notes', mode: 'assistant.mode.offByDefault' },
]
const EXTRAS: (keyof AssistantExtras)[] = ['category_suggestions', 'monthly_recap', 'payee_cleanup']
</script>

<template>
  <div class="flex flex-col gap-5">
    <div>
      <h2 class="text-[22px] font-extrabold">{{ t('settings.assistantTitle') }}</h2>
      <p class="mt-1 text-sm text-muted">{{ t('settings.assistantDescription') }}</p>
    </div>

    <fieldset class="neu-surface m-0 flex min-w-0 flex-col gap-4 border-0 p-5">
      <legend class="float-left mb-3 w-full p-0 text-[15px] font-extrabold">{{ t('settings.assistantWhereRuns') }}</legend>
      <div role="radiogroup" :aria-label="t('settings.assistantWhereRuns')" class="grid gap-2.5 sm:grid-cols-3">
        <button
          v-for="id in PROVIDERS"
          :key="id"
          type="button"
          role="radio"
          :aria-checked="provider === id ? 'true' : 'false'"
          class="flex min-h-11 cursor-pointer flex-col gap-0.5 rounded-[14px] border px-3.5 py-3 text-left"
          :class="provider === id ? 'border-primary bg-primary/8' : 'border-accented'"
          @click="pick(id)"
        >
          <span class="text-sm font-extrabold">{{ t(`assistant.provider.${id}.name`) }}</span>
          <span class="text-xs" :class="id === 'ollama' ? 'text-primary' : 'text-muted'">{{ t(`assistant.provider.${id}.sub`) }}</span>
        </button>
      </div>

      <div v-if="isCloud" role="note" class="rounded-xl border border-warning/40 bg-warning/8 px-4 py-3 text-[13px]">
        <p class="m-0 font-extrabold text-warning">{{ t('settings.assistantLeaves') }}</p>
        <p class="mt-1 text-toned">{{ t('settings.assistantLeavesDetail', { provider: providerName(provider) }) }}</p>
      </div>

      <div class="grid gap-3 sm:grid-cols-2">
        <UFormField v-if="needsKey" :label="t(`assistant.provider.${provider}.field`)" :help="keyStored ? t('settings.assistantKeyStored') : undefined">
          <UInput
            v-model="apiKey"
            type="password"
            autocomplete="off"
            :placeholder="keyStored ? '••••••••••••••••' : ''"
            :disabled="!store.settings?.encryption_available"
            class="w-full"
          />
        </UFormField>
        <UFormField v-else :label="t(`assistant.provider.${provider}.field`)">
          <UInput v-model="baseUrl" type="url" inputmode="url" class="w-full font-mono text-[13px]" />
        </UFormField>
        <UFormField :label="t('settings.assistantModel')">
          <UInput v-model="model" class="w-full font-mono text-[13px]" />
        </UFormField>
        <UFormField
          v-if="provider === 'openai_compatible'"
          :label="t('settings.assistantApiKeyOptional')"
          :help="keyStored ? t('settings.assistantKeyStored') : undefined"
          class="sm:col-span-2"
        >
          <UInput
            v-model="apiKey"
            type="password"
            autocomplete="off"
            :placeholder="keyStored ? '••••••••••••••••' : ''"
            :disabled="!store.settings?.encryption_available"
            class="w-full"
          />
        </UFormField>
      </div>
      <p v-if="provider !== 'ollama' && store.settings && !store.settings.encryption_available" class="text-xs text-warning">
        {{ t('settings.assistantNoEncryption') }}
      </p>

      <div class="flex flex-wrap items-center gap-3">
        <UButton
          color="neutral"
          variant="outline"
          :loading="testing"
          :disabled="!model.trim() || (needsKey && !apiKey.trim() && !keyStored)"
          class="min-h-11 rounded-full px-4"
          @click="test"
        >
          {{ t('settings.assistantTest') }}
        </UButton>
        <span role="status" class="text-[13px]" :class="testOk === false ? 'text-rust' : 'text-primary'">{{ testMessage }}</span>
      </div>
    </fieldset>

    <section aria-labelledby="assistant-reads" class="neu-surface p-5">
      <h3 id="assistant-reads" class="mb-1.5 text-[15px] font-extrabold">{{ t('settings.assistantReads') }}</h3>
      <label v-for="item in READS" :key="item.key" class="flex min-h-11 cursor-pointer items-center gap-2.5 text-sm">
        <UCheckbox :model-value="reads[item.key]" :disabled="savingSwitch" @update:model-value="toggleRead(item.key, $event === true)" />
        <span class="flex-1 font-bold">{{ t(`settings.assistantRead.${item.key}`) }}</span>
        <span class="text-xs text-muted">{{ t(item.mode) }}</span>
      </label>
    </section>

    <section aria-labelledby="assistant-extras" class="neu-surface p-5">
      <h3 id="assistant-extras" class="mb-1.5 text-[15px] font-extrabold">{{ t('settings.assistantExtras') }}</h3>
      <label v-for="key in EXTRAS" :key="key" class="flex min-h-11 cursor-pointer items-center gap-2.5 text-sm">
        <UCheckbox :model-value="extras[key]" :disabled="savingSwitch" @update:model-value="toggleExtra(key, $event === true)" />
        <span>
          <strong>{{ t(`settings.assistantExtra.${key}`) }}</strong>
          <span class="text-muted"> · {{ t(`settings.assistantExtra.${key}Where`) }}</span>
        </span>
      </label>
      <p class="mt-2.5 border-t border-default pt-3 text-[13px]">
        <RouterLink :to="{ name: 'assistant', query: { activity: '1' } }" class="font-bold text-primary no-underline hover:text-link-hover">
          {{ t('settings.assistantActivityLink') }}
        </RouterLink>
        <span v-if="store.confirmedThisMonth !== null" class="text-muted">
          · {{ t('assistant.activity.confirmed', { count: store.confirmedThisMonth }, store.confirmedThisMonth) }}
        </span>
      </p>
    </section>
  </div>
</template>
