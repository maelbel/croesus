<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import type { Account } from '../api/types'
import { groupAccounts } from '../lib/accounts'
import { cashAccounts } from '../lib/cashflow'
import { formatCurrency } from '../lib/format'
import { useCategories } from '../composables/useCategories'
import { usePageAction } from '../composables/usePageAction'
import { usePageTitle } from '../composables/usePageTitle'
import { useAccountsStore } from '../stores/accounts'
import { useCashflowStore } from '../stores/cashflow'
import { useFxRatesStore } from '../stores/fxRates'
import { usePayeesStore } from '../stores/payees'
import { useValuationsStore } from '../stores/valuations'
import AccountDetails from '../components/accounts/AccountDetails.vue'
import AccountFormModal from '../components/accounts/AccountFormModal.vue'
import AccountsList from '../components/accounts/AccountsList.vue'
import PageLoadingSkeleton from '../components/PageLoadingSkeleton.vue'

// Wealth › Accounts, as the artboard draws it: the accounts grouped by kind, and the selected one's
// details beside them (below them on narrow screens). /accounts/:id selects an account, so links
// from Pulse, the Dashboard and the Assistant open it; without one, the first account is shown.
const props = defineProps<{ id?: string }>()

const { t } = useI18n()
const router = useRouter()
const accountsStore = useAccountsStore()
const cashflowStore = useCashflowStore()
const fxRatesStore = useFxRatesStore()
const valuationsStore = useValuationsStore()
const payeesStore = usePayeesStore()
useCategories()
if (!payeesStore.loaded) payeesStore.fetchAll()

// Mine / Household (#206): the list follows the switch; a shared account opens from a link in
// either scope.
const accounts = computed(() => accountsStore.visibleAccounts)
const initialLoading = computed(() => accountsStore.loading && accounts.value.length === 0)

// Each of your cash accounts' balance check, for the list's tags and the details' warning (another
// member's ledger stays theirs).
watch(
  () => cashAccounts(accountsStore.accounts).map((account) => account.id).join(','),
  () => cashAccounts(accountsStore.accounts).forEach((account) => cashflowStore.fetchReconciliation(account.id).catch(() => undefined)),
  { immediate: true },
)

const totalValue = computed(() =>
  accounts.value.reduce((sum, account) => sum + fxRatesStore.convert(valuationsStore.currentValue(account.id), account.currency), 0),
)
usePageTitle(
  () => (accounts.value.length ? t('accounts.kicker', { count: accounts.value.length, total: formatCurrency(totalValue.value) }, accounts.value.length) : t('router.accounts.kicker')),
  () => t('router.accounts.title'),
)

const accountForm = ref<InstanceType<typeof AccountFormModal> | null>(null)
usePageAction(() => t('accounts.addAccount'), () => accountForm.value?.openCreate())

// The selected account: the one in the URL, else the first in the list's order.
const selected = computed<Account | null>(() => {
  const asked = props.id ? accountsStore.find(Number(props.id)) : undefined
  return asked ?? groupAccounts(accounts.value)[0]?.accounts[0] ?? null
})
// A bad or deleted id in the URL falls back to the list.
watch(
  () => [props.id, accountsStore.allAccounts.length, accountsStore.loading] as const,
  ([id, , loading]) => {
    if (id && !loading && accountsStore.allAccounts.length && !accountsStore.find(Number(id))) {
      router.replace({ name: 'accounts' })
    }
  },
  { immediate: true },
)

const details = ref<HTMLElement | null>(null)
function select(account: Account) {
  router.replace({ name: 'account', params: { id: String(account.id) } })
  // On a narrow screen the details sit below the list: bring them into view.
  if (window.matchMedia('(max-width: 1000px)').matches) nextTick(() => details.value?.scrollIntoView({ block: 'start', behavior: 'smooth' }))
}
</script>

<template>
  <div class="flex flex-col gap-6">
    <AccountFormModal ref="accountForm" @created="select" />

    <PageLoadingSkeleton v-if="initialLoading" />

    <div v-else-if="accounts.length || selected" class="flex flex-wrap items-start gap-5">
      <AccountsList :accounts="accounts" :selected-id="selected?.id ?? null" @select="select" />
      <div ref="details" class="flex min-w-0 flex-[999_1_600px] scroll-mt-20">
        <AccountDetails v-if="selected" :key="selected.id" :account="selected" @edit="accountForm?.openEdit($event)" />
      </div>
    </div>

    <UEmpty v-else icon="i-lucide-wallet" :title="t('accounts.emptyTitle')" :description="t('accounts.emptyDescription')" class="neu-inset" />
  </div>
</template>
