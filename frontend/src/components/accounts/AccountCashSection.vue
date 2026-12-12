<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useToast } from '@nuxt/ui/composables'
import type { Account, Transaction } from '../../api/types'
import { useAccountActivity } from '../../composables/useAccountActivity'
import { useRhythmLabel } from '../../composables/useScheduleLabel'
import { cashFigures, startingBalancePrompt, type CashFigure } from '../../lib/accounts'
import { categoryName } from '../../lib/categories'
import { cashflowTab } from '../../lib/cashflowTabs'
import { errorMessage } from '../../lib/errors'
import { importPage } from '../../lib/importHub'
import { formatCurrency, formatDate, formatDayMonth, formatMonth, formatSignedCurrency } from '../../lib/format'
import { addMonths } from '../../lib/cashflow'
import { useCashflowStore } from '../../stores/cashflow'
import { useCategoriesStore } from '../../stores/categories'
import { usePayeesStore } from '../../stores/payees'
import { useRecurringStore } from '../../stores/recurring'
import { useValuationsStore } from '../../stores/valuations'

// A cash account's details, as the artboard draws them: the bank's balance when it differs from
// the ledger, three figures for the month, the latest transactions and the recurring payments.
const props = defineProps<{ account: Account }>()
const emit = defineEmits<{
  /** No starting balance and none in the bank file: open the valuation form for one. */
  addStartingBalance: []
}>()

const { t, te } = useI18n()
const toast = useToast()
const cashflowStore = useCashflowStore()
const categoriesStore = useCategoriesStore()
const payeesStore = usePayeesStore()
const recurringStore = useRecurringStore()
const valuationsStore = useValuationsStore()
const rhythm = useRhythmLabel()

const accountId = computed(() => props.account.id)
const activity = useAccountActivity(accountId)
const money = (value: number | string) => formatCurrency(value, props.account.currency)

// --- The bank's balance ---

const reconciliation = computed(() => cashflowStore.reconciliations[props.account.id] ?? null)
const balanceWarning = computed(() => {
  const r = reconciliation.value
  if (r?.status !== 'mismatch' || r.difference === null || r.file_balance === null) return null
  const difference = Number(r.difference)
  return t(difference > 0 ? 'accounts.ledgerShort' : 'accounts.ledgerOver', { bank: money(r.file_balance), difference: money(Math.abs(difference)) })
})
const startingBalance = computed(() => startingBalancePrompt(reconciliation.value, activity.latest.value.length > 0))
const startingBalanceOffer = computed(() => (startingBalance.value === 'fileBalance' ? reconciliation.value : null))
const savingStart = ref(false)
async function useFileBalance() {
  const r = startingBalanceOffer.value
  if (!r?.file_balance || !r.file_balance_date) return
  savingStart.value = true
  try {
    await valuationsStore.create({ account_id: props.account.id, date: r.file_balance_date, value: r.file_balance, note: null })
    await cashflowStore.refreshAfterLedgerChange(props.account.id)
    await activity.reload()
  } catch (error) {
    toast.add({ title: t('entities.valuation.saveError'), description: errorMessage(error), color: 'rust' })
  } finally {
    savingStart.value = false
  }
}

// --- Figures ---

const figures = computed(() => {
  const thisMonth = activity.thisMonth.value
  if (!thisMonth) return []
  const lowest = activity.upcoming.value?.lowest
  const list = cashFigures({
    thisMonth,
    lastMonth: activity.lastMonth.value,
    lowest: lowest ? { balance: Number(lowest.balance), date: lowest.date } : null,
  })
  return list.map((figure) => figureView(figure))
})

function figureView(figure: CashFigure) {
  const month = formatMonth(activity.month)
  switch (figure.key) {
    case 'spent':
      return { label: t('accounts.figureSpent', { month }), value: formatSignedCurrency(-figure.value, props.account.currency), tone: '' }
    case 'moved':
      return { label: t('accounts.figureMoved'), value: money(figure.value), tone: 'text-subtle' }
    case 'received':
      return { label: t('accounts.figureReceived', { month }), value: formatSignedCurrency(figure.value, props.account.currency), tone: figure.value > 0 ? 'text-primary' : '' }
    case 'lowest':
      return { label: t('accounts.figureLowest'), value: money(figure.value), tone: figure.value < 0 ? 'text-rust' : '' }
    case 'kept':
      return {
        label: t('accounts.figureKept', { month: formatMonth(addMonths(activity.month, -1)) }),
        value: formatSignedCurrency(figure.value, props.account.currency),
        tone: figure.value < 0 ? 'text-rust' : '',
      }
  }
}

// --- Latest transactions and recurring payments ---

function describe(transaction: Transaction) {
  const payee = transaction.payee_id !== null ? payeesStore.byId.get(transaction.payee_id)?.name : undefined
  let kind: string
  if (transaction.transfer_with !== null) kind = t('transfers.badge')
  else if (transaction.contribution_to !== null) kind = t('allocations.contributionBadge')
  else if (transaction.repayment_of !== null) kind = t('allocations.repaymentBadge')
  else {
    const category = transaction.category_id !== null ? categoriesStore.byId.get(transaction.category_id) : undefined
    kind = category ? categoryName(category, t, te) : t('categories.none')
  }
  const amount = Number(transaction.amount)
  const move = transaction.transfer_with !== null || transaction.contribution_to !== null
  return {
    id: transaction.id,
    payee: payee ?? transaction.label_clean,
    detail: `${formatDayMonth(transaction.date)} · ${kind}`,
    amount: formatSignedCurrency(amount, props.account.currency),
    tone: move ? 'text-subtle' : amount > 0 ? 'text-primary' : '',
  }
}
const latest = computed(() => activity.latest.value.map(describe))

const RECURRING_SHOWN = 3
const recurring = computed(() =>
  recurringStore.items
    .filter((item) => item.account_id === props.account.id && item.status === 'confirmed')
    .sort((a, b) => a.next_date.localeCompare(b.next_date))
    .slice(0, RECURRING_SHOWN)
    .map((item) => ({
      id: item.id,
      payee: item.payee_name,
      when: rhythm(item),
      amount: formatSignedCurrency(Number(item.amount), props.account.currency),
      tone: item.kind === 'income' ? 'text-primary' : '',
    })),
)
if (!recurringStore.loaded) recurringStore.fetchAll().catch(() => undefined)
</script>

<template>
  <div class="flex flex-col gap-[22px]">
    <div v-if="balanceWarning" class="flex flex-wrap items-center gap-3 rounded-[14px] border border-warning/45 bg-warning/7 px-4 py-3.5 text-sm">
      <span class="flex-[1_1_260px] font-bold text-warning">{{ balanceWarning }}</span>
      <RouterLink :to="importPage({ account: account.id, kind: 'bank' })" class="font-bold text-warning no-underline">{{ t('accounts.review') }}</RouterLink>
    </div>
    <div v-else-if="startingBalanceOffer" class="neu-inset flex flex-wrap items-center gap-3 px-4 py-3.5 text-sm">
      <span class="flex-[1_1_260px]">
        {{ t('accounts.noStartingBalance', { amount: money(startingBalanceOffer.file_balance ?? 0), date: formatDate(startingBalanceOffer.file_balance_date ?? '') }) }}
      </span>
      <UButton size="sm" variant="outline" color="neutral" class="min-h-11 rounded-full px-4 font-bold" :loading="savingStart" @click="useFileBalance">
        {{ t('cashflow.useFileBalance') }}
      </UButton>
    </div>
    <div v-else-if="startingBalance === 'ask'" class="flex flex-wrap items-center gap-3 rounded-[14px] border border-warning/45 bg-warning/7 px-4 py-3.5 text-sm">
      <span class="flex-[1_1_260px]">
        <strong class="text-warning">{{ t('accounts.needsStartingBalanceTitle') }}</strong>
        {{ t('accounts.needsStartingBalance') }}
      </span>
      <UButton size="sm" color="warning" class="min-h-11 rounded-full px-4 font-bold" @click="emit('addStartingBalance')">
        {{ t('accounts.addStartingBalance') }}
      </UButton>
    </div>

    <div v-if="figures.length" class="grid grid-cols-[repeat(auto-fit,minmax(160px,1fr))] gap-3">
      <div v-for="figure in figures" :key="figure.label" class="neu-inset px-4 py-3.5">
        <p class="text-xs text-muted">{{ figure.label }}</p>
        <p class="mt-0.5 text-lg font-extrabold" :class="figure.tone">{{ figure.value }}</p>
      </div>
    </div>

    <section aria-labelledby="account-latest-title">
      <div class="mb-1.5 flex items-baseline justify-between gap-3">
        <h3 id="account-latest-title" class="text-[15px] font-extrabold">{{ t('accounts.latestTitle') }}</h3>
        <RouterLink :to="cashflowTab('transactions', { account: String(account.id) })" class="text-[13px] font-bold text-primary no-underline">
          {{ t('accounts.openInCashflow') }}
        </RouterLink>
      </div>
      <div v-for="item in latest" :key="item.id" class="flex justify-between gap-3 border-t border-default py-2.5 text-sm">
        <span class="min-w-0"><strong>{{ item.payee }}</strong> <span class="text-muted">· {{ item.detail }}</span></span>
        <span class="flex-none font-extrabold whitespace-nowrap" :class="item.tone">{{ item.amount }}</span>
      </div>
      <p v-if="!latest.length" class="border-t border-default py-2.5 text-sm text-muted">{{ t('accounts.noTransactions') }}</p>
    </section>

    <section v-if="recurring.length" aria-labelledby="account-recurring-title">
      <div class="mb-1.5 flex items-baseline justify-between gap-3">
        <h3 id="account-recurring-title" class="text-[15px] font-extrabold">{{ t('accounts.recurringTitle') }}</h3>
        <RouterLink :to="cashflowTab('upcoming')" class="text-[13px] font-bold text-primary no-underline">{{ t('upcoming.tab') }}</RouterLink>
      </div>
      <div v-for="item in recurring" :key="item.id" class="flex justify-between gap-3 border-t border-default py-2.5 text-sm">
        <span class="min-w-0"><strong>{{ item.payee }}</strong> <span class="text-muted">· {{ item.when }}</span></span>
        <span class="flex-none font-extrabold whitespace-nowrap" :class="item.tone">{{ item.amount }}</span>
      </div>
    </section>
  </div>
</template>
