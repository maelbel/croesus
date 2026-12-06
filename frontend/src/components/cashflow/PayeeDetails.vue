<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useToast } from '@nuxt/ui/composables'
import type { Payee, PayeeDetail } from '../../api/types'
import { addMonths } from '../../lib/cashflow'
import { cashflowTab } from '../../lib/cashflowTabs'
import { categoryPath } from '../../lib/categories'
import { errorMessage } from '../../lib/errors'
import { formatCurrency, formatShortMonth, formatSignedCurrency } from '../../lib/format'
import { usePayeesStore } from '../../stores/payees'
import { useCategoriesStore } from '../../stores/categories'

// One payee's details, as the Payees artboard draws them: its name (renamed in place), default
// category, last six months and rhythm, its spending per month, the bank labels it was built
// from, links to its transactions and its rule, and (as the "Payee details: merge & delete"
// artboard adds) Merge into… and Delete.
const props = defineProps<{ payee: Payee; rhythm: string | null }>()
const emit = defineEmits<{ rule: [payee: Payee]; merge: [payee: Payee]; remove: [payee: Payee] }>()

const { t, te } = useI18n()
const toast = useToast()
const payeesStore = usePayeesStore()
const categoriesStore = useCategoriesStore()

const name = ref(props.payee.name)
watch(
  () => props.payee,
  (payee) => (name.value = payee.name),
)

async function rename() {
  const next = name.value.trim()
  if (!next || next === props.payee.name) {
    name.value = props.payee.name
    return
  }
  try {
    await payeesStore.rename(props.payee.id, next)
  } catch (error) {
    toast.add({ title: t('entities.payee.saveError'), description: errorMessage(error), color: 'rust' })
  }
}

const defaultCategory = computed(() => {
  const category = props.payee.default_category_id !== null ? categoriesStore.byId.get(props.payee.default_category_id) : undefined
  return category ? categoryPath(category, categoriesStore.byId, t, te) : null
})

// The last six months, this one last: from the payee's detail (months with activity only).
const detail = ref<PayeeDetail | null>(null)
watch(
  () => props.payee.id,
  async (id) => {
    detail.value = null
    try {
      const loaded = await payeesStore.fetchDetail(id)
      if (props.payee.id === id) detail.value = loaded
    } catch {
      // The bars stay empty: the rest of the details don't need them.
    }
  },
  { immediate: true },
)
const now = new Date()
const thisMonth = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-01`
const bars = computed(() => {
  const totals = new Map((detail.value?.monthly ?? []).map((m) => [m.month, Math.abs(Number(m.total))]))
  const months = Array.from({ length: 6 }, (_, index) => addMonths(thisMonth, index - 5))
  const values = months.map((month) => totals.get(month.slice(0, 7)) ?? 0)
  const top = Math.max(...values, 1)
  return months.map((month, index) => ({
    month,
    label: formatShortMonth(month),
    value: values[index],
    height: `${Math.max(3, Math.round((values[index] / top) * 90))}px`,
    current: index === 5,
  }))
})
const barsLabel = computed(() =>
  t('payees.perMonthLabel', {
    name: props.payee.name,
    months: bars.value.map((bar) => `${bar.label} ${formatCurrency(bar.value)}`).join(', '),
  }),
)

const LABEL = 'text-xs leading-normal font-bold tracking-wider text-muted uppercase'
const TILE = 'rounded-xl bg-accented px-4 py-3.5'
const LINK = 'min-h-11 bg-accented px-4 py-0 text-[13px] leading-normal font-bold'
</script>

<template>
  <section
    :aria-label="t('payees.details')"
    class="flex min-w-0 flex-[999_1_560px] flex-col gap-[22px] rounded-2xl bg-elevated p-6 leading-normal"
  >
    <div class="flex flex-col gap-1.5">
      <label :for="`payee-name-${payee.id}`" :class="LABEL">{{ t('payees.name') }}</label>
      <UInput
        :id="`payee-name-${payee.id}`"
        v-model="name"
        :ui="{ base: 'min-h-12 rounded-xl bg-default px-3.5 !text-[20px] font-extrabold ring-1 ring-accented' }"
        @blur="rename"
        @keydown.enter="rename"
      />
    </div>

    <div class="grid grid-cols-[repeat(auto-fit,minmax(150px,1fr))] gap-3">
      <div :class="TILE">
        <p class="text-xs text-muted">{{ t('payees.defaultCategory') }}</p>
        <p class="mt-0.5 text-base font-extrabold" :class="defaultCategory ? '' : 'text-warning'">
          {{ defaultCategory ?? t('payees.noCategoryYet') }}
        </p>
      </div>
      <div :class="TILE">
        <p class="text-xs text-muted">{{ t('payees.lastSixMonths') }}</p>
        <p class="mt-0.5 text-base font-extrabold">{{ formatSignedCurrency(Number(payee.six_month_total)) }}</p>
      </div>
      <div :class="TILE">
        <p class="text-xs text-muted">{{ t('payees.recurring') }}</p>
        <p class="mt-0.5 text-base font-extrabold">{{ rhythm ?? t('payees.notRecurring') }}</p>
      </div>
    </div>

    <div class="flex flex-col gap-2.5">
      <h3 class="text-[15px] leading-normal !font-extrabold">{{ t('payees.perMonthTitle') }}</h3>
      <div role="img" :aria-label="barsLabel" class="flex h-[110px] items-end gap-3">
        <div v-for="bar in bars" :key="bar.month" class="flex flex-1 flex-col items-center gap-1.5">
          <div
            class="w-full max-w-11 rounded-[6px_6px_2px_2px]"
            :class="bar.current ? 'bg-primary' : 'bg-chart-muted'"
            :style="{ height: bar.height }"
          />
          <span class="text-xs text-muted">{{ bar.label }}</span>
        </div>
      </div>
    </div>

    <div class="flex flex-col gap-2">
      <h3 class="text-[15px] leading-normal !font-extrabold">{{ t('payees.labelsTitle') }}</h3>
      <div class="flex flex-col gap-1.5">
        <!-- Bank text is untrusted: always rendered as plain text, never as HTML. -->
        <span v-for="label in payee.labels" :key="label" class="rounded-[10px] bg-default px-3 py-2 font-mono text-[13px] text-toned">
          {{ label }}
        </span>
      </div>
      <i18n-t keypath="payees.labelsNote" tag="p" class="text-[13px] text-muted">
        <template #cb><span class="font-mono">CB</span></template>
        <template #prlv><span class="font-mono">PRLV SEPA</span></template>
      </i18n-t>
    </div>

    <div class="flex flex-wrap gap-2 border-t border-default pt-4">
      <UButton
        :to="cashflowTab('transactions', { search: payee.name })"
        :label="t('payees.seeTransactions')"
        color="neutral"
        variant="soft"
        :class="LINK"
      />
      <UButton
        :label="payee.rule_id !== null ? t('payees.editRule') : t('payees.createRule')"
        color="neutral"
        variant="soft"
        :class="LINK"
        @click="emit('rule', payee)"
      />
      <UButton
        :label="t('payees.mergeOpen')"
        color="neutral"
        variant="outline"
        aria-haspopup="dialog"
        class="ml-auto min-h-11 border border-accented bg-transparent px-3.5 py-0 text-[13px] leading-normal font-bold ring-0"
        @click="emit('merge', payee)"
      />
      <UButton
        :label="t('common.delete')"
        color="rust"
        variant="ghost"
        class="min-h-11 px-3.5 py-0 text-[13px] leading-normal font-bold"
        @click="emit('remove', payee)"
      />
    </div>
  </section>
</template>
