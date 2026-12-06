<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import type { Account, Currency, Transaction } from '../../api/types'
import { groupByDay } from '../../lib/cashflow'
import { categoryName, categoryPath } from '../../lib/categories'
import { formatDayHeading, formatSignedCurrency } from '../../lib/format'
import { useCategoriesStore } from '../../stores/categories'
import { usePayeesStore } from '../../stores/payees'
import { useTransactionRow } from '../../composables/useTransactionRow'

// Cash flow's transactions as the design lists them: grouped by day with each day's total, each
// row with the payee, the bank's own label, a category chip and the amount. Choosing a row opens
// it in the detail panel, where everything about it can be changed.
const props = defineProps<{
  /** Newest first, already filtered. */
  transactions: Transaction[]
  accounts: Account[]
  /** Every loaded transaction, to name the other account of a transfer. */
  lookup: Transaction[]
  /** The listed accounts' one currency, for the day totals (left out when they mix currencies). */
  currency?: Currency
  /** Name each row's account (several are listed). */
  showAccount: boolean
  /** The row open in the panel. */
  selectedId: number | null
}>()

const emit = defineEmits<{ select: [transaction: Transaction] }>()

const { t, te } = useI18n()
const payeesStore = usePayeesStore()
const categoriesStore = useCategoriesStore()
const { accountsById, allocation, transferRoute } = useTransactionRow(
  () => props.accounts,
  () => props.lookup,
)

const groups = computed(() => groupByDay(props.transactions))

const name = (transaction: Transaction) =>
  (transaction.payee_id !== null ? payeesStore.byId.get(transaction.payee_id)?.name : undefined) ?? transaction.label_clean

/** The row's chip: what a move between your own accounts or a repayment is, else its category. */
function chip(transaction: Transaction): { label: string; title: string | null; kind: 'move' | 'category' | 'split' | 'none' } {
  if (transaction.transfer_with !== null) return { label: t('transfers.badge'), title: transferRoute(transaction), kind: 'move' }
  if (transaction.contribution_to !== null) return { label: t('allocations.contributionBadge'), title: allocation(transaction), kind: 'move' }
  if (transaction.repayment_of !== null) return { label: t('allocations.repaymentBadge'), title: allocation(transaction), kind: 'move' }
  if (transaction.splits.length) {
    const parts = transaction.splits.map((part) => {
      const category = part.category_id !== null ? categoriesStore.byId.get(part.category_id) : undefined
      return category ? categoryName(category, t, te) : t('categories.none')
    })
    return { label: t('panel.split.chip', { count: parts.length }), title: parts.join(' · '), kind: 'split' }
  }
  const category = transaction.category_id !== null ? categoriesStore.byId.get(transaction.category_id) : undefined
  if (!category) return { label: t('categories.none'), title: null, kind: 'none' }
  return {
    label: categoryName(category, t, te),
    title: categoryPath(category, categoriesStore.byId, t, te),
    kind: 'category',
  }
}

const CHIP: Record<'move' | 'category' | 'split' | 'none', string> = {
  move: 'ring-accented text-subtle',
  category: 'ring-accented text-toned',
  split: 'ring-accented text-toned',
  none: 'ring-0 border border-dashed border-warning text-warning',
}
</script>

<template>
  <div>
    <section v-for="group in groups" :key="group.day" :aria-label="formatDayHeading(group.day)">
      <div class="flex justify-between gap-3 bg-default/60 px-4 py-2.5 text-xs leading-normal font-bold tracking-wide text-muted uppercase sm:px-5">
        <span>{{ formatDayHeading(group.day) }}</span>
        <span v-if="currency">{{ formatSignedCurrency(group.total, currency) }}</span>
      </div>
      <ul>
        <li v-for="transaction in group.transactions" :key="transaction.id" class="border-t border-default">
          <!-- A row, not a pill: style.css rounds every Nuxt UI button, hence the important radius. -->
          <UButton
            color="neutral"
            variant="ghost"
            :aria-pressed="transaction.id === selectedId"
            class="grid min-h-16 w-full grid-cols-[36px_minmax(0,1fr)_auto] items-center gap-x-2.5 gap-y-1.5 !rounded-none border-l-[3px] px-4 py-3 text-left font-normal sm:grid-cols-[36px_minmax(0,1fr)_auto_auto] sm:gap-x-3.5 sm:px-5"
            :class="transaction.id === selectedId ? 'border-primary bg-accented hover:bg-accented' : 'border-transparent'"
            @click="emit('select', transaction)"
          >
            <UAvatar
              :text="name(transaction).charAt(0).toUpperCase()"
              size="lg"
              :ui="{ root: 'bg-accented', fallback: 'font-extrabold text-subtle' }"
              aria-hidden="true"
            />

            <!-- Bank text is untrusted: always rendered as plain text, never as HTML. -->
            <span class="min-w-0">
              <span class="block truncate text-[15px] font-bold text-highlighted">{{ name(transaction) }}</span>
              <span class="block truncate font-mono text-xs leading-normal text-muted">{{ transaction.label }}</span>
              <span v-if="transaction.note" class="block truncate text-xs leading-normal text-muted">{{ transaction.note }}</span>
            </span>

            <!-- On a phone the chip goes under the name, so the amount keeps its column. -->
            <span class="col-start-2 row-start-2 flex items-center gap-1 sm:col-start-3 sm:row-start-1">
              <UBadge
                variant="outline"
                color="neutral"
                class="max-w-40 rounded-full px-2.5 py-1 text-xs font-bold"
                :class="CHIP[chip(transaction).kind]"
                :title="chip(transaction).title ?? undefined"
              >
                <UIcon v-if="chip(transaction).kind === 'split'" name="i-lucide-split" class="size-3 flex-none" />
                <span class="truncate">{{ chip(transaction).label }}</span>
              </UBadge>
              <UIcon
                v-if="transaction.category_source === 'rule' && chip(transaction).kind === 'category'"
                name="i-lucide-wand-sparkles"
                class="text-muted"
                :aria-label="t('categories.setByRule')"
              />
            </span>

            <span class="col-start-3 row-start-1 text-right sm:col-start-4 sm:min-w-24">
              <span
                class="block text-[15px] font-extrabold whitespace-nowrap"
                :class="Number(transaction.amount) > 0 ? 'text-primary' : 'text-highlighted'"
              >
                {{ formatSignedCurrency(Number(transaction.amount), accountsById.get(transaction.account_id)?.currency) }}
              </span>
              <span v-if="showAccount" class="hidden truncate text-xs text-muted sm:block">
                {{ accountsById.get(transaction.account_id)?.name }}
              </span>
            </span>
          </UButton>
        </li>
      </ul>
    </section>
  </div>
</template>
