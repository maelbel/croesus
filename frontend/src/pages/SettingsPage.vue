<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { isTauri } from '@tauri-apps/api/core'
import { useI18n } from 'vue-i18n'
import { useToast } from '@nuxt/ui/composables'
import type { NavigationMenuItem } from '@nuxt/ui'
import { useThemeStore } from '../stores/theme'
import { LOCALES, useLocaleStore } from '../stores/locale'
import { useCurrencyStore } from '../stores/currency'
import { CURRENCIES } from '../api/types'
import { useAccountsStore } from '../stores/accounts'
import { useLiabilitiesStore } from '../stores/liabilities'
import { useEnvelopesStore } from '../stores/envelopes'
import { useAuthStore } from '../stores/auth'
import { useUpdateCheckStore } from '../stores/updateCheck'
import { useAppsStore } from '../stores/apps'
import { useBudgetStore } from '../stores/budget'
import { usePulseStore } from '../stores/pulse'
import { parseAmount } from '../lib/recurring'
import { useAppLabel } from '../composables/useAppLabel'
import type { AppInfo } from '../api/types'
import { resolveBaseUrl } from '../api/client'
import { useConnectionForm, useApplyConnection } from '../composables/useConnectionForm'
import { useConfirm } from '../composables/useConfirm'
import ConnectionModeFields from '../components/ConnectionModeFields.vue'
import AssistantSettingsSection from '../components/assistant/AssistantSettingsSection.vue'
import ExportSection from '../components/settings/ExportSection.vue'
import HouseholdSection from '../components/settings/HouseholdSection.vue'
import NotificationsSection from '../components/settings/NotificationsSection.vue'
import { useRoute } from 'vue-router'
import { ASSISTANT_APP_ID, useAssistantStore } from '../stores/assistant'

const { t } = useI18n()
const toast = useToast()
const confirm = useConfirm()

const themeStore = useThemeStore()
const localeStore = useLocaleStore()
const currencyStore = useCurrencyStore()
const currencyOptions = computed(() => CURRENCIES.map((value) => ({ label: value, value })))
const accountsStore = useAccountsStore()
const liabilitiesStore = useLiabilitiesStore()
const envelopesStore = useEnvelopesStore()
const authStore = useAuthStore()
const updateCheckStore = useUpdateCheckStore()
const appsStore = useAppsStore()
const appLabel = useAppLabel()

// The app whose toggle is waiting on the server, so it can't be flipped twice meanwhile.
const pendingApp = ref<string | null>(null)

async function toggleApp(app: AppInfo, enabled: boolean) {
  pendingApp.value = app.id
  try {
    await appsStore.setEnabled(app.id, enabled)
  } catch {
    toast.add({ title: t('settings.appToggleFailed', { app: appLabel(app) }), color: 'rust' })
  } finally {
    pendingApp.value = null
  }
}

// Only the desktop shell can choose between a local sidecar and a remote
// server — the self-hosted/browser build always just talks to VITE_API_URL.
const isTauriApp = isTauri()

type Category = 'appearance' | 'apps' | 'assistant' | 'budget' | 'notifications' | 'connection' | 'account' | 'household' | 'export' | 'danger' | 'about'
const CATEGORIES: Category[] = ['appearance', 'apps', 'assistant', 'budget', 'notifications', 'connection', 'account', 'household', 'export', 'danger', 'about']
// A link can open a section directly (?section=assistant), e.g. from the Assistant page.
const route = useRoute()
const sectionFromQuery = (value: unknown): Category =>
  (CATEGORIES as unknown[]).includes(value) ? (value as Category) : 'appearance'
const activeCategory = ref<Category>(sectionFromQuery(route.query.section))
watch(
  () => route.query.section,
  (section) => {
    if (section) activeCategory.value = sectionFromQuery(section)
  },
)

// The optional Assistant: its section shows while it's on, and Apps asks to set it up until a
// provider is saved.
const assistantStore = useAssistantStore()
const assistantOn = computed(() => assistantStore.enabled)
const assistantNeedsSetup = computed(() => assistantOn.value && assistantStore.settings?.configured === false)
watch(
  [activeCategory, assistantOn],
  ([category, on]) => {
    if (category === 'apps' && on) assistantStore.fetchSettings().catch(() => undefined)
  },
  { immediate: true },
)

// `onSelect` sets the active category explicitly rather than relying on
// UNavigationMenu's v-model alone — its items default to `type: 'link'`,
// which without a `to` doesn't reliably drive modelValue on click. Likewise
// `active` has to be set per item ourselves: with no `to`, the menu has no
// route to match against, so nothing is ever marked active on its own —
// there's no built-in "current section" indicator otherwise.
function select(value: Category) {
  return () => {
    activeCategory.value = value
  }
}

// Only the categories that actually have something to show — Connection is
// desktop-only, Account only exists once auth is turned on for this instance.
const categories = computed<NavigationMenuItem[]>(() => [
  { label: t('settings.appearanceTitle'), icon: 'i-lucide-palette', value: 'appearance' },
  { label: t('settings.appsTitle'), icon: 'i-lucide-layout-grid', value: 'apps' },
  ...(assistantOn.value ? [{ label: t('settings.assistantTitle'), icon: 'i-lucide-sparkles', value: 'assistant' }] : []),
  { label: t('settings.budgetTitle'), icon: 'i-lucide-piggy-bank', value: 'budget' },
  { label: t('notifications.title'), icon: 'i-lucide-bell', value: 'notifications' },
  ...(isTauriApp ? [{ label: t('settings.connectionTitle'), icon: 'i-lucide-server', value: 'connection' }] : []),
  ...(authStore.authEnabled ? [{ label: t('settings.accountTitle'), icon: 'i-lucide-user', value: 'account' }] : []),
  // Households need separate logins (#204): with auth off there's only one implicit user.
  ...(authStore.authEnabled ? [{ label: t('household.title'), icon: 'i-lucide-users', value: 'household' }] : []),
  { label: t('settings.exportTitle'), icon: 'i-lucide-download', value: 'export' },
  { label: t('settings.dangerZoneTitle'), icon: 'i-lucide-trash-2', value: 'danger' },
  { label: t('settings.aboutTitle'), icon: 'i-lucide-info', value: 'about' },
].map((item): NavigationMenuItem => ({
  ...item,
  active: item.value === activeCategory.value,
  onSelect: select(item.value as Category),
  // A trailing icon (rather than a text badge) reads as a quiet "something's here"
  // hint next to About, not a number to parse — matches how little attention an
  // available update needs before you've actually opened the section.
  ...(item.value === 'about' && updateCheckStore.updateAvailable
    ? { trailingIcon: 'i-lucide-arrow-up-circle' }
    : {}),
})))

// The "everything else" monthly budget used by "left to spend": loaded with its section.
const budgetStore = useBudgetStore()
const everythingElse = ref('')
const savingBudget = ref(false)
const everythingElseInvalid = computed(() => everythingElse.value.trim() !== '' && parseAmount(everythingElse.value, true) === null)

// The low-balance buffer Pulse compares projected balances with, in the same section.
const pulseStore = usePulseStore()
const lowBalanceBuffer = ref('')
const savingBuffer = ref(false)
const lowBalanceBufferInvalid = computed(() => lowBalanceBuffer.value.trim() !== '' && parseAmount(lowBalanceBuffer.value, true) === null)

watch(activeCategory, async (category) => {
  if (category !== 'budget') return
  try {
    await Promise.all([budgetStore.fetchSettings(), pulseStore.fetchSettings()])
    everythingElse.value = budgetStore.settings?.everything_else_monthly ?? ''
    lowBalanceBuffer.value = pulseStore.settings?.low_balance_buffer ?? ''
  } catch {
    toast.add({ title: t('settings.budgetLoadFailed'), color: 'rust' })
  }
})

async function saveLowBalanceBuffer() {
  const amount = parseAmount(lowBalanceBuffer.value, true)
  if (amount === null) return
  savingBuffer.value = true
  try {
    await pulseStore.saveLowBalanceBuffer(amount.toFixed(2))
    lowBalanceBuffer.value = pulseStore.settings?.low_balance_buffer ?? ''
    toast.add({ title: t('settings.budgetSaved'), color: 'primary' })
  } catch {
    toast.add({ title: t('settings.budgetSaveFailed'), color: 'rust' })
  } finally {
    savingBuffer.value = false
  }
}

async function saveEverythingElse() {
  if (everythingElseInvalid.value) return
  const amount = everythingElse.value.trim() === '' ? null : parseAmount(everythingElse.value, true)
  savingBudget.value = true
  try {
    await budgetStore.saveEverythingElse(amount === null ? null : amount.toFixed(2))
    everythingElse.value = budgetStore.settings?.everything_else_monthly ?? ''
    toast.add({ title: t('settings.budgetSaved'), color: 'primary' })
  } catch {
    toast.add({ title: t('settings.budgetSaveFailed'), color: 'rust' })
  } finally {
    savingBudget.value = false
  }
}

const {
  mode: pendingMode,
  serverUrl: pendingServerUrl,
  testing,
  testError,
  testOk,
  testConnection,
  resetTest,
} = useConnectionForm()
const { applying, apply: applyConnectionMode } = useApplyConnection()

function applyConnection() {
  return applyConnectionMode(pendingMode.value, pendingServerUrl.value, testOk.value)
}

async function deleteAllData() {
  const total =
    accountsStore.accounts.length + liabilitiesStore.liabilities.length + envelopesStore.envelopes.length
  if (total === 0) return
  const confirmed = await confirm(
    t('settings.deleteAllConfirm', {
      accounts: accountsStore.accounts.length,
      liabilities: liabilitiesStore.liabilities.length,
      envelopes: envelopesStore.envelopes.length,
    }),
    { confirmLabel: t('common.deleteAll'), confirmColor: 'rust' },
  )
  if (!confirmed) return

  const results = await Promise.allSettled([
    ...accountsStore.accounts.map((a) => accountsStore.remove(a.id)),
    ...liabilitiesStore.liabilities.map((l) => liabilitiesStore.remove(l.id)),
    ...envelopesStore.envelopes.map((e) => envelopesStore.remove(e.id)),
  ])

  const failed = results.filter((r) => r.status === 'rejected').length
  if (failed > 0) {
    toast.add({
      title: t('settings.deleteAllFailedTitle', { total }, failed),
      description: t('settings.deleteAllFailedDescription'),
      color: 'rust',
    })
  }
}
</script>

<template>
  <div class="flex flex-col gap-8 sm:flex-row sm:items-start">
    <UNavigationMenu
      v-model="activeCategory"
      :items="categories"
      orientation="vertical"
      type="single"
      class="w-full flex-none sm:w-52"
    />

    <div class="min-w-0 max-w-[560px] flex-1">
      <div v-if="activeCategory === 'appearance'" class="neu-surface flex flex-col divide-y divide-default bg-default">
        <div class="flex items-center gap-3.5 px-5 py-4">
          <span class="flex min-w-0 flex-1 flex-col gap-0.5">
            <span class="text-[14.5px] font-semibold">{{ t('settings.appearanceTitle') }}</span>
            <span class="text-[12.5px] text-muted">{{ t('settings.appearanceDescription') }}</span>
          </span>
          <div class="neu-inset flex flex-none">
            <UButton size="sm" :variant="themeStore.mode === 'dark' ? 'solid' : 'ghost'" color="neutral" @click="themeStore.setMode('dark')">
              {{ t('settings.dark') }}
            </UButton>
            <UButton size="sm" :variant="themeStore.mode === 'light' ? 'solid' : 'ghost'" color="neutral" @click="themeStore.setMode('light')">
              {{ t('settings.light') }}
            </UButton>
          </div>
        </div>
        <div class="flex items-center gap-3.5 px-5 py-4">
          <span class="flex min-w-0 flex-1 flex-col gap-0.5">
            <span class="text-[14.5px] font-semibold">{{ t('settings.languageTitle') }}</span>
            <span class="text-[12.5px] text-muted">{{ t('settings.languageDescription') }}</span>
          </span>
          <div class="neu-inset flex flex-none">
            <UButton
              v-for="locale in LOCALES"
              :key="locale.value"
              size="sm"
              :variant="localeStore.locale === locale.value ? 'solid' : 'ghost'"
              color="neutral"
              @click="localeStore.setLocale(locale.value)"
            >
              {{ locale.label }}
            </UButton>
          </div>
        </div>
        <div class="flex items-center gap-3.5 px-5 py-4">
          <span class="flex min-w-0 flex-1 flex-col gap-0.5">
            <span class="text-[14.5px] font-semibold">{{ t('settings.currencyTitle') }}</span>
            <span class="text-[12.5px] text-muted">{{ t('settings.currencyDescription') }}</span>
          </span>
          <USelect
            :model-value="currencyStore.referenceCurrency"
            :items="currencyOptions"
            class="w-32 flex-none"
            @update:model-value="currencyStore.setReferenceCurrency($event)"
          />
        </div>
      </div>

      <div v-else-if="activeCategory === 'apps'" class="flex flex-col gap-3">
        <span class="text-[12.5px] text-muted">{{ t('settings.appsDescription') }}</span>
        <div class="neu-surface flex flex-col divide-y divide-default bg-default">
          <div v-for="app in appsStore.apps" :key="app.id" class="flex items-center gap-3.5 px-5 py-4">
            <UIcon :name="app.icon" class="size-5 flex-none text-muted" />
            <span class="flex min-w-0 flex-1 flex-col gap-0.5">
              <span class="flex flex-wrap items-center gap-2 text-[14.5px] font-semibold">
                {{ appLabel(app) }}
                <UBadge v-if="app.id === ASSISTANT_APP_ID" color="neutral" variant="subtle" size="sm">{{ t('settings.appOptional') }}</UBadge>
              </span>
              <span v-if="app.id === ASSISTANT_APP_ID" class="text-[12.5px] text-muted">{{ t('settings.appAssistantDescription') }}</span>
              <span v-if="!app.can_hide" class="text-[12.5px] text-muted">{{ t('settings.appAlwaysOn') }}</span>
            </span>
            <USwitch
              :model-value="app.enabled"
              :disabled="!app.can_hide || pendingApp === app.id"
              :aria-label="appLabel(app)"
              class="flex-none"
              @update:model-value="toggleApp(app, $event)"
            />
          </div>
        </div>
        <div
          v-if="assistantNeedsSetup"
          class="flex flex-wrap items-center gap-3 rounded-2xl border border-dashed border-primary/45 bg-primary/6 px-5 py-4 text-sm"
        >
          <span class="flex-[1_1_260px]">{{ t('settings.assistantSetupBanner') }}</span>
          <UButton color="primary" class="min-h-11 rounded-full px-4 text-[13px] font-extrabold" @click="activeCategory = 'assistant'">
            {{ t('settings.assistantSetup') }}
          </UButton>
        </div>
      </div>

      <div v-else-if="activeCategory === 'assistant'">
        <AssistantSettingsSection v-if="assistantOn" />
        <p v-else class="text-sm text-muted">{{ t('settings.assistantOff') }}</p>
      </div>

      <div v-else-if="activeCategory === 'budget'" class="flex flex-col gap-4">
        <form class="neu-surface flex flex-col gap-4 bg-default p-5" @submit.prevent="saveEverythingElse">
          <span class="flex flex-col gap-0.5">
            <span class="text-[14.5px] font-semibold">{{ t('settings.everythingElseTitle') }}</span>
            <span class="text-[12.5px] text-muted">{{ t('settings.everythingElseDescription') }}</span>
          </span>
          <UFormField :label="t('settings.everythingElseLabel')" :error="everythingElseInvalid ? t('settings.everythingElseInvalid') : undefined">
            <UInput v-model="everythingElse" inputmode="decimal" :placeholder="t('settings.everythingElsePlaceholder')" class="w-48" />
          </UFormField>
          <div>
            <UButton type="submit" :loading="savingBudget" :disabled="everythingElseInvalid">{{ t('common.save') }}</UButton>
          </div>
        </form>

        <form class="neu-surface flex flex-col gap-4 bg-default p-5" @submit.prevent="saveLowBalanceBuffer">
          <span class="flex flex-col gap-0.5">
            <span class="text-[14.5px] font-semibold">{{ t('settings.lowBalanceTitle') }}</span>
            <span class="text-[12.5px] text-muted">{{ t('settings.lowBalanceDescription') }}</span>
          </span>
          <UFormField :label="t('settings.lowBalanceLabel')" :error="lowBalanceBufferInvalid ? t('settings.everythingElseInvalid') : undefined">
            <UInput v-model="lowBalanceBuffer" inputmode="decimal" :placeholder="t('settings.lowBalancePlaceholder')" class="w-48" />
          </UFormField>
          <div>
            <UButton type="submit" :loading="savingBuffer" :disabled="lowBalanceBufferInvalid || !lowBalanceBuffer.trim()">{{ t('common.save') }}</UButton>
          </div>
        </form>
      </div>

      <div v-else-if="activeCategory === 'connection'" class="neu-surface flex flex-col gap-4 bg-default p-5">
        <span class="text-[12.5px] text-muted">{{ t('settings.connectionDescription') }}</span>
        <ConnectionModeFields
          v-model:mode="pendingMode"
          v-model:server-url="pendingServerUrl"
          :testing="testing"
          :test-error="testError"
          :test-ok="testOk"
          @test="testConnection"
          @reset-test="resetTest"
        />
        <div class="flex flex-col items-start gap-2">
          <UButton
            color="primary"
            :loading="applying"
            :disabled="pendingMode === 'remote' && !testOk"
            @click="applyConnection"
          >
            {{ t('settings.saveAndRestart') }}
          </UButton>
          <span class="text-[12.5px] text-muted">{{ t('settings.switchingRestarts') }}</span>
        </div>
      </div>

      <div v-else-if="activeCategory === 'account'" class="flex flex-col gap-6">
        <div class="neu-surface flex flex-col divide-y divide-default bg-default">
          <div v-if="authStore.passwordEnabled" class="flex items-center gap-3.5 px-5 py-4">
            <span class="flex-1 text-[14.5px] font-semibold">{{ t('settings.passwordLoginLabel') }}</span>
            <span class="flex-none text-[13.5px] text-muted">{{ t('settings.passwordLoginValue') }}</span>
          </div>
          <div v-if="authStore.oidcEnabled" class="flex items-center gap-3.5 px-5 py-4">
            <span class="flex-1 text-[14.5px] font-semibold">{{ t('settings.ssoLabel') }}</span>
            <span class="flex-none text-[13.5px] text-muted">{{ authStore.oidcDisplayName }}</span>
          </div>
          <div class="flex items-center gap-3.5 px-5 py-4">
            <span class="flex min-w-0 flex-1 flex-col gap-0.5">
              <span class="text-[14.5px] font-semibold">{{ t('settings.sessionTitle') }}</span>
              <span class="text-[12.5px] text-muted">{{ t('settings.sessionDescription') }}</span>
            </span>
            <UButton color="neutral" variant="outline" class="flex-none" @click="authStore.logout()">
              {{ t('settings.logOut') }}
            </UButton>
          </div>
        </div>
      </div>

      <NotificationsSection v-else-if="activeCategory === 'notifications'" />

      <HouseholdSection v-else-if="activeCategory === 'household' && authStore.authEnabled" />

      <ExportSection v-else-if="activeCategory === 'export'" />

      <div v-else-if="activeCategory === 'danger'" class="neu-surface bg-default">
        <div class="flex items-center gap-3.5 px-5 py-4">
          <span class="flex min-w-0 flex-1 flex-col gap-0.5">
            <span class="text-[14.5px] font-semibold text-rust">{{ t('settings.deleteAllData') }}</span>
            <span class="text-[12.5px] text-muted">{{ t('settings.deleteAllDataDescription') }}</span>
          </span>
          <UButton color="rust" variant="outline" class="flex-none" @click="deleteAllData">
            {{ t('settings.deleteAllData') }}
          </UButton>
        </div>
      </div>

      <div v-else-if="activeCategory === 'about'" class="neu-surface flex flex-col divide-y divide-default bg-default">
        <!-- Desktop already has this in the Connection section above (with a form to change it) —
             self-hosted/browser mode never shows which backend it's actually talking to anywhere
             else, so it belongs here instead of being omitted for that build. -->
        <div v-if="!isTauriApp" class="flex items-center gap-3.5 px-5 py-4">
          <span class="flex min-w-0 flex-1 flex-col gap-0.5">
            <span class="text-[14.5px] font-semibold">{{ t('settings.selfHostedInstanceTitle') }}</span>
            <span class="truncate text-[12.5px] text-muted">{{ t('settings.selfHostedInstanceDescription') }}</span>
          </span>
          <span class="flex-none truncate text-[13.5px] text-muted">{{ resolveBaseUrl() }}</span>
        </div>
        <div class="flex items-center gap-3.5 px-5 py-4">
          <span class="flex min-w-0 flex-1 flex-col gap-0.5">
            <span class="text-[14.5px] font-semibold">{{ t('settings.versionTitle') }}</span>
            <span class="text-[12.5px] text-muted">
              {{
                updateCheckStore.updateAvailable && updateCheckStore.latestRelease
                  ? t('settings.versionUpdateAvailable', { version: updateCheckStore.latestRelease.version })
                  : t('settings.versionUpToDate')
              }}
            </span>
          </span>
          <UButton
            v-if="updateCheckStore.updateAvailable && updateCheckStore.latestRelease"
            :to="updateCheckStore.latestRelease.url"
            target="_blank"
            color="primary"
            size="sm"
            class="flex-none"
          >
            {{ t('settings.viewRelease') }}
          </UButton>
          <span v-else class="flex-none font-heading text-[14.5px] font-extrabold">v{{ updateCheckStore.currentVersion }}</span>
        </div>
        <div class="flex items-center gap-3.5 px-5 py-4">
          <span class="flex min-w-0 flex-1 flex-col gap-0.5">
            <span class="text-[14.5px] font-semibold">{{ t('settings.sourceCodeTitle') }}</span>
            <span class="text-[12.5px] text-muted">{{ t('settings.sourceCodeDescription') }}</span>
          </span>
          <UButton to="https://github.com/maelbel/croesus" target="_blank" color="neutral" variant="outline" size="sm" class="flex-none">
            {{ t('settings.viewOnGithub') }}
          </UButton>
        </div>
        <div class="flex items-center gap-3.5 px-5 py-4">
          <span class="flex min-w-0 flex-1 flex-col gap-0.5">
            <span class="text-[14.5px] font-semibold">{{ t('settings.reportIssueTitle') }}</span>
            <span class="text-[12.5px] text-muted">{{ t('settings.reportIssueDescription') }}</span>
          </span>
          <UButton to="https://github.com/maelbel/croesus/issues/new" target="_blank" color="neutral" variant="outline" size="sm" class="flex-none">
            {{ t('settings.reportIssue') }}
          </UButton>
        </div>
        <div class="flex items-center gap-3.5 px-5 py-4">
          <span class="flex min-w-0 flex-1 flex-col gap-0.5">
            <span class="text-[14.5px] font-semibold">{{ t('settings.dataSourcesTitle') }}</span>
            <span class="text-[12.5px] text-muted [text-wrap:pretty]">{{ t('settings.dataSourcesDescription') }}</span>
          </span>
        </div>
      </div>
    </div>
  </div>
</template>
