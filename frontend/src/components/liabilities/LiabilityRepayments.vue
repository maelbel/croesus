<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useToast } from '@nuxt/ui/composables'
import type { Liability, LinkedTransactions, Transaction } from '../../api/types'
import { cashflowTab } from '../../lib/cashflowTabs'
import { errorMessage } from '../../lib/errors'
import { formatCurrency, formatDayHeading, formatDayMonth, formatSignedCurrency } from '../../lib/format'
import { nextRepayment, repaymentAccount } from '../../lib/liabilityMath'
import { useAccountsStore } from '../../stores/accounts'
import { useCashflowStore } from '../../stores/cashflow'

// "Repayments from Cash flow", as the artboard draws it: the account they come from, each one with
// how it was matched, and the next one expected. Payments that look like repayments are offered to
// confirm under them; a repayment can be unlinked.
const props = defineProps<{ liability: Liability }>()
const emit = defineEmits<{ account: [accountId: number | null] }>()

const { t } = useI18n()
const toast = useToast()
const accountsStore = useAccountsStore()
const cashflowStore = useCashflowStore()

const repayments = ref<LinkedTransactions | null>(null)
const suggestions = ref<Transaction[]>([])
const busy = ref(false)
let request = 0

async function load() {
  const mine = ++request
  const id = props.liability.id
  const [linked, offered] = await Promise.all([
    cashflowStore.fetchRepayments(id).catch(() => null),
    cashflowStore.fetchRepaymentSuggestions(id).catch(() => []),
  ])
  if (mine !== request) return
  repayments.value = linked
  suggestions.value = offered
}
watch(() => [props.liability.id, props.liability.remaining_amount], load, { immediate: true })

const accountId = computed(() => (repayments.value ? repaymentAccount(repayments.value) : null))
watch(accountId, (id) => emit('account', id), { immediate: true })
const accountName = (id: number) => accountsStore.accounts.find((a) => a.id === id)?.name ?? '—'
const money = (value: string | number) => formatCurrency(value, props.liability.currency)

const SHOWN = 3
const rows = computed(() =>
  (repayments.value?.transactions ?? []).slice(0, SHOWN).map((transaction) => ({
    transaction,
    date: formatDayMonth(transaction.date),
    how: t(`liabilities.matched_${repayments.value?.origins[transaction.id] ?? 'user'}`),
    amount: formatSignedCurrency(Number(transaction.amount), props.liability.currency),
  })),
)
const next = computed(() => {
  const day = repayments.value ? nextRepayment(repayments.value) : null
  const payment = Number(props.liability.monthly_payment ?? 0)
  return day && payment > 0 ? { day: formatDayHeading(day), amount: formatSignedCurrency(-payment, props.liability.currency) } : null
})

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
</script>

<template>
  <section aria-labelledby="loan-repayments-title">
    <div class="mb-1.5 flex items-baseline justify-between gap-3">
      <h3 id="loan-repayments-title" class="text-[15px] font-extrabold">{{ t('liabilities.repaymentsTitle') }}</h3>
      <RouterLink
        v-if="accountId !== null"
        :to="cashflowTab('transactions', { account: String(accountId), filter: 'repayments' })"
        class="text-[13px] font-bold text-primary no-underline"
      >
        {{ accountName(accountId) }}
      </RouterLink>
    </div>

    <div v-for="row in rows" :key="row.transaction.id" class="flex items-center justify-between gap-3 border-t border-default py-2.5 text-sm">
      <span class="min-w-0"><strong>{{ row.date }}</strong> <span class="text-muted">· {{ row.how }}</span></span>
      <span class="flex flex-none items-center gap-1">
        <span class="font-extrabold whitespace-nowrap">{{ row.amount }}</span>
        <UButton
          size="xs"
          variant="ghost"
          color="neutral"
          icon="i-lucide-unlink"
          :aria-label="t('allocations.unmarkRepayment')"
          :disabled="busy"
          @click="run(() => cashflowStore.setRepayment(row.transaction, null))"
        />
      </span>
    </div>
    <div v-if="next" class="flex justify-between gap-3 border-t border-default py-2.5 text-sm text-muted">
      <span><strong class="text-highlighted">{{ next.day }}</strong> · {{ t('liabilities.expected') }}</span>
      <span class="font-extrabold whitespace-nowrap">{{ next.amount }}</span>
    </div>
    <p v-if="!rows.length && !next" class="border-t border-default py-2.5 text-sm text-muted">{{ t('loan.noRepayments') }}</p>

    <div v-if="suggestions.length" class="neu-inset mt-3 flex flex-col gap-2 p-4">
      <span class="text-sm font-semibold">{{ t('loan.suggestionsTitle', { payment: money(liability.monthly_payment ?? 0) }) }}</span>
      <div v-for="suggestion in suggestions" :key="suggestion.id" class="flex flex-wrap items-center gap-3 text-sm">
        <span class="w-16 flex-none text-muted">{{ formatDayMonth(suggestion.date) }}</span>
        <span class="min-w-0 flex-1 truncate" :title="suggestion.label">{{ suggestion.label_clean }} · {{ accountName(suggestion.account_id) }}</span>
        <span class="flex-none font-semibold">{{ money(suggestion.amount) }}</span>
        <UButton size="xs" class="min-h-9" :loading="busy" @click="run(() => cashflowStore.setRepayment(suggestion, liability.id))">
          {{ t('loan.confirmRepayment') }}
        </UButton>
      </div>
    </div>
  </section>
</template>
