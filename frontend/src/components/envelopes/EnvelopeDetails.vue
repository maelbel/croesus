<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import { useToast } from '@nuxt/ui/composables'
import type { Envelope, Transaction } from '../../api/types'
import { useDeleteAction } from '../../composables/useDeleteAction'
import { useEnvelopeText } from '../../composables/useEnvelopeText'
import { categoryName } from '../../lib/categories'
import { cashflowTab } from '../../lib/cashflowTabs'
import { countedCategories, envelopeFigures, envelopePart, historyBars } from '../../lib/envelopes'
import { errorMessage } from '../../lib/errors'
import { formatCurrency, formatDayMonth, formatMonth, formatShortMonth, formatSignedCurrency } from '../../lib/format'
import { useCategoriesStore } from '../../stores/categories'
import { useEnvelopesStore } from '../../stores/envelopes'
import { usePayeesStore } from '../../stores/payees'
import EllipsisMenu from '../EllipsisMenu.vue'

// The selected envelope's details, beside the list, as the artboard draws them: its period, how much
// is used of its budget, then for one filled from Cash flow its categories, its last three months
// and this month's transactions; for one filled by hand, Add money and Link categories.
const props = defineProps<{ envelope: Envelope }>()
const emit = defineEmits<{ edit: [envelope: Envelope] }>()

const { t, te } = useI18n()
const router = useRouter()
const toast = useToast()
const categoriesStore = useCategoriesStore()
const envelopesStore = useEnvelopesStore()
const payeesStore = usePayeesStore()
const { categoryNames, noteText } = useEnvelopeText()

const now = new Date()
const month = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-01`
const figures = computed(() => envelopeFigures(props.envelope))
const period = computed(() => (props.envelope.linked ? t('envelopes.periodMonthly', { month: formatMonth(month) }) : t('envelopes.periodGoal')))

// --- Filled from Cash flow: the last months and this month's transactions ---

const history = ref<{ month: string; spent: string }[]>([])
const transactions = ref<Transaction[]>([])
let request = 0
// Reloaded whenever the envelope's own figures move (a new, edited or recategorized transaction).
watch(
  () => [props.envelope.id, props.envelope.spent_this_month, props.envelope.category_ids.join()],
  async () => {
    const mine = ++request
    if (!props.envelope.linked) {
      history.value = []
      transactions.value = []
      return
    }
    const [months, list] = await Promise.all([
      envelopesStore.fetchHistory(props.envelope.id).catch(() => []),
      envelopesStore.fetchTransactions(props.envelope.id).catch(() => []),
    ])
    if (mine !== request) return
    history.value = months
    transactions.value = list
  },
  { immediate: true },
)

const bars = computed(() =>
  historyBars(history.value, figures.value.budget).map((bar) => ({
    ...bar,
    label: formatShortMonth(bar.month),
    value: formatCurrency(bar.spent),
    class: bar.tone === 'over' ? 'bg-rust' : bar.tone === 'current' ? 'bg-primary' : 'bg-(--app-chart-muted)',
  })),
)
const historyLabel = computed(() =>
  t('envelopes.historyAria', { name: props.envelope.name, months: bars.value.map((bar) => `${bar.label} ${bar.value}`).join(', ') }),
)

const rows = computed(() => {
  const counted = countedCategories(props.envelope.category_ids, categoriesStore.categories)
  return transactions.value.map((transaction) => {
    const part = envelopePart(transaction, counted)
    const categoryId = part.split
      ? (transaction.splits.find((p) => p.category_id !== null && counted.has(p.category_id))?.category_id ?? null)
      : transaction.category_id
    const category = categoryId !== null ? categoriesStore.byId.get(categoryId) : undefined
    const payee = transaction.payee_id !== null ? payeesStore.byId.get(transaction.payee_id)?.name : undefined
    return {
      id: transaction.id,
      payee: payee ?? transaction.label_clean,
      detail: [formatDayMonth(transaction.date), category ? categoryName(category, t, te) : null].filter(Boolean).join(' · '),
      amount: formatSignedCurrency(part.amount),
      whole: part.split ? t('envelopes.partOf', { amount: formatSignedCurrency(Number(transaction.amount)) }) : null,
    }
  })
})

// --- Filled by hand: Add money ---

const adding = ref(false)
const addAmount = ref('')
const saving = ref(false)
async function addMoney() {
  const amount = Number(addAmount.value)
  if (!amount) return
  saving.value = true
  try {
    const current = Math.round((Number(props.envelope.current_amount) + amount) * 100) / 100
    await envelopesStore.update(props.envelope.id, { current_amount: current.toFixed(2) })
    toast.add({ title: t('envelopes.moneyAdded', { amount: formatCurrency(amount), name: props.envelope.name }), color: 'primary' })
    addAmount.value = ''
    adding.value = false
  } catch (error) {
    toast.add({ title: t('entities.envelope.saveError'), description: errorMessage(error), color: 'rust' })
  } finally {
    saving.value = false
  }
}

const remove = useDeleteAction('envelope')
const menu = computed(() => [
  { label: t('envelopes.editDetails'), icon: 'i-lucide-pencil', onSelect: () => emit('edit', props.envelope) },
  {
    label: t('envelopeDetail.deleteEnvelope'),
    icon: 'i-lucide-trash-2',
    color: 'rust' as const,
    onSelect: () =>
      remove(t('envelopes.deleteConfirm', { name: props.envelope.name }), async () => {
        await envelopesStore.remove(props.envelope.id)
        router.replace({ name: 'envelopes' })
      }),
  },
])
</script>

<template>
  <section :aria-label="t('envelopes.detailsLabel')" class="neu-surface flex w-full min-w-0 flex-col gap-[22px] bg-default p-6">
    <div>
      <div class="flex flex-wrap items-start justify-between gap-3">
        <div class="min-w-0">
          <p class="text-[13px] text-muted">{{ period }}</p>
          <h2 class="mt-0.5 text-[26px] font-extrabold break-words">{{ envelope.name }}</h2>
        </div>
        <EllipsisMenu :items="menu" size="sm" />
      </div>
      <p class="mt-1.5 text-[34px] leading-[1.1] font-extrabold" :class="figures.over ? 'text-rust' : ''">
        {{ formatCurrency(figures.used) }}
        <span v-if="figures.budget !== null" class="text-[15px] font-bold text-muted">{{ t('envelopes.ofBudget', { budget: formatCurrency(figures.budget) }) }}</span>
      </p>
      <div v-if="figures.budget !== null" class="mt-3.5 h-2.5 overflow-hidden rounded-full bg-accented">
        <div class="h-2.5" :class="figures.over ? 'bg-rust' : 'bg-primary'" :style="{ width: `${figures.ratio * 100}%` }" />
      </div>
      <p class="mt-2 text-sm" :class="figures.over ? 'text-rust' : ''">{{ noteText(figures) }}</p>
    </div>

    <template v-if="envelope.linked">
      <section aria-labelledby="envelope-categories-title">
        <h3 id="envelope-categories-title" class="mb-2 text-[15px] font-extrabold">{{ t('envelopes.filledByTitle') }}</h3>
        <div class="flex flex-wrap gap-2">
          <span v-for="name in categoryNames(envelope)" :key="name" class="rounded-full border border-accented px-3 py-1.5 text-[13px] font-bold text-toned">
            {{ name }}
          </span>
          <UButton variant="link" size="sm" class="min-h-9 px-3 font-bold" @click="emit('edit', envelope)">{{ t('envelopes.change') }}</UButton>
        </div>
      </section>

      <section aria-labelledby="envelope-history-title">
        <h3 id="envelope-history-title" class="mb-2.5 text-[15px] font-extrabold">{{ t('envelopes.historyTitle') }}</h3>
        <div role="img" :aria-label="historyLabel" class="flex h-[120px] items-end gap-5">
          <div v-for="bar in bars" :key="bar.month" class="flex max-w-[120px] flex-1 flex-col items-center gap-1.5">
            <span class="text-xs font-bold">{{ bar.value }}</span>
            <div class="w-full rounded-t-[8px] rounded-b-[2px]" :class="bar.class" :style="{ height: `${Math.max(4, Math.round(bar.height * 80))}px` }" />
            <span class="text-xs text-muted">{{ bar.label }}</span>
          </div>
        </div>
      </section>

      <section aria-labelledby="envelope-transactions-title">
        <div class="mb-1.5 flex items-baseline justify-between gap-3">
          <h3 id="envelope-transactions-title" class="text-[15px] font-extrabold">{{ t('envelopes.transactionsTitle') }}</h3>
          <RouterLink :to="cashflowTab('transactions')" class="text-[13px] font-bold text-primary no-underline">{{ t('accounts.openInCashflow') }}</RouterLink>
        </div>
        <div v-for="row in rows" :key="row.id" class="flex justify-between gap-3 border-t border-default py-2.5 text-sm">
          <span class="min-w-0"><strong>{{ row.payee }}</strong> <span class="text-muted">· {{ row.detail }}</span></span>
          <span class="flex-none text-right">
            <span class="block font-extrabold whitespace-nowrap">{{ row.amount }}</span>
            <span v-if="row.whole" class="block text-xs whitespace-nowrap text-muted">{{ row.whole }}</span>
          </span>
        </div>
        <p v-if="!rows.length" class="border-t border-default py-2.5 text-sm text-muted">{{ t('envelopeDetail.filledByEmpty') }}</p>
      </section>
    </template>

    <div v-else class="flex flex-col gap-4">
      <p class="text-[15px] text-toned">{{ t('envelopes.byHandNote') }}</p>
      <div class="flex flex-wrap gap-2">
        <UButton class="min-h-11 rounded-full px-4 text-[13px] font-extrabold" @click="adding = !adding">{{ t('envelopes.addMoney') }}</UButton>
        <UButton variant="outline" color="neutral" class="min-h-11 rounded-full px-4 text-[13px] font-bold" @click="emit('edit', envelope)">
          {{ t('envelopes.linkCategories') }}
        </UButton>
      </div>
      <form v-if="adding" class="neu-inset flex flex-wrap items-end gap-3 p-4" @submit.prevent="addMoney">
        <UFormField :label="t('envelopes.addMoneyAmount')">
          <UInput v-model="addAmount" type="number" step="0.01" autofocus class="w-40" />
        </UFormField>
        <UButton type="submit" :loading="saving" :disabled="!Number(addAmount)">{{ t('common.add') }}</UButton>
        <UButton variant="ghost" color="neutral" @click="adding = false">{{ t('common.cancel') }}</UButton>
      </form>
    </div>
  </section>
</template>
