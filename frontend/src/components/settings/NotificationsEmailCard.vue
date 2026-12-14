<script setup lang="ts">
// Settings › Notifications: the e-mail address notifications go to (#178). Shown only where the
// server can send e-mail. Nothing is e-mailed until the address is confirmed with its code.
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useToast } from '@nuxt/ui/composables'
import type { NotificationSettings } from '../../api/types'
import { emailErrorKey, emailLanguage, emailState } from '../../lib/notifications'
import { useNotificationsStore } from '../../stores/notifications'

const props = defineProps<{ settings: NotificationSettings }>()

const { t, locale } = useI18n()
const toast = useToast()
const store = useNotificationsStore()

const state = computed(() => emailState(props.settings))
// One request at a time.
const busy = ref(false)
// Typing an address: always with none saved, or after "Change address".
const editing = ref(false)
const address = ref('')
const language = ref<'en' | 'fr'>(props.settings.email ? props.settings.email_language : emailLanguage(locale.value))
const digits = ref<(number | undefined)[]>([])

const showsForm = computed(() => state.value === 'none' || editing.value)
const languages = computed(() => [
  { label: t('notifications.email.english'), value: 'en' },
  { label: t('notifications.email.french'), value: 'fr' },
])

// A new code means a new entry.
watch(() => props.settings.email, () => (digits.value = []))

async function run(action: () => Promise<unknown>, done?: string) {
  // The code field confirms on its own once full: a press of Enter right after mustn't send it twice.
  if (busy.value) return false
  busy.value = true
  try {
    await action()
    if (done) toast.add({ title: t(done) })
    return true
  } catch (error) {
    toast.add({ title: t(emailErrorKey(error)), color: 'rust' })
    return false
  } finally {
    busy.value = false
  }
}

async function sendCode() {
  const ok = await run(() => store.saveEmail(address.value.trim(), language.value), 'notifications.email.codeSent')
  if (ok) editing.value = false
}

function resend() {
  if (props.settings.email) run(() => store.saveEmail(props.settings.email!, language.value), 'notifications.email.codeSent')
}

function confirm() {
  run(() => store.confirmEmail(digits.value.join('')), 'notifications.email.confirmedToast')
}

function changeLanguage(value: 'en' | 'fr') {
  language.value = value
  // A confirmed address only changes language: no code is sent.
  if (state.value === 'confirmed' && !editing.value) {
    run(() => store.saveEmail(props.settings.email!, value), 'notifications.email.saved')
  }
}

function startEditing() {
  address.value = props.settings.email ?? ''
  editing.value = true
}

function remove() {
  run(() => store.removeEmail(), 'notifications.email.removed').then((ok) => {
    if (ok) editing.value = false
  })
}
</script>

<template>
  <div class="neu-surface flex flex-col gap-4 bg-default p-5" data-testid="email-card">
    <div class="flex items-center gap-3.5">
      <UIcon name="i-lucide-mail" class="size-5 flex-none text-muted" />
      <span class="flex min-w-0 flex-1 flex-col gap-0.5">
        <span class="flex items-center gap-2 text-[14.5px] font-semibold">
          {{ t('notifications.email.title') }}
          <UBadge v-if="state === 'confirmed' && !editing" color="primary" variant="subtle" size="sm">
            {{ t('notifications.email.confirmed') }}
          </UBadge>
        </span>
        <span class="text-[12.5px] text-muted">{{ t('notifications.email.description') }}</span>
      </span>
    </div>

    <form v-if="showsForm" class="flex flex-wrap items-end gap-3" @submit.prevent="sendCode">
      <UFormField :label="t('notifications.email.address')" class="min-w-60 flex-1">
        <UInput
          v-model="address"
          type="email"
          autocomplete="email"
          required
          :placeholder="t('notifications.email.addressPlaceholder')"
          :disabled="busy"
          class="w-full"
        />
      </UFormField>
      <UFormField :label="t('notifications.email.language')">
        <USelect v-model="language" :items="languages" :disabled="busy" class="w-36" />
      </UFormField>
      <UButton type="submit" :loading="busy" :disabled="!address.trim()">{{ t('notifications.email.sendCode') }}</UButton>
      <UButton v-if="editing" color="neutral" variant="ghost" :disabled="busy" @click="editing = false">
        {{ t('notifications.email.cancel') }}
      </UButton>
    </form>

    <template v-else>
      <div v-if="state === 'pending'" class="flex flex-col gap-3">
        <span class="text-sm">{{ t('notifications.email.codeSentTo', { email: settings.email }) }}</span>
        <form class="flex flex-wrap items-end gap-3" @submit.prevent="confirm">
          <UFormField :label="t('notifications.email.code')">
            <UPinInput v-model="digits" type="number" otp :length="6" :disabled="busy" @complete="confirm" />
          </UFormField>
          <UButton type="submit" :loading="busy" :disabled="digits.filter((d) => d !== undefined).length < 6">
            {{ t('notifications.email.confirm') }}
          </UButton>
          <UButton color="neutral" variant="outline" :disabled="busy" @click="resend">
            {{ t('notifications.email.resend') }}
          </UButton>
        </form>
      </div>

      <div class="flex flex-wrap items-end gap-3">
        <span v-if="state === 'confirmed'" class="min-w-0 flex-1 self-center truncate text-sm font-medium">
          {{ settings.email }}
        </span>
        <UFormField v-if="state === 'confirmed'" :label="t('notifications.email.language')">
          <USelect
            :model-value="language"
            :items="languages"
            :disabled="busy"
            class="w-36"
            @update:model-value="changeLanguage($event as 'en' | 'fr')"
          />
        </UFormField>
        <UButton color="neutral" variant="outline" :disabled="busy" @click="startEditing">
          {{ t('notifications.email.change') }}
        </UButton>
        <UButton color="rust" variant="ghost" icon="i-lucide-trash-2" :disabled="busy" @click="remove">
          {{ t('notifications.email.remove') }}
        </UButton>
      </div>
    </template>
  </div>
</template>
