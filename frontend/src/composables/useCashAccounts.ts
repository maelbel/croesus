import { computed, type ComputedRef } from 'vue'
import type { Account } from '../api/types'
import { cashAccounts } from '../lib/cashflow'
import { useAccountsStore } from '../stores/accounts'

/** The accounts Cash flow lists (checking, savings…), sorted by name. */
export function useCashAccounts(): ComputedRef<Account[]> {
  const accountsStore = useAccountsStore()
  return computed(() => cashAccounts(accountsStore.accounts))
}
