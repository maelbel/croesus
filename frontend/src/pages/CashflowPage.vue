<script setup lang="ts">
import { onMounted } from 'vue'
import { useI18n } from 'vue-i18n'
import { useAccountsStore } from '../stores/accounts'
import { useCashflowStore } from '../stores/cashflow'
import { usePayeesStore } from '../stores/payees'
import { useCategories } from '../composables/useCategories'
import { useCashAccounts } from '../composables/useCashAccounts'
import CashflowTabs from '../components/cashflow/CashflowTabs.vue'

// Cash flow's frame: the section links, and the open section (its own route, see router/index.ts).
// What several sections share (categories and rules, payees, imports) loads once here.
const { t } = useI18n()
const accountsStore = useAccountsStore()
const cashflowStore = useCashflowStore()
const payeesStore = usePayeesStore()
const accounts = useCashAccounts()
useCategories({ withRules: true })
if (!payeesStore.loaded) payeesStore.fetchAll()
onMounted(() => cashflowStore.fetchImports())
</script>

<template>
  <div class="flex flex-col gap-6">
    <UEmpty
      v-if="accounts.length === 0 && !accountsStore.loading"
      icon="i-lucide-wallet"
      :title="t('cashflow.noCashAccountsTitle')"
      :description="t('cashflow.noCashAccountsDescription')"
      :actions="[{ label: t('cashflow.goToAccounts'), to: '/accounts', color: 'neutral', variant: 'outline' }]"
      class="neu-inset"
    />
    <template v-else>
      <CashflowTabs />
      <RouterView />
    </template>
  </div>
</template>
