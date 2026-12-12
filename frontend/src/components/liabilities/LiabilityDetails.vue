<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import { liabilityTypeLabel, type Liability } from '../../api/types'
import { useDeleteAction } from '../../composables/useDeleteAction'
import { formatCurrency, formatRate, formatShare, formatMonthYear } from '../../lib/format'
import { debtFreeMonth, paidRatio, payoffSchedule } from '../../lib/liabilityMath'
import { canChange } from '../../lib/sharing'
import { useAccountsStore } from '../../stores/accounts'
import { useLiabilitiesStore } from '../../stores/liabilities'
import EllipsisMenu from '../EllipsisMenu.vue'
import OwnerBadge from '../OwnerBadge.vue'
import LiabilityBalanceHistory from './LiabilityBalanceHistory.vue'
import LiabilityRepayments from './LiabilityRepayments.vue'
import PayoffScenario from './PayoffScenario.vue'

// The selected loan's details, beside the list, as the artboard draws them: its kind and what it
// paid for, what's left of what was borrowed, four figures, how much is paid off, the repayments
// found in Cash flow, and "what if I paid more". Editing and deleting sit in the menu; the balance
// history at the end.
const props = defineProps<{ liability: Liability }>()
const emit = defineEmits<{ edit: [liability: Liability] }>()

const { t } = useI18n()
const router = useRouter()
const accountsStore = useAccountsStore()
const liabilitiesStore = useLiabilitiesStore()

// Another member's shared loan (#206): read, never changed; its repayments are in their Cash flow.
const editable = computed(() => canChange(props.liability))
const money = (value: string | number) => formatCurrency(value, props.liability.currency)
const accountName = (id: number | null) => (id === null ? null : (accountsStore.find(id)?.name ?? null))

const subLine = computed(() => {
  const asset = accountName(props.liability.linked_account_id)
  const kind = liabilityTypeLabel(props.liability.type)
  return asset ? `${kind} · ${asset}` : kind
})

const now = new Date()
const month = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-01`
const schedule = computed(() => payoffSchedule(props.liability))
const figures = computed(() => {
  const debtFree = debtFreeMonth(props.liability, month)
  return [
    { label: t('liabilities.figureMonthly'), value: props.liability.monthly_payment ? money(props.liability.monthly_payment) : '—' },
    { label: t('liabilities.figureRate'), value: props.liability.interest_rate !== null ? formatRate(Number(props.liability.interest_rate)) : '—' },
    { label: t('liabilities.figureDebtFree'), value: debtFree ? formatMonthYear(debtFree) : '—' },
    { label: t('liabilities.figureInterestLeft'), value: schedule.value ? money(schedule.value.interest) : '—' },
  ]
})
const paid = computed(() => paidRatio(props.liability))

// The account the repayments come from, once they're loaded (for the paid-off note).
const repaymentAccountId = ref<number | null>(null)
const repaymentAccountName = computed(() => accountName(repaymentAccountId.value))

const remove = useDeleteAction('liability')
const menu = computed(() => [
  { label: t('liabilities.editDetails'), icon: 'i-lucide-pencil', onSelect: () => emit('edit', props.liability) },
  {
    label: t('liabilityDetail.deleteLiability'),
    icon: 'i-lucide-trash-2',
    color: 'rust' as const,
    onSelect: () =>
      remove(t('liabilities.deleteConfirm', { name: props.liability.name }), async () => {
        await liabilitiesStore.remove(props.liability.id)
        router.replace({ name: 'liabilities' })
      }),
  },
])
</script>

<template>
  <section :aria-label="t('liabilities.detailsLabel')" class="neu-surface flex w-full min-w-0 flex-col gap-[22px] bg-default p-6">
    <div class="flex flex-wrap items-start justify-between gap-3">
      <div class="min-w-0">
        <p class="flex flex-wrap items-center gap-2 text-[13px] text-muted">
          {{ subLine }}
          <OwnerBadge :item="liability" />
        </p>
        <h2 class="mt-0.5 text-[26px] font-extrabold break-words">{{ liability.name }}</h2>
        <p class="mt-1.5 text-[34px] leading-[1.1] font-extrabold">
          {{ money(liability.remaining_amount) }}
          <span class="text-[15px] font-bold text-muted">{{ t('liabilities.leftOf', { initial: money(liability.initial_amount) }) }}</span>
        </p>
      </div>
      <EllipsisMenu v-if="editable" :items="menu" size="sm" />
    </div>

    <div class="grid grid-cols-[repeat(auto-fit,minmax(150px,1fr))] gap-3">
      <div v-for="figure in figures" :key="figure.label" class="neu-inset px-4 py-3.5">
        <p class="text-xs text-muted">{{ figure.label }}</p>
        <p class="mt-0.5 text-lg font-extrabold">{{ figure.value }}</p>
      </div>
    </div>

    <div>
      <div class="mb-2 flex justify-between text-sm">
        <span class="font-extrabold">{{ t('liabilities.paidOff') }}</span>
        <span class="text-muted">{{ formatShare(paid) }}</span>
      </div>
      <div class="h-2.5 overflow-hidden rounded-full bg-accented"><div class="h-2.5 bg-primary" :style="{ width: `${paid * 100}%` }" /></div>
      <p v-if="editable" class="mt-2 text-[13px] text-muted">
        {{ repaymentAccountName ? t('liabilities.followsRepaymentsIn', { account: repaymentAccountName }) : t('liabilities.followsRepayments') }}
      </p>
    </div>

    <LiabilityRepayments v-if="editable" :liability="liability" @account="repaymentAccountId = $event" />

    <PayoffScenario :liability="liability" :month="month" :editable="editable" @edit="emit('edit', liability)" />

    <LiabilityBalanceHistory :liability="liability" />
  </section>
</template>
