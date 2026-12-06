<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useToast } from '@nuxt/ui/composables'
import type { Liability, LiabilityBalance, LinkedTransactions, Transaction } from '../api/types'
import { useCashflowStore } from '../stores/cashflow'
import { useLiabilitiesStore } from '../stores/liabilities'
import { useAccountsStore } from '../stores/accounts'
import { useDeleteAction } from '../composables/useDeleteAction'
import { errorMessage } from '../lib/errors'
import { formatCurrency, formatDate } from '../lib/format'
import { buildLineChart } from '../lib/svgChart'

// A loan's repayments and balance over time. Balances typed by hand are never changed; each
// repayment after the latest of them lowers the balance by its principal (the payment minus a
// month's interest), shown as derived entries.
const props = defineProps<{ liability: Liability }>()

const { t } = useI18n()
const toast = useToast()
const cashflowStore = useCashflowStore()
const liabilitiesStore = useLiabilitiesStore()
const accountsStore = useAccountsStore()
const removeBalance = useDeleteAction('balance')

const balances = ref<LiabilityBalance[]>([])
const repayments = ref<LinkedTransactions | null>(null)
const suggestions = ref<Transaction[]>([])
const newDate = ref(new Date().toISOString().slice(0, 10))
const newAmount = ref('')
const busy = ref(false)

const accountName = (id: number) => accountsStore.accounts.find((a) => a.id === id)?.name ?? '—'
const money = (value: string | number) => formatCurrency(value, props.liability.currency)
const manualCount = computed(() => balances.value.filter((b) => !b.derived).length)

// The payoff curve: the balance after each entry, oldest first.
const CURVE_W = 600
const CURVE_H = 120
const chronological = computed(() => [...balances.value].sort((a, b) => a.date.localeCompare(b.date)))
const curve = computed(() =>
  buildLineChart(
    chronological.value.map((b) => Number(b.amount)),
    { width: CURVE_W, top: 6, base: CURVE_H - 2, padX: 2 },
  ),
)
const curveLabel = computed(() => {
  const [first, last] = [chronological.value[0], chronological.value.at(-1)]
  return first && last
    ? t('loan.curveAriaLabel', { from: money(first.amount), fromDate: formatDate(first.date), to: money(last.amount), toDate: formatDate(last.date) })
    : ''
})

async function load() {
  const id = props.liability.id
  ;[balances.value, repayments.value, suggestions.value] = await Promise.all([
    liabilitiesStore.fetchBalances(id),
    cashflowStore.fetchRepayments(id),
    cashflowStore.fetchRepaymentSuggestions(id),
  ])
}

watch(() => [props.liability.id, props.liability.remaining_amount], load, { immediate: true })

async function run(action: () => Promise<unknown>) {
  busy.value = true
  try {
    await action()
    await load()
  } catch (error) {
    toast.add({ title: t('loan.saveFailed'), description: errorMessage(error), color: 'rust' })
  } finally {
    busy.value = false
  }
}

function addBalance() {
  if (!newAmount.value) return
  const [date, amount] = [newDate.value, newAmount.value]
  newAmount.value = ''
  return run(() => liabilitiesStore.addBalance(props.liability.id, date, amount))
}

function deleteBalance(balance: LiabilityBalance) {
  return removeBalance(t('loan.deleteBalanceConfirm', { date: formatDate(balance.date) }), () =>
    run(() => liabilitiesStore.deleteBalance(props.liability.id, balance.id)),
  )
}
</script>

<template>
  <section class="flex flex-col gap-4">
    <span class="text-xs tracking-wide text-muted uppercase">{{ t('loan.repaymentsHeading') }}</span>

    <div v-if="suggestions.length" class="neu-inset flex flex-col gap-2 p-4">
      <span class="text-sm font-semibold">{{ t('loan.suggestionsTitle', { payment: money(liability.monthly_payment ?? 0) }) }}</span>
      <div v-for="suggestion in suggestions" :key="suggestion.id" class="flex items-center gap-3 text-sm">
        <span class="w-24 flex-none text-muted">{{ formatDate(suggestion.date) }}</span>
        <span class="min-w-0 flex-1 truncate" :title="suggestion.label">{{ suggestion.label_clean }} · {{ accountName(suggestion.account_id) }}</span>
        <span class="flex-none font-semibold">{{ money(suggestion.amount) }}</span>
        <UButton size="xs" :loading="busy" @click="run(() => cashflowStore.setRepayment(suggestion, liability.id))">
          {{ t('loan.confirmRepayment') }}
        </UButton>
      </div>
    </div>

    <div class="neu-surface flex flex-col gap-3 p-5">
      <span class="text-sm text-muted">
        {{ repayments?.transactions.length ? t('loan.repaidTotal', { total: money(repayments.total), count: repayments.transactions.length }, repayments.transactions.length) : t('loan.noRepayments') }}
      </span>
      <div v-for="repayment in repayments?.transactions ?? []" :key="repayment.id" class="flex items-center gap-3 text-sm">
        <span class="w-24 flex-none text-muted">{{ formatDate(repayment.date) }}</span>
        <span class="min-w-0 flex-1 truncate" :title="repayment.label">{{ repayment.label_clean }}</span>
        <span class="flex-none font-semibold">{{ money(repayment.amount) }}</span>
        <UButton size="xs" variant="ghost" color="neutral" icon="i-lucide-unlink" :aria-label="t('allocations.unmarkRepayment')" @click="run(() => cashflowStore.setRepayment(repayment, null))" />
      </div>
    </div>

    <span class="text-xs tracking-wide text-muted uppercase">{{ t('loan.balanceHeading') }}</span>
    <div class="neu-surface flex flex-col gap-3 p-5">
      <figure v-if="curve" class="flex flex-col gap-1.5">
        <svg :viewBox="`0 0 ${CURVE_W} ${CURVE_H}`" preserveAspectRatio="none" class="h-28 w-full" role="img" :aria-label="curveLabel">
          <title>{{ curveLabel }}</title>
          <polygon :points="curve.area" fill="var(--ui-primary)" fill-opacity="0.12" />
          <polyline :points="curve.line" fill="none" stroke="var(--ui-primary)" stroke-width="2" vector-effect="non-scaling-stroke" stroke-linejoin="round" />
        </svg>
        <figcaption class="flex justify-between text-xs text-muted">
          <span>{{ formatDate(chronological[0].date) }}</span>
          <span>{{ formatDate(chronological[chronological.length - 1].date) }}</span>
        </figcaption>
      </figure>
      <form class="flex flex-wrap items-end gap-3" @submit.prevent="addBalance">
        <UFormField :label="t('loan.balanceDate')"><UInput v-model="newDate" type="date" /></UFormField>
        <UFormField :label="t('loan.balanceAmount')"><UInput v-model="newAmount" type="number" step="0.01" min="0" /></UFormField>
        <UButton type="submit" :loading="busy">{{ t('loan.addBalance') }}</UButton>
      </form>
      <div v-for="balance in balances" :key="balance.id" class="flex items-center gap-3 text-sm">
        <span class="w-24 flex-none text-muted">{{ formatDate(balance.date) }}</span>
        <span class="flex-1 font-semibold">{{ money(balance.amount) }}</span>
        <UBadge v-if="balance.derived" variant="outline" size="sm" icon="i-lucide-landmark">{{ t('loan.derivedBadge') }}</UBadge>
        <UButton
          v-else-if="manualCount > 1"
          size="xs"
          variant="ghost"
          color="neutral"
          icon="i-lucide-trash-2"
          :aria-label="t('common.delete')"
          @click="deleteBalance(balance)"
        />
      </div>
    </div>
  </section>
</template>
