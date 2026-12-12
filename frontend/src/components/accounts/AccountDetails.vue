<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import { accountTypeLabel, type Account } from '../../api/types'
import { accountGroup, monthsCovered, staleDays, subLineExtra, valueSource } from '../../lib/accounts'
import { isCashAccount } from '../../lib/cashflow'
import { canImportBrokerFiles } from '../../lib/positionImport'
import { importKindsFor, importPage } from '../../lib/importHub'
import { formatCurrency, formatDate, formatShare } from '../../lib/format'
import { canChange } from '../../lib/sharing'
import { useDeleteAction } from '../../composables/useDeleteAction'
import { useAccountsStore } from '../../stores/accounts'
import { useAssetsStore } from '../../stores/assets'
import { useCashflowStatsStore } from '../../stores/cashflowStats'
import { useCurrencyStore } from '../../stores/currency'
import { useImportHubStore } from '../../stores/importHub'
import { useLiabilitiesStore } from '../../stores/liabilities'
import { useValuationsStore } from '../../stores/valuations'
import EllipsisMenu from '../EllipsisMenu.vue'
import OwnerBadge from '../OwnerBadge.vue'
import AccountCashSection from './AccountCashSection.vue'
import AccountHoldings from './AccountHoldings.vue'
import AccountInvestmentSection from './AccountInvestmentSection.vue'
import AccountOperations from './AccountOperations.vue'
import AccountSavingsCeiling from './AccountSavingsCeiling.vue'
import AccountValuations from './AccountValuations.vue'

// The selected account's details, beside the list, as the artboard draws them: its kind, name,
// value and where the value comes from, then what matters for that kind of account. Editing,
// importing and deleting sit in the menu; holdings and the valuation history at the end.
const props = defineProps<{ account: Account }>()
const emit = defineEmits<{ edit: [account: Account] }>()

const { t } = useI18n()
const router = useRouter()
const accountsStore = useAccountsStore()
const assetsStore = useAssetsStore()
const statsStore = useCashflowStatsStore()
const currencyStore = useCurrencyStore()
const valuationsStore = useValuationsStore()
const liabilitiesStore = useLiabilitiesStore()
statsStore.ensureMonthly().catch(() => undefined)

// Another member's shared account (#206): read, never changed. Its ledger, contributions, ceiling
// and emergency fund are that member's own, so those sections stay theirs.
const editable = computed(() => canChange(props.account))
const isCash = computed(() => isCashAccount(props.account.type))
// Import a file into this account (the Import page, with the account chosen, and its kind when it
// takes only one).
const importHub = useImportHubStore()
const importKinds = computed(() => importKindsFor(props.account, importHub.cashflowVisible))
const onlyKind = computed(() => (importKinds.value.length === 1 ? importKinds.value[0] : undefined))
const isInvestment = computed(() => accountGroup(props.account.type) === 'investments')
const assets = computed(() => assetsStore.forAccount(props.account.id))
const value = computed(() => valuationsStore.currentValue(props.account.id))
const source = computed(() => valueSource(isCash.value, assets.value))

const subLine = computed(() => {
  const extra = subLineExtra(props.account, currencyStore.referenceCurrency)
  const kind = accountTypeLabel(props.account.type)
  if (!extra) return kind
  return `${kind} · ${extra.kind === 'emergencyFund' ? t('accounts.emergencyFundLower') : extra.text}`
})

const today = () => new Date().toISOString().slice(0, 10)
const lastValuation = computed(() => valuationsStore.latest(props.account.id))
const stale = computed(() => (source.value === 'hand' ? staleDays(lastValuation.value?.date ?? null, today()) : null))

const emergency = computed(() => {
  if (!props.account.is_emergency_fund || !editable.value) return null
  const months = monthsCovered(value.value, Number(statsStore.monthly?.average_spending ?? 0) || null)
  const target = Number(props.account.emergency_fund_target ?? 0)
  return {
    months,
    target: target > 0 ? { amount: target, ratio: Math.min(1, value.value / target) } : null,
  }
})

// Loans that paid for what this account holds (a mortgage on the flat): named under its note.
const loans = computed(() => liabilitiesStore.allLiabilities.filter((loan) => loan.linked_account_id === props.account.id))

const valuations = ref<InstanceType<typeof AccountValuations> | null>(null)

const remove = useDeleteAction('account')
const menu = computed(() => [
  { label: t('accounts.editDetails'), icon: 'i-lucide-pencil', onSelect: () => emit('edit', props.account) },
  ...(importKinds.value.length
    ? [{ label: t('cashflow.importAction'), icon: 'i-lucide-file-up', onSelect: () => router.push(importPage({ account: props.account.id, kind: onlyKind.value })) }]
    : []),
  {
    label: t('accountDetail.deleteAccount'),
    icon: 'i-lucide-trash-2',
    color: 'rust' as const,
    onSelect: () =>
      remove(t('accounts.deleteConfirm', { name: props.account.name }), async () => {
        await accountsStore.remove(props.account.id)
        router.replace({ name: 'accounts' })
      }),
  },
])
</script>

<template>
  <section
    :aria-label="t('accounts.detailsLabel')"
    class="neu-surface flex w-full min-w-0 flex-col gap-[22px] bg-default p-6"
  >
    <div class="flex flex-wrap items-start justify-between gap-3">
      <div class="min-w-0">
        <p class="flex flex-wrap items-center gap-2 text-[13px] text-muted">
          {{ subLine }}
          <OwnerBadge :item="account" />
        </p>
        <h2 class="mt-0.5 text-[26px] font-extrabold break-words">{{ account.name }}</h2>
        <p class="mt-1.5 text-[34px] leading-[1.1] font-extrabold">{{ formatCurrency(value, account.currency) }}</p>
      </div>
      <div class="flex items-center gap-1.5">
        <span class="rounded-full bg-accented px-3 py-1.5 text-[13px] font-bold text-toned">{{ t(`accounts.source_${source}`) }}</span>
        <EllipsisMenu v-if="editable" :items="menu" size="sm" />
      </div>
    </div>

    <AccountCashSection v-if="isCash && editable" :key="`cash-${account.id}`" :account="account" @add-starting-balance="valuations?.addValuation()" />
    <AccountInvestmentSection v-else-if="isInvestment && editable" :key="`investment-${account.id}`" :account="account" />
    <AccountSavingsCeiling v-if="editable && account.type === 'regulated_savings' && account.savings_kind" :key="`ceiling-${account.id}`" :account="account" />

    <div v-if="account.notes || emergency || stale !== null || loans.length" class="flex flex-col gap-4">
      <p v-if="account.notes" class="text-[15px] whitespace-pre-line text-toned">{{ account.notes }}</p>
      <i18n-t v-for="loan in loans" :key="loan.id" keypath="accounts.linkedLoan" tag="p" class="text-[15px] text-toned">
        <template #loan>
          <RouterLink :to="{ name: 'liability', params: { id: String(loan.id) } }" class="font-bold text-primary no-underline">{{ loan.name }}</RouterLink>
        </template>
        <template #left>{{ formatCurrency(loan.remaining_amount, loan.currency) }}</template>
      </i18n-t>
      <p v-if="emergency" class="text-[15px] text-toned">
        <template v-if="emergency.months !== null">{{ t('accounts.coversMonths', { months: emergency.months }) }}</template>
        <template v-if="emergency.target">
          {{ t('accounts.emergencyTarget', { target: formatCurrency(emergency.target.amount, account.currency), share: formatShare(emergency.target.ratio) }) }}
        </template>
      </p>
      <div v-if="stale !== null && lastValuation" class="neu-inset flex flex-wrap items-center gap-3 px-4 py-3.5 text-sm">
        <span class="flex-[1_1_240px]">{{ t('accounts.lastValuation', { date: formatDate(lastValuation.date) }) }}</span>
        <UButton v-if="editable" class="min-h-11 rounded-full px-4 text-[13px] font-extrabold" @click="valuations?.addValuation()">
          {{ t('accounts.addValuation') }}
        </UButton>
      </div>
    </div>

    <AccountHoldings v-if="isInvestment || assets.length" :account="account" />
    <AccountOperations v-if="canImportBrokerFiles(account)" :account="account" />
    <AccountValuations ref="valuations" :account="account" :has-holdings="assets.length > 0" />
  </section>
</template>
