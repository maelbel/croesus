<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import type { PayeeDetail } from '../api/types'
import { usePayeesStore } from '../stores/payees'
import { useCashflowStore } from '../stores/cashflow'
import { useAccountsStore } from '../stores/accounts'
import { useCategoriesStore } from '../stores/categories'
import { useRecurringStore } from '../stores/recurring'
import { useLiabilitiesStore } from '../stores/liabilities'
import { useCategories } from '../composables/useCategories'
import { usePageTitle } from '../composables/usePageTitle'
import { cashAccounts } from '../lib/cashflow'
import { categoryPath } from '../lib/categories'
import { deltaColorClass, formatCurrency, formatDate } from '../lib/format'
import TransactionsTable from '../components/cashflow/TransactionsTable.vue'
import RecurringList from '../components/cashflow/RecurringList.vue'
import PageLoadingSkeleton from '../components/PageLoadingSkeleton.vue'
import { cashflowTab } from '../lib/cashflowTabs'

// One payee: what it adds up to, month by month, its usual category, its recurring payments, what
// its transactions are linked to (loans repaid, accounts paid into) and its transactions.
const props = defineProps<{ id: string }>()

const { t, te } = useI18n()
const router = useRouter()
const payeesStore = usePayeesStore()
const cashflowStore = useCashflowStore()
const accountsStore = useAccountsStore()
const categoriesStore: ReturnType<typeof useCategoriesStore> = useCategories()

const detail = ref<PayeeDetail | null>(null)
const accounts = computed(() => cashAccounts(accountsStore.accounts))
const topCategory = computed(() => {
  const category = detail.value?.top_category_id != null ? categoriesStore.byId.get(detail.value.top_category_id) : undefined
  return category ? categoryPath(category, categoriesStore.byId, t, te) : null
})
const recurringStore = useRecurringStore()
const liabilitiesStore = useLiabilitiesStore()
const recurring = computed(() => recurringStore.items.filter((item) => item.payee_id === detail.value?.id))
const linked = computed(() => [
  ...(detail.value?.repaid_liability_ids ?? []).flatMap((id) => {
    const liability = liabilitiesStore.liabilities.find((l) => l.id === id)
    return liability ? [{ key: `liability:${id}`, label: t('payees.repays', { name: liability.name }), to: { name: 'liability', params: { id } } }] : []
  }),
  ...(detail.value?.contribution_account_ids ?? []).flatMap((id) => {
    const account = accountsStore.accounts.find((a) => a.id === id)
    return account ? [{ key: `account:${id}`, label: t('payees.paysInto', { name: account.name }), to: { name: 'account', params: { id } } }] : []
  }),
])
const maxMonth = computed(() => Math.max(1, ...(detail.value?.monthly ?? []).map((m) => Math.abs(Number(m.total)))))

usePageTitle(() => t('payees.kicker'), () => detail.value?.name ?? '')

watch(
  () => props.id,
  async (id) => {
    detail.value = null
    try {
      detail.value = await payeesStore.fetchDetail(Number(id))
    } catch {
      router.replace(cashflowTab('payees'))
      return
    }
    if (!payeesStore.loaded) payeesStore.fetchAll()
    if (!recurringStore.loaded) recurringStore.fetchAll()
    cashflowStore.fetchTransactions({ payee_id: Number(id) })
  },
  { immediate: true },
)
</script>

<template>
  <div v-if="detail" class="flex flex-col gap-8">
    <RouterLink to="/cashflow" class="inline-flex w-fit items-center gap-1 text-sm text-muted hover:text-toned">
      <UIcon name="i-lucide-chevron-left" class="size-3.5" />
      {{ t('payees.back') }}
    </RouterLink>

    <section class="neu-surface flex flex-col gap-4 p-5">
      <div class="flex flex-wrap items-baseline gap-x-6 gap-y-2">
        <span class="font-heading text-[40px] leading-none font-extrabold" :class="deltaColorClass(Number(detail.total))">
          {{ formatCurrency(detail.total) }}
        </span>
        <span class="text-sm text-muted">
          {{ t('payees.summary', { count: detail.transaction_count, last: detail.last_date ? formatDate(detail.last_date) : '—' }, detail.transaction_count) }}
        </span>
        <span v-if="topCategory" class="text-sm text-muted">{{ t('payees.usually', { category: topCategory }) }}</span>
      </div>
      <div v-if="linked.length" class="flex flex-wrap gap-2">
        <UButton v-for="link in linked" :key="link.key" :to="link.to" size="sm" color="neutral" variant="soft" icon="i-lucide-link">
          {{ link.label }}
        </UButton>
      </div>
      <ul v-if="detail.monthly.length" class="flex flex-col gap-1.5">
        <li v-for="month in detail.monthly" :key="month.month" class="flex items-center gap-3 text-sm">
          <span class="w-20 flex-none text-muted">{{ month.month }}</span>
          <span class="stripe-track flex-1">
            <span class="stripe-fill" :style="{ width: `${(Math.abs(Number(month.total)) / maxMonth) * 100}%` }" />
          </span>
          <span class="w-28 flex-none text-right font-semibold" :class="deltaColorClass(Number(month.total))">{{ formatCurrency(month.total) }}</span>
        </li>
      </ul>
    </section>

    <RecurringList v-if="recurring.length" :items="recurring" :accounts="accountsStore.accounts" show-account />

    <TransactionsTable
      v-if="cashflowStore.query.payee_id === detail.id && cashflowStore.transactions.length"
      :transactions="cashflowStore.transactions"
      :accounts="accounts"
      show-account
      :actions="false"
      @categorize="(transaction, categoryId) => cashflowStore.categorize([transaction.id], categoryId)"
    />
  </div>

  <PageLoadingSkeleton v-else />
</template>
