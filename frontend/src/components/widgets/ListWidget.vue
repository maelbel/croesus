<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import { useAccountsStore } from '../../stores/accounts'
import { useLiabilitiesStore } from '../../stores/liabilities'
import { useEnvelopesStore } from '../../stores/envelopes'
import { useValuationsStore } from '../../stores/valuations'
import { accountTypeLabel, liabilityTypeLabel, type Currency } from '../../api/types'
import { formatCurrency, formatDayHeading, formatPercent, formatSignedCurrency, deltaColorClass } from '../../lib/format'
import { upcomingBills } from '../../lib/widgetSources'
import { paidRatio } from '../../lib/liabilityMath'
import { cashflowTab } from '../../lib/cashflowTabs'

const props = defineProps<{ source?: string }>()

const router = useRouter()
const accountsStore = useAccountsStore()
const liabilitiesStore = useLiabilitiesStore()
const envelopesStore = useEnvelopesStore()
const valuationsStore = useValuationsStore()

type Row = {
  id: number
  name: string
  sub: string
  amount: number
  currency?: Currency
  deltaRatio: number | null
  go: () => void
}

// Bills have no change over time to show; as designed, each one is a single line —
// "Loyer · Wed 5 Nov", then the signed amount.
const isBills = computed(() => props.source === 'upcoming_bills')
const showDelta = computed(() => !isBills.value)

const rows = computed<Row[]>(() => {
  if (props.source === 'accounts') {
    return accountsStore.accounts.map((a) => ({
      id: a.id,
      name: a.name,
      sub: accountTypeLabel(a.type),
      amount: valuationsStore.currentValue(a.id),
      currency: a.currency,
      deltaRatio: valuationsStore.changeOverDays(a.id, 30)?.ratio ?? null,
      go: () => router.push({ name: 'account', params: { id: a.id } }),
    }))
  }
  if (props.source === 'liabilities') {
    return liabilitiesStore.liabilities.map((l) => ({
      id: l.id,
      name: l.name,
      sub: `${liabilityTypeLabel(l.type)} · ${Math.round(paidRatio(l) * 100)}%`,
      amount: Number(l.remaining_amount),
      currency: l.currency,
      deltaRatio: null,
      go: () => router.push({ name: 'liability', params: { id: l.id } }),
    }))
  }
  if (props.source === 'envelopes') {
    return envelopesStore.envelopes.map((e) => {
      const target = Number(e.target_amount)
      const pct = target > 0 ? Math.min(1, Number(e.current_amount) / target) : 0
      return {
        id: e.id,
        name: e.name,
        sub: `${Math.round(pct * 100)}%`,
        amount: Number(e.current_amount),
        deltaRatio: null,
        go: () => router.push({ name: 'envelope', params: { id: e.id } }),
      }
    })
  }
  if (props.source === 'upcoming_bills') {
    return upcomingBills().map((r) => ({
      id: r.id,
      name: r.payee_name,
      sub: formatDayHeading(r.next_date),
      amount: r.kind === 'income' ? Number(r.amount) : -Number(r.amount),
      currency: accountsStore.accounts.find((a) => a.id === r.account_id)?.currency,
      deltaRatio: null,
      go: () => router.push(cashflowTab('upcoming')),
    }))
  }
  return []
})
</script>

<template>
  <div class="flex flex-col">
    <div
      v-for="row in rows"
      :key="row.id"
      role="button"
      tabindex="0"
      class="flex cursor-pointer items-center gap-3 border-t border-default first:border-t-0"
      :class="isBills ? 'py-3' : 'py-2.5'"
      @click="row.go"
      @keydown.enter="row.go"
    >
      <span v-if="isBills" class="min-w-0 flex-1 truncate text-sm">
        <strong class="font-bold">{{ row.name }}</strong> <span class="text-muted">· {{ row.sub }}</span>
      </span>
      <span v-else class="flex min-w-0 flex-1 flex-col gap-0.5">
        <span class="truncate text-[14.5px] font-semibold">{{ row.name }}</span>
        <span class="text-xs text-muted">{{ row.sub }}</span>
      </span>
      <span class="flex-none font-bold whitespace-nowrap" :class="isBills ? 'text-sm' : 'text-[14.5px]'">
        {{ isBills ? formatSignedCurrency(row.amount, row.currency) : formatCurrency(row.amount, row.currency) }}
      </span>
      <span
        v-if="showDelta"
        class="w-[62px] flex-none text-right text-[13px] font-bold whitespace-nowrap"
        :class="row.deltaRatio ? deltaColorClass(row.deltaRatio) : 'text-muted'"
      >
        {{ row.deltaRatio ? formatPercent(row.deltaRatio) : '—' }}
      </span>
    </div>
  </div>
</template>
