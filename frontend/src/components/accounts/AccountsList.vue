<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { accountTypeLabel, liabilityTypeLabel, type Account } from '../../api/types'
import { accountTag, groupAccounts, holdingsGainRatio, staleDays, subLineExtra, valueSource, type AccountTag, type TagTone } from '../../lib/accounts'
import { isCashAccount } from '../../lib/cashflow'
import { formatCurrency, formatPercent } from '../../lib/format'
import { useAssetsStore } from '../../stores/assets'
import { useCashflowStore } from '../../stores/cashflow'
import { useCurrencyStore } from '../../stores/currency'
import { useFxRatesStore } from '../../stores/fxRates'
import { useLiabilitiesStore } from '../../stores/liabilities'
import { useValuationsStore } from '../../stores/valuations'
import OwnerBadge from '../OwnerBadge.vue'

// The accounts, grouped by kind as the artboard draws them: each row with its name, a sub-line, its
// value and a tag. The selected one is outlined; choosing one shows its details beside the list.
const props = defineProps<{ accounts: Account[]; selectedId: number | null }>()
const emit = defineEmits<{ select: [account: Account] }>()

const { t } = useI18n()
const assetsStore = useAssetsStore()
const cashflowStore = useCashflowStore()
const currencyStore = useCurrencyStore()
const fxRatesStore = useFxRatesStore()
const liabilitiesStore = useLiabilitiesStore()
const valuationsStore = useValuationsStore()

const TONE: Record<TagTone, string> = { muted: 'text-muted', warn: 'text-warning', up: 'text-primary', down: 'text-rust' }
const today = new Date().toISOString().slice(0, 10)

function tagText(tag: AccountTag): string {
  switch (tag.kind) {
    case 'ledger':
      return tag.checkBalance ? t('accounts.tagLedgerCheck') : t('accounts.tagLedger')
    case 'converted':
      return `≈ ${formatCurrency(tag.value, currencyStore.referenceCurrency)}`
    case 'linkedLoan':
      return t('accounts.tagLinkedLoan', { kind: liabilityTypeLabel(tag.loanType) })
    case 'stale':
      return t('accounts.tagStale', { count: tag.days }, tag.days)
    case 'performance':
      return formatPercent(tag.ratio)
  }
}

function row(account: Account) {
  const cash = isCashAccount(account.type)
  const assets = assetsStore.forAccount(account.id)
  const value = valuationsStore.currentValue(account.id)
  const foreign = account.currency !== currencyStore.referenceCurrency
  const extra = subLineExtra(account, currencyStore.referenceCurrency)
  const tag = accountTag({
    isCash: cash,
    balanceDiffers: cashflowStore.reconciliations[account.id]?.status === 'mismatch',
    convertedValue: foreign ? fxRatesStore.convert(value, account.currency) : null,
    linkedLoanType: liabilitiesStore.allLiabilities.find((loan) => loan.linked_account_id === account.id)?.type ?? null,
    staleDays: valueSource(cash, assets) === 'hand' ? staleDays(valuationsStore.latest(account.id)?.date ?? null, today) : null,
    performance: holdingsGainRatio(assets) ?? valuationsStore.changeOverDays(account.id, 30)?.ratio ?? null,
  })
  return {
    account,
    sub: extra ? `${accountTypeLabel(account.type)} · ${extra.kind === 'emergencyFund' ? t('accounts.emergencyFundLower') : extra.text}` : accountTypeLabel(account.type),
    value: formatCurrency(value, account.currency),
    tag: tag ? { text: tagText(tag), class: TONE[tag.tone] } : null,
  }
}

const groups = computed(() =>
  groupAccounts(props.accounts).map(({ group, accounts }) => ({ group, rows: accounts.map(row) })),
)
</script>

<template>
  <section :aria-label="t('accounts.listLabel')" class="neu-surface min-w-0 flex-[1_1_380px] bg-default pt-1 pb-4">
    <div v-for="{ group, rows } in groups" :key="group">
      <p class="px-5 pt-3.5 pb-1.5 text-xs font-bold tracking-[0.06em] text-muted uppercase">{{ t(`accounts.group_${group}`) }}</p>
      <button
        v-for="item in rows"
        :key="item.account.id"
        type="button"
        :aria-pressed="item.account.id === selectedId"
        class="flex min-h-15 w-full cursor-pointer items-center gap-3 border-l-[3px] px-5 py-2.5 text-left"
        :class="item.account.id === selectedId ? 'border-primary bg-accented' : 'border-transparent hover:bg-accented/50'"
        @click="emit('select', item.account)"
      >
        <span class="min-w-0 flex-1">
          <span class="block truncate text-[15px] font-bold">{{ item.account.name }}</span>
          <span class="block truncate text-[13px] text-muted">{{ item.sub }}</span>
          <OwnerBadge v-if="item.account.owner" :item="item.account" class="mt-1" />
        </span>
        <span class="flex-none text-right">
          <span class="block text-[15px] font-extrabold whitespace-nowrap">{{ item.value }}</span>
          <span v-if="item.tag" class="block text-xs font-bold whitespace-nowrap" :class="item.tag.class">{{ item.tag.text }}</span>
        </span>
      </button>
    </div>
  </section>
</template>
