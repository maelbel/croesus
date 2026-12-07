<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useToast } from '@nuxt/ui/composables'
import type { Liability, LiabilityBalance } from '../../api/types'
import { useDeleteAction } from '../../composables/useDeleteAction'
import { errorMessage } from '../../lib/errors'
import { formatCurrency, formatDate } from '../../lib/format'
import { buildLineChart } from '../../lib/svgChart'
import { useLiabilitiesStore } from '../../stores/liabilities'

// A loan's balance over time, at the end of its details (closed by default): the payoff curve, the
// balances typed by hand (add or delete; the last one stays) and those derived from repayments.
const props = defineProps<{ liability: Liability }>()

const { t } = useI18n()
const toast = useToast()
const liabilitiesStore = useLiabilitiesStore()
const removeBalance = useDeleteAction('balance')

const open = ref(false)
const balances = ref<LiabilityBalance[]>([])
const newDate = ref(new Date().toISOString().slice(0, 10))
const newAmount = ref('')
const busy = ref(false)

const money = (value: string | number) => formatCurrency(value, props.liability.currency)
const manualCount = computed(() => balances.value.filter((b) => !b.derived).length)

async function load() {
  balances.value = await liabilitiesStore.fetchBalances(props.liability.id)
}
watch(() => [props.liability.id, props.liability.remaining_amount, open.value], () => open.value && load(), { immediate: true })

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
  <section class="border-t border-default pt-4">
    <button
      type="button"
      class="flex min-h-11 w-full cursor-pointer items-center justify-between gap-3 text-left"
      :aria-expanded="open"
      @click="open = !open"
    >
      <span class="text-[15px] font-extrabold">{{ t('loan.balanceHeading') }}</span>
      <UIcon name="i-lucide-chevron-down" class="size-4 text-muted transition-transform" :class="open ? 'rotate-180' : ''" aria-hidden="true" />
    </button>

    <div v-if="open" class="flex flex-col gap-3 pt-2">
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
      <form class="neu-inset flex flex-wrap items-end gap-3 p-4" @submit.prevent="addBalance">
        <UFormField :label="t('loan.balanceDate')"><UInput v-model="newDate" type="date" /></UFormField>
        <UFormField :label="t('loan.balanceAmount')"><UInput v-model="newAmount" type="number" step="0.01" min="0" /></UFormField>
        <UButton type="submit" :loading="busy">{{ t('loan.addBalance') }}</UButton>
      </form>
      <div v-for="balance in balances" :key="balance.id" class="flex items-center gap-3 text-sm">
        <span class="w-28 flex-none text-muted">{{ formatDate(balance.date) }}</span>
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
