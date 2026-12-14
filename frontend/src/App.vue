<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { isTauri, invoke } from '@tauri-apps/api/core'
import { waitForBackend } from './api/client'
import { bootScreen } from './lib/boot'
import { useAccountsStore } from './stores/accounts'
import { useLiabilitiesStore } from './stores/liabilities'
import { useEnvelopesStore } from './stores/envelopes'
import { useNetWorthStore } from './stores/networth'
import { useDashboardLayoutStore } from './stores/dashboardLayout'
import { useCurrencyStore } from './stores/currency'
import { useFxRatesStore } from './stores/fxRates'
import { useValuationsStore } from './stores/valuations'
import { useAssetsStore } from './stores/assets'
import { useConnectionStore } from './stores/connection'
import { useDesktopNotifications } from './composables/useDesktopNotifications'
import { useAuthStore } from './stores/auth'
import { useHouseholdStore } from './stores/household'
import { useUpdateCheckStore } from './stores/updateCheck'
import { usePageActionStore } from './stores/pageActions'
import { usePageTitleStore } from './stores/pageTitle'
import { useLocaleStore } from './stores/locale'
import { useAppsStore } from './stores/apps'
import { buildNavLinks } from './lib/apps'
import { useAppLabel } from './composables/useAppLabel'
import { useOidcCallback } from './composables/useOidcCallback'
import { formatCurrency } from './lib/format'
import { en as uiEn, fr as uiFr } from '@nuxt/ui/locale'
import LoginForm from './components/LoginForm.vue'
import OnboardingScreen from './components/OnboardingScreen.vue'
import AppTopBar from './components/AppTopBar.vue'

const route = useRoute()
const router = useRouter()
const { t } = useI18n()
const accountsStore = useAccountsStore()
const liabilitiesStore = useLiabilitiesStore()
const envelopesStore = useEnvelopesStore()
const netWorthStore = useNetWorthStore()
const dashboardLayoutStore = useDashboardLayoutStore()
const currencyStore = useCurrencyStore()
const fxRatesStore = useFxRatesStore()
const valuationsStore = useValuationsStore()
const assetsStore = useAssetsStore()
const connectionStore = useConnectionStore()
const authStore = useAuthStore()
const householdStore = useHouseholdStore()
const updateCheckStore = useUpdateCheckStore()
const pageActionStore = usePageActionStore()
const pageTitleStore = usePageTitleStore()
const localeStore = useLocaleStore()
const appsStore = useAppsStore()
const oidcCallback = useOidcCallback()
const desktopNotifications = useDesktopNotifications()

const uAppLocale = computed(() => (localeStore.locale === 'fr' ? uiFr : uiEn))

// In desktop mode the backend starts as a sidecar process and can take a
// couple of seconds to come up — wait for it before firing the first
// requests, instead of showing a failed fetch on a slow cold start.
const backendReady = ref(false)
// Whether sign-in is required is known only once /auth/status answers: the app waits for it, as
// authStore.authEnabled reads false until then (#214).
const authKnown = ref(false)
const backendUnreachable = ref(false)
// Populated from the sidecar's own stdout/stderr when it doesn't come up —
// there's no console visible in a packaged app otherwise, so this is the
// only way to see *why* short of restarting with a terminal attached.
const sidecarLog = ref<string[]>([])

// First launch of the desktop shell: ask local-vs-remote before showing
// anything else. Picking remote saves + relaunches (see OnboardingScreen);
// picking local just needs to fall through to the usual boot sequence below.
const showOnboarding = ref(false)

// undefined (never loaded) is distinct from the token's own null (no auth/no
// token yet) so the guard below doesn't mistake "not loaded" for "loaded for
// no token" on an auth-disabled deployment.
const loadedForToken = ref<string | null | undefined>(undefined)

function loadData() {
  if (loadedForToken.value === authStore.token) return
  loadedForToken.value = authStore.token
  appsStore.fetchAll()
  // Whether you're in a household, for the Mine / Household switch (#206); hidden with auth off.
  if (authStore.authEnabled) householdStore.fetch().catch(() => undefined)
  accountsStore.fetchAll()
  liabilitiesStore.fetchAll()
  envelopesStore.fetchAll()
  netWorthStore.fetchAll()
  dashboardLayoutStore.fetchAll()
  fxRatesStore.fetchRates(currencyStore.referenceCurrency)
  valuationsStore.fetchAll()
  assetsStore.fetchAll()
  updateCheckStore.check()
  // Desktop notifications (#178): only the desktop app's own sidecar has the desktop channel.
  if (isTauri() && connectionStore.mode === 'local') desktopNotifications.start()
}

onUnmounted(() => desktopNotifications.stop())

async function bootAfterConnectionDecided() {
  if (!(await waitForBackend())) {
    backendUnreachable.value = true
    if (isTauri() && connectionStore.mode === 'local') {
      sidecarLog.value = await invoke<string[]>('get_sidecar_log')
    }
    return
  }
  backendReady.value = true

  try {
    await authStore.checkStatus()
  } catch {
    // A transient failure right after /health succeeded still leaves us
    // unable to tell whether auth is required — treat it the same as an
    // unreachable backend instead of silently rendering an empty dashboard.
    backendUnreachable.value = true
    return
  }
  authKnown.value = true
  if (!authStore.authEnabled || authStore.token) loadData()
}

function onOnboardingContinueLocal() {
  showOnboarding.value = false
  bootAfterConnectionDecided()
}

onMounted(async () => {
  oidcCallback.consume()
  await connectionStore.load()

  if (isTauri() && !connectionStore.configured) {
    showOnboarding.value = true
    return
  }

  await bootAfterConnectionDecided()
})

// Covers both the initial "already logged in" case and logging in fresh —
// and doubles as the recovery path if a 401 mid-session clears the token
// and the user logs back in, since the login screen shows from authStore.token too.
watch(
  () => authStore.token,
  (token) => {
    if (token && backendReady.value) loadData()
  },
)

// An invite link's page (#204) shows on its own, signed in or not: it's how a new member gets a login.
const screen = computed(() =>
  bootScreen({
    onboarding: showOnboarding.value,
    unreachable: backendUnreachable.value,
    backendReady: backendReady.value,
    authKnown: authKnown.value,
    authEnabled: authStore.authEnabled,
    signedIn: !!authStore.token,
    standaloneRoute: route.meta.standalone === true,
  }),
)

// The apps come from the server (GET /apps), in its order, minus the ones the user hid; Settings
// is always last. Labels are translated on the frontend, and counts come from the stores already
// loaded.
const appLabel = useAppLabel()
const appCounts = computed<Record<string, number>>(() => ({
  accounts: accountsStore.visibleAccounts.length,
  liabilities: liabilitiesStore.visibleLiabilities.length,
  envelopes: envelopesStore.envelopes.length,
}))

const links = computed(() => [
  ...buildNavLinks(appsStore.apps, appLabel, (app) => appCounts.value[app.id] ?? null),
  { label: t('router.settings.title'), to: '/settings', icon: 'i-lucide-settings', count: null },
])

// The router guard can't redirect away from a hidden app's page before the apps have loaded
// (a direct URL on first load) — do it once they have.
watch(
  () => appsStore.loaded && appsStore.isPathHidden(route.path),
  (hidden) => {
    if (hidden) router.replace({ name: 'pulse' })
  },
)

const netWorth = computed(() =>
  netWorthStore.current ? formatCurrency(netWorthStore.current.net_worth) : '—',
)
// router.isReady() isn't awaited before mount (see main.ts), so on the very
// first paint `route.meta` can briefly be `{}` before the initial navigation
// resolves — t(undefined) throws, where the old raw-string interpolation
// just rendered blank, so guard instead of passing an empty key straight in.
const pageKicker = computed(
  () => pageTitleStore.kicker ?? (route.meta.kicker ? t(route.meta.kicker as string) : ''),
)
const pageTitle = computed(
  () => pageTitleStore.title ?? (route.meta.title ? t(route.meta.title as string) : ''),
)

// Settings is a fixed nav + form column, not a grid that benefits from extra width: it gets the
// design's narrower 1120px, every other route its 1360px.
const isNarrowPage = computed(() => route.meta.narrow === true)
// A page that draws its own heading (the Assistant) skips the shell's kicker and title.
const isBarePage = computed(() => route.meta.bare === true)
</script>

<template>
  <UApp class="isolate" :locale="uAppLocale">
    <div
      v-if="screen === 'onboarding'"
      class="flex min-h-screen flex-col items-center justify-center bg-default text-default"
    >
      <OnboardingScreen @continue-local="onOnboardingContinueLocal" />
    </div>
    <div
      v-else-if="screen === 'unreachable'"
      class="flex min-h-screen flex-col items-center justify-center gap-3 bg-default text-default"
    >
      <span class="font-heading text-xl font-extrabold tracking-tight">CROESUS</span>
      <p class="text-muted">{{ t('nav.backendUnreachable') }}</p>
      <pre
        v-if="sidecarLog.length"
        class="neu-inset max-h-64 w-full max-w-2xl overflow-auto p-3 text-left text-xs text-muted"
      >{{ sidecarLog.join('\n') }}</pre>
    </div>
    <div
      v-else-if="screen === 'starting'"
      class="flex min-h-screen flex-col items-center justify-center gap-2 bg-default text-default"
    >
      <span class="font-heading text-xl font-extrabold tracking-tight">CROESUS</span>
      <p class="text-muted">{{ t('nav.startingUp') }}</p>
    </div>
    <div
      v-else-if="screen === 'standalone'"
      class="flex min-h-screen flex-col items-center justify-center bg-default px-4 text-default"
    >
      <RouterView />
    </div>
    <div
      v-else-if="screen === 'login'"
      class="flex min-h-screen flex-col items-center justify-center bg-default text-default"
    >
      <LoginForm />
    </div>
    <div v-else class="flex min-h-screen flex-col bg-default text-default">
      <AppTopBar :links="links" :net-worth="netWorth" />

      <div class="min-w-0">
        <!-- As designed: content capped at 1360px (1120px for Settings) with 24px gutters. -->
        <main class="mx-auto w-full px-4 pt-10 pb-16 sm:px-6" :class="isNarrowPage ? 'max-w-[1120px]' : 'max-w-[1360px]'">
          <div v-if="!isBarePage" class="mb-7 flex flex-wrap items-end justify-between gap-4">
            <div class="flex flex-col gap-1">
              <span class="text-sm text-muted">{{ pageKicker }}</span>
              <h1 class="text-[40px] leading-[1.15] font-extrabold tracking-[-0.02em]">{{ pageTitle }}</h1>
              <p v-if="pageTitleStore.subtitle" class="mt-0.5 text-[15px] text-muted">{{ pageTitleStore.subtitle }}</p>
            </div>
            <!-- As designed: 44px pills, outline then filled. -->
            <div class="flex flex-wrap items-center gap-2.5">
              <UButton
                v-if="pageActionStore.secondaryLabel"
                variant="outline"
                color="neutral"
                size="sm"
                class="min-h-11 rounded-full px-4"
                :label="pageActionStore.secondaryLabel"
                @click="pageActionStore.secondaryAction?.()"
              />
              <UButton
                v-if="pageActionStore.label"
                color="primary"
                size="sm"
                class="min-h-11 gap-2 rounded-full px-[18px] font-extrabold"
                :icon="pageActionStore.icon ?? undefined"
                :label="pageActionStore.label"
                @click="pageActionStore.action?.()"
              />
            </div>
          </div>

          <RouterView />
        </main>
      </div>
    </div>
  </UApp>
</template>
