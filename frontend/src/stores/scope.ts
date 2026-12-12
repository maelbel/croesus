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

  function choose(value: Scope) {
    chosen.value = value
    localStorage.setItem(storageKey.value, value)
  }

  return { scope, household, available, choose }
})
