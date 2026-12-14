<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { isTauri } from '@tauri-apps/api/core'
import { useI18n } from 'vue-i18n'
import { useToast } from '@nuxt/ui/composables'
import { api } from '../../api/client'
import { useDesktopNotifications } from '../../composables/useDesktopNotifications'
import NotificationsEmailCard from './NotificationsEmailCard.vue'
import { useAppsStore } from '../../stores/apps'
import { useNotificationsStore } from '../../stores/notifications'
import { useScopeStore } from '../../stores/scope'
import {
  ENVELOPES_APP_ID,
  type Editable,
  STALE_THRESHOLDS,
  emailState,
  hourOptions,
  noChannel,
  noChannelKey,
  showsDesktopControls,
  showsTestButton,
  showsSummaryScope,
  switchesOn,
  toggleSummary,
  weekdayOptions,
} from '../../lib/notifications'

const { t, locale } = useI18n()
const toast = useToast()
const store = useNotificationsStore()
const scopeStore = useScopeStore()
const appsStore = useAppsStore()
const desktopNotifications = useDesktopNotifications()

const loadFailed = ref(false)
// A change waiting on the server: nothing can be changed again meanwhile.
const saving = ref(false)

const inDesktopApp = isTauri()
const desktopControls = computed(() => store.settings !== null && showsDesktopControls(store.settings, inDesktopApp))
const blocked = computed(() => desktopControls.value && desktopNotifications.permission.value === 'denied')
const testButton = computed(() => store.settings !== null && showsTestButton(store.settings, inDesktopApp))
const testing = ref(false)

onMounted(async () => {
  try {
    await store.fetch()
  } catch {
    loadFailed.value = true
    return
  }
  // Reads whether the system allows notifications, without asking: that waits for a switch.
  if (desktopControls.value) desktopNotifications.readPermission().catch(() => undefined)
})

async function sendTest() {
  testing.value = true
  try {
    await api.post('/notifications/test', {})
    // Desktop: show it now rather than at the next outbox check. E-mail needs nothing more.
    if (desktopControls.value) await desktopNotifications.checkNow()
    if (!blocked.value) toast.add({ title: t('notifications.testSent') })
  } catch {
    toast.add({ title: t('notifications.testFailed'), color: 'rust' })
  } finally {
    testing.value = false
  }
}

const settings = computed(() => store.settings)
const days = computed(() => weekdayOptions(locale.value))
const hours = hourOptions()
const thresholds = computed(() => STALE_THRESHOLDS.map((days) => ({ label: t('notifications.staleDays', { days }), value: days })))
const scopes = computed(() => [
  { label: t('scope.mine'), value: 'mine' },
  { label: t('scope.household'), value: 'household' },
])
const envelopesShown = computed(() => !appsStore.hiddenAppIds.has(ENVELOPES_APP_ID))

async function save(change: Partial<Editable>) {
  saving.value = true
  if (desktopControls.value && switchesOn(change)) desktopNotifications.askPermission().catch(() => undefined)
  try {
    await store.save(change)
  } catch {
    toast.add({ title: t('notifications.saveFailed'), color: 'rust' })
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <div class="flex flex-col gap-4">
    <span class="text-[12.5px] text-muted">{{ t('notifications.description') }}</span>

    <p v-if="loadFailed" class="text-sm text-muted">{{ t('notifications.loadFailed') }}</p>

    <template v-else-if="settings">
      <div
        v-if="noChannel(settings)"
        class="flex items-start gap-3 rounded-2xl border border-dashed border-primary/45 bg-primary/6 px-5 py-4 text-sm"
        data-testid="no-channel"
      >
        <UIcon name="i-lucide-bell-off" class="mt-0.5 size-5 flex-none text-muted" />
        <span>{{ t(noChannelKey(settings)) }}</span>
      </div>

      <div
        v-if="blocked"
        class="flex items-start gap-3 rounded-2xl border border-dashed border-rust/45 bg-rust/6 px-5 py-4 text-sm"
        data-testid="blocked"
      >
        <UIcon name="i-lucide-bell-off" class="mt-0.5 size-5 flex-none text-rust" />
        <span>{{ t('notifications.blocked') }}</span>
      </div>

      <NotificationsEmailCard v-if="emailState(settings) !== 'unavailable'" :settings="settings" />

      <div class="neu-surface flex flex-col gap-4 bg-default p-5">
        <div class="flex items-center gap-3.5">
          <span class="flex min-w-0 flex-1 flex-col gap-0.5">
            <span class="text-[14.5px] font-semibold">{{ t('notifications.weeklyTitle') }}</span>
            <span class="text-[12.5px] text-muted">{{ t('notifications.weeklyDescription') }}</span>
          </span>
          <USwitch
            :model-value="settings.weekly_summary_enabled"
            :disabled="saving"
            :aria-label="t('notifications.weeklyTitle')"
            class="flex-none"
            @update:model-value="save(toggleSummary($event, scopeStore.scope))"
          />
        </div>
        <div v-if="settings.weekly_summary_enabled" class="flex flex-wrap items-end gap-3">
          <UFormField :label="t('notifications.day')">
            <USelect
              :model-value="settings.weekly_summary_day"
              :items="days"
              :disabled="saving"
              class="w-40"
              @update:model-value="save({ weekly_summary_day: $event })"
            />
          </UFormField>
          <UFormField :label="t('notifications.hour')" :help="t('notifications.hourHelp')">
            <USelect
              :model-value="settings.weekly_summary_hour"
              :items="hours"
              :disabled="saving"
              class="w-28"
              @update:model-value="save({ weekly_summary_hour: $event })"
            />
          </UFormField>
          <UFormField v-if="showsSummaryScope(scopeStore.available)" :label="t('notifications.scope')">
            <USelect
              :model-value="settings.weekly_summary_scope"
              :items="scopes"
              :disabled="saving"
              class="w-36"
              @update:model-value="save({ weekly_summary_scope: $event })"
            />
          </UFormField>
        </div>
      </div>

      <div v-if="envelopesShown" class="neu-surface flex items-center gap-3.5 bg-default px-5 py-4">
        <span class="flex min-w-0 flex-1 flex-col gap-0.5">
          <span class="text-[14.5px] font-semibold">{{ t('notifications.overspentTitle') }}</span>
          <span class="text-[12.5px] text-muted">{{ t('notifications.overspentDescription') }}</span>
        </span>
        <USwitch
          :model-value="settings.envelope_overspent_enabled"
          :disabled="saving"
          :aria-label="t('notifications.overspentTitle')"
          class="flex-none"
          @update:model-value="save({ envelope_overspent_enabled: $event })"
        />
      </div>

      <div class="neu-surface flex flex-col gap-4 bg-default p-5">
        <div class="flex items-center gap-3.5">
          <span class="flex min-w-0 flex-1 flex-col gap-0.5">
            <span class="text-[14.5px] font-semibold">{{ t('notifications.staleTitle') }}</span>
            <span class="text-[12.5px] text-muted">{{ t('notifications.staleDescription') }}</span>
          </span>
          <USwitch
            :model-value="settings.stale_valuation_enabled"
            :disabled="saving"
            :aria-label="t('notifications.staleTitle')"
            class="flex-none"
            @update:model-value="save({ stale_valuation_enabled: $event })"
          />
        </div>
        <UFormField v-if="settings.stale_valuation_enabled" :label="t('notifications.staleAfter')">
          <USelect
            :model-value="settings.stale_valuation_days"
            :items="thresholds"
            :disabled="saving"
            class="w-36"
            @update:model-value="save({ stale_valuation_days: $event })"
          />
        </UFormField>
      </div>
      <div v-if="testButton">
        <UButton icon="i-lucide-bell-ring" color="neutral" variant="outline" :loading="testing" @click="sendTest">
          {{ t('notifications.sendTest') }}
        </UButton>
      </div>
    </template>
  </div>
</template>
