<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { isTauri } from '@tauri-apps/api/core'
import { resolveBaseUrl } from '../api/client'
import { useAuthStore } from '../stores/auth'
import { useHouseholdStore } from '../stores/household'
import { MIN_PASSWORD_LENGTH, joinError, type JoinError } from '../lib/household'
import type { InvitePreview } from '../api/types'

// Opened from an invite link (#204), with or without a login: App.vue shows this page instead of the
// login screen. A new member creates a password login or signs in with SSO; someone already signed in
// joins with their own login.

const { t } = useI18n()
const route = useRoute()
const router = useRouter()
const authStore = useAuthStore()
const store = useHouseholdStore()

const token = computed(() => (typeof route.query.token === 'string' ? route.query.token : ''))
const preview = ref<InvitePreview | null>(null)
const loading = ref(true)
const error = ref<JoinError | null>(null)

const username = ref('')
const displayName = ref('')
const password = ref('')
const submitting = ref(false)
const passwordTooShort = computed(() => password.value.length > 0 && password.value.length < MIN_PASSWORD_LENGTH)

const signedIn = computed(() => Boolean(authStore.token))
// The desktop shell's SSO flow doesn't carry an invite: from there, join with a password.
const ssoAvailable = computed(() => authStore.oidcEnabled && !isTauri())

onMounted(async () => {
  if (!token.value) {
    error.value = 'invalid'
    loading.value = false
    return
  }
  try {
    preview.value = await store.preview(token.value)
  } catch (e) {
    error.value = joinError(e, false)
  } finally {
    loading.value = false
  }
})

async function joinWithNewLogin() {
  if (passwordTooShort.value) return
  submitting.value = true
  error.value = null
  try {
    await store.join({
      token: token.value,
      username: username.value.trim(),
      password: password.value,
      display_name: displayName.value.trim() || null,
    })
    await router.replace({ name: 'settings', query: { section: 'household' } })
  } catch (e) {
    error.value = joinError(e, false)
  } finally {
    submitting.value = false
  }
}

async function joinWithThisLogin() {
  submitting.value = true
  error.value = null
  try {
    await store.joinWithThisLogin(token.value)
    await router.replace({ name: 'settings', query: { section: 'household' } })
  } catch (e) {
    error.value = joinError(e, true)
  } finally {
    submitting.value = false
  }
}

function joinWithSso() {
  const params = new URLSearchParams({ redirect_uri: window.location.origin, invite: token.value })
  window.location.href = `${resolveBaseUrl()}/auth/oidc/login?${params}`
}
</script>

<template>
  <div class="neu-surface flex w-full max-w-sm flex-col gap-4 p-8">
    <div class="flex flex-col gap-1">
      <span class="font-heading text-xl font-extrabold tracking-tight">CROESUS</span>
      <span v-if="preview" class="text-sm text-muted">
        {{ t('join.invitedBy', { name: preview.invited_by, household: preview.household_name || t('household.defaultName') }) }}
      </span>
    </div>

    <p v-if="loading" class="text-sm text-muted">{{ t('join.loading') }}</p>

    <template v-else-if="preview">
      <template v-if="signedIn">
        <p class="text-sm">{{ t('join.withThisLogin') }}</p>
        <UButton block :loading="submitting" @click="joinWithThisLogin">{{ t('join.join') }}</UButton>
      </template>

      <template v-else>
        <span class="text-sm text-muted">{{ t('join.nothingShared') }}</span>
        <UForm v-if="authStore.passwordEnabled" class="flex flex-col gap-4" @submit="joinWithNewLogin">
          <UFormField :label="t('join.displayName')" :hint="t('join.optional')">
            <UInput v-model="displayName" autocomplete="name" maxlength="100" class="w-full" />
          </UFormField>
          <UFormField :label="t('login.username')" required>
            <UInput v-model="username" autocomplete="username" autofocus class="w-full" />
          </UFormField>
          <UFormField
            :label="t('login.password')"
            required
            :error="passwordTooShort ? t('join.errors.passwordTooShort', { min: MIN_PASSWORD_LENGTH }) : undefined"
          >
            <UInput v-model="password" type="password" autocomplete="new-password" class="w-full" />
          </UFormField>
          <UButton type="submit" block :loading="submitting" :disabled="!username.trim() || password.length < MIN_PASSWORD_LENGTH">
            {{ t('join.createAndJoin') }}
          </UButton>
        </UForm>

        <div v-if="authStore.passwordEnabled && ssoAvailable" class="flex items-center gap-3">
          <div class="h-px flex-1 bg-default" />
          <span class="text-xs text-muted">{{ t('login.or') }}</span>
          <div class="h-px flex-1 bg-default" />
        </div>

        <UButton v-if="ssoAvailable" variant="outline" color="neutral" block @click="joinWithSso">
          {{ t('join.joinWith', { provider: authStore.oidcDisplayName }) }}
        </UButton>
      </template>
    </template>

    <p v-if="error" class="text-sm text-error">{{ t(`join.errors.${error}`, { min: MIN_PASSWORD_LENGTH }) }}</p>
    <RouterLink v-if="error === 'invalid' || error === 'alreadyMember'" to="/" class="text-sm text-primary">
      {{ t('join.backToApp') }}
    </RouterLink>
  </div>
</template>
