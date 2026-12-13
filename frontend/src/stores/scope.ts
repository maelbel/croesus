import { defineStore } from 'pinia'
import { computed, ref, watch } from 'vue'
import { useAuthStore } from './auth'
import { useHouseholdStore } from './household'
import { tokenSubject } from '../lib/sharing'

export type Scope = 'mine' | 'household'

const KEY_PREFIX = 'croesus-scope:'

/** Mine / Household (#206): which money the Dashboard, Accounts, Liabilities and Insights show.
 * Household is offered only once you're in one; the choice is kept per login on this browser, so
 * two people sharing it don't inherit each other's. */
export const useScopeStore = defineStore('scope', () => {
  const authStore = useAuthStore()
  const householdStore = useHouseholdStore()

  const storageKey = computed(() => KEY_PREFIX + (tokenSubject(authStore.token) ?? ''))
  const chosen = ref<Scope>('mine')

  watch(
    storageKey,
    (key) => {
      chosen.value = localStorage.getItem(key) === 'household' ? 'household' : 'mine'
    },
    { immediate: true },
  )

  const available = computed(() => householdStore.household !== null)
  /** What's shown: your choice, or Mine when you're in no household. */
  const scope = computed<Scope>(() => (available.value ? chosen.value : 'mine'))
  const household = computed(() => scope.value === 'household')

  /** Whether the scope is known (#215): with sign-in on, it reads Mine until this login's household
   * has been asked for, so a request sent before then could ask for the wrong one. */
  const ready = computed(() => !authStore.authEnabled || householdStore.loadedFor === authStore.token)
  /** The scope once known, null before: what to watch to fetch again when it changes. */
  const settled = computed<Scope | null>(() => (ready.value ? scope.value : null))

  /** Resolves once the scope is known: a scoped request waits for it rather than asking for Mine. */
  function untilReady(): Promise<void> {
    if (ready.value) return Promise.resolve()
    return new Promise((resolve) => {
      const stop = watch(ready, (isReady) => {
        if (!isReady) return
        stop()
        resolve()
      })
    })
  }

  /** Runs `refetch` when the scope changes once known: not when it first settles, as the request
   * that waited with untilReady() already asks for the right one. */
  function onChange(refetch: () => void) {
    return watch(settled, (now, before) => {
      if (now !== null && before !== null) refetch()
    })
  }

  function choose(value: Scope) {
    chosen.value = value
    localStorage.setItem(storageKey.value, value)
  }

  return { scope, household, available, ready, settled, untilReady, onChange, choose }
})
