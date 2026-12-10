<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import type { Account, AccountContributions } from '../../api/types'
import { contributionItems, contributionSplit, holdingsSummary, peaCeiling } from '../../lib/accounts'
import { cashflowTab } from '../../lib/cashflowTabs'
import { formatCurrency, formatDate, formatDayMonth, formatPercent, formatShare, formatSignedCurrency, formatTime } from '../../lib/format'
import { useAccountsStore } from '../../stores/accounts'
import { useAssetsStore } from '../../stores/assets'
import { useCashflowStore } from '../../stores/cashflow'
import { useOperationImportStore } from '../../stores/operationImport'
import { useValuationsStore } from '../../stores/valuations'
import AccountIncomeCosts from './AccountIncomeCosts.vue'

// An investment account's details, as the artboard draws them for a PEA: what was paid in against
// what the market added, the PEA's contribution ceiling, the latest contributions, its income and
// costs, and the holdings' prices. Contributions are the transfers marked in Cash flow (by hand or by
// a rule) until the account's broker history starts, then that history's deposits and withdrawals.
const props = defineProps<{ account: Account }>()

const { t } = useI18n()
const accountsStore = useAccountsStore()
const assetsStore = useAssetsStore()
const cashflowStore = useCashflowStore()
const valuationsStore = useValuationsStore()
const operationsStore = useOperationImportStore()

const contributions = ref<AccountContributions | null>(null)
let request = 0
watch(
  // Linked transfers change with the ledger; deposits and withdrawals with the broker history.
  () => [props.account.id, cashflowStore.transactions, operationsStore.history[props.account.id]] as const,
  async ([id]) => {
    const mine = ++request
    const result = await cashflowStore.fetchContributions(id).catch(() => null)
    if (mine === request) contributions.value = result
  },
  { immediate: true },
)

const money = (value: number | string) => formatCurrency(value, props.account.currency)
const value = computed(() => valuationsStore.currentValue(props.account.id))
const contributed = computed(() => Number(contributions.value?.total ?? 0))
const split = computed(() => (contributed.value > 0 ? contributionSplit(value.value, contributed.value) : null))
// The ceiling counts deposits only: a withdrawal doesn't free up room under it.
const ceiling = computed(() =>
  props.account.type === 'pea' && contributions.value ? peaCeiling(Number(contributions.value.deposited), props.account.opened_at) : null,
)

const accountName = (id: number) => accountsStore.accounts.find((a) => a.id === id)?.name ?? '—'
const LATEST = 3
const counted = computed(() => (contributions.value ? contributionItems(contributions.value) : { items: [], skippedTransfers: 0 }))
const latest = computed(() =>
  counted.value.items.slice(0, LATEST).map((item) => ({
    id: item.key,
    from:
      item.kind === 'transfer'
        ? t('accounts.transferFrom', { name: accountName(item.fromAccountId ?? 0) })
        : t(item.kind === 'deposit' ? 'accounts.brokerDeposit' : 'accounts.brokerWithdrawal'),
    date: formatDayMonth(item.date),
    amount: formatSignedCurrency(item.amount, props.account.currency),
  })),
)
/** "From Compte courant" when every counted contribution is a transfer from the same account. */
const source = computed(() => {
  const ids = new Set(counted.value.items.map((item) => item.fromAccountId))
  return ids.size === 1 && !ids.has(null) ? ([...ids][0] as number) : null
})

const holdings = computed(() => {
  const assets = assetsStore.forAccount(props.account.id)
  if (!assets.length) return null
  const summary = holdingsSummary(assets)
  const sources = summary.sources.map((name) => t(`accounts.priceSource_${name}`)).join(` ${t('accounts.and')} `)
  const time = summary.refreshedAt ? formatTime(summary.refreshedAt) : null
  const count = t('accounts.holdingsCount', { count: summary.count }, summary.count)
  const filePriced = summary.filePriced ? t('accounts.holdingsFilePriced', { count: summary.filePriced }, summary.filePriced) : null
  if (!sources) return [count, filePriced ?? t('accounts.holdingsUnpriced')].join(' · ')
  const live = time ? t('accounts.holdingsPriced', { sources, time }) : t('accounts.holdingsPricedNoTime', { sources })
  return [count, live, filePriced].filter(Boolean).join(' · ')
})
</script>

<template>
  <div class="flex flex-col gap-[22px]">
    <section v-if="split" aria-labelledby="account-performance-title">
      <h3 id="account-performance-title" class="mb-2.5 text-[15px] font-extrabold">{{ t('accounts.performanceTitle') }}</h3>
      <div
        role="img"
        :aria-label="t('accounts.performanceAria', { contributed: money(split.contributed), effect: formatSignedCurrency(split.marketEffect, account.currency), value: money(value) })"
        class="flex h-3.5 overflow-hidden rounded-full bg-accented"
      >
        <div class="bg-(--app-chart-muted)" :style="{ width: `${split.contributedShare * 100}%` }" />
        <div class="bg-primary" :style="{ width: `${split.gainShare * 100}%` }" />
      </div>
      <div class="mt-2.5 flex flex-wrap gap-5 text-sm">
        <span><span class="text-muted">{{ t('accounts.contributed') }}</span> <strong>{{ money(split.contributed) }}</strong></span>
        <span>
          <span class="text-muted">{{ t('accounts.marketEffect') }}</span>
          <strong :class="split.marketEffect >= 0 ? 'text-primary' : 'text-rust'">
            {{ formatSignedCurrency(split.marketEffect, account.currency) }}<template v-if="split.ratio !== null"> ({{ formatPercent(split.ratio) }})</template>
          </strong>
        </span>
      </div>
    </section>

    <section v-if="ceiling" aria-labelledby="account-ceiling-title">
      <div class="mb-2 flex flex-wrap justify-between gap-3 text-sm">
        <h3 id="account-ceiling-title" class="text-[15px] font-extrabold">{{ t('accounts.ceilingTitle') }}</h3>
        <span class="text-muted">
          {{ t('accounts.ceilingUsed', { contributed: formatCurrency(Math.round(ceiling.contributed), account.currency), ceiling: formatCurrency(ceiling.ceiling, account.currency), share: formatShare(ceiling.ratio) }) }}
        </span>
      </div>
      <div class="h-2 overflow-hidden rounded-full bg-accented"><div class="h-2 bg-primary" :style="{ width: `${ceiling.ratio * 100}%` }" /></div>
      <p class="mt-2 text-[13px] text-muted">
        {{ t('accounts.ceilingNote') }}
        <template v-if="account.opened_at && ceiling.fiveYears">
          {{ t('accounts.openedFiveYears', { opened: formatDate(account.opened_at), fiveYears: formatDate(ceiling.fiveYears) }) }}
        </template>
      </p>
    </section>

    <section v-if="latest.length" aria-labelledby="account-contributions-title">
      <div class="mb-1.5 flex items-baseline justify-between gap-3">
        <h3 id="account-contributions-title" class="text-[15px] font-extrabold">{{ t('accounts.latestContributions') }}</h3>
        <RouterLink v-if="source !== null" :to="cashflowTab('transactions', { account: String(source) })" class="text-[13px] font-bold text-primary no-underline">
          {{ t('accounts.fromAccount', { name: accountName(source) }) }}
        </RouterLink>
      </div>
      <div v-for="item in latest" :key="item.id" class="flex justify-between gap-3 border-t border-default py-2.5 text-sm">
        <span><strong>{{ item.from }}</strong> <span class="text-muted">· {{ item.date }}</span></span>
        <span class="font-extrabold whitespace-nowrap">{{ item.amount }}</span>
      </div>
      <p v-if="counted.skippedTransfers && contributions?.ledger_start" class="mt-1 text-[13px] text-muted">
        {{ t('accounts.transfersInHistory', { count: counted.skippedTransfers, date: formatDate(contributions.ledger_start) }, counted.skippedTransfers) }}
      </p>
    </section>

    <AccountIncomeCosts :account="account" />

    <p v-if="holdings" class="neu-inset px-3.5 py-3 text-sm text-toned">{{ holdings }}</p>
  </div>
</template>
