<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import type { Account, Currency, Transaction } from '../../api/types'
import { groupByDay } from '../../lib/cashflow'
import { formatDayHeading, formatSignedCurrency } from '../../lib/format'
import { usePayeesStore } from '../../stores/payees'
import { useTransactionRow } from '../../composables/useTransactionRow'
import EllipsisMenu from '../EllipsisMenu.vue'
import CategoryPicker from './CategoryPicker.vue'
import type { AllocationKind } from './AllocationModal.vue'

// Cash flow's transactions as the design lists them: grouped by day with each day's total, each
// row with the payee, the bank's own label, a category chip and the amount. The chip picks the
// category and the ⋯ menu keeps the row's other actions until the detail panel (#117).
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
}>()

const emit = defineEmits<{
  edit: [transaction: Transaction]
  remove: [transaction: Transaction]
  categorize: [transaction: Transaction, categoryId: number | null]
  pair: [transaction: Transaction]
  unpair: [transaction: Transaction]
  allocate: [transaction: Transaction, kind: AllocationKind]
  unallocate: [transaction: Transaction, kind: AllocationKind]
}>()

const { t } = useI18n()
const payeesStore = usePayeesStore()
const { accountsById, allocation, transferRoute, menuItems } = useTransactionRow(
  () => props.accounts,
  () => props.lookup,
  {
    edit: (transaction) => emit('edit', transaction),
    remove: (transaction) => emit('remove', transaction),
    pair: (transaction) => emit('pair', transaction),
    unpair: (transaction) => emit('unpair', transaction),
    allocate: (transaction, kind) => emit('allocate', transaction, kind),
    unallocate: (transaction, kind) => emit('unallocate', transaction, kind),
  },
)

const groups = computed(() => groupByDay(props.transactions))

const payee = (transaction: Transaction) =>
  transaction.payee_id !== null ? payeesStore.byId.get(transaction.payee_id) : undefined
const name = (transaction: Transaction) => payee(transaction)?.name ?? transaction.label_clean

/** A move between your own accounts or a loan repayment shows what it is instead of a category. */
function kindChip(transaction: Transaction): { label: string; detail: string | null } | null {
  if (transaction.transfer_with !== null) return { label: t('transfers.badge'), detail: transferRoute(transaction) }
  if (transaction.contribution_to !== null) return { label: t('allocations.contributionBadge'), detail: allocation(transaction) }
  if (transaction.repayment_of !== null) return { label: t('allocations.repaymentBadge'), detail: allocation(transaction) }
  return null
}
</script>

<template>
  <div>
    <section v-for="group in groups" :key="group.day" :aria-label="formatDayHeading(group.day)">
      <div class="flex justify-between gap-3 bg-default/60 px-4 py-2.5 sm:px-5 text-xs font-bold tracking-wide text-muted uppercase">
        <span>{{ formatDayHeading(group.day) }}</span>
        <span v-if="currency">{{ formatSignedCurrency(group.total, currency) }}</span>
      </div>
      <ul>
        <li
          v-for="transaction in group.transactions"
          :key="transaction.id"
          class="grid min-h-16 grid-cols-[36px_minmax(0,1fr)_auto_auto] items-center gap-x-2.5 gap-y-1.5 border-t border-default px-4 py-3 sm:gap-x-3.5 sm:px-5 sm:grid-cols-[36px_minmax(0,1fr)_auto_auto_auto]"
        >
          <UAvatar
            :text="name(transaction).charAt(0).toUpperCase()"
            size="lg"
            :ui="{ root: 'bg-accented', fallback: 'font-extrabold text-subtle' }"
            aria-hidden="true"
          />

          <!-- Bank text is untrusted: always rendered as plain text, never as HTML. -->
          <div class="min-w-0">
            <ULink
              v-if="payee(transaction)"
              :to="{ name: 'payee', params: { id: transaction.payee_id } }"
              class="block truncate text-[15px] font-bold text-default hover:underline"
            >
              {{ name(transaction) }}
            </ULink>
            <span v-else class="block truncate text-[15px] font-bold">{{ name(transaction) }}</span>
            <span class="block truncate font-mono text-xs text-muted" :title="transaction.label">{{ transaction.label }}</span>
            <span v-if="transaction.note" class="block truncate text-xs text-muted">{{ transaction.note }}</span>
          </div>

          <!-- On a phone the chip goes under the name, so the amount keeps its column. -->
          <div class="col-start-2 row-start-2 flex items-center gap-1 sm:col-start-3 sm:row-start-1">
            <UTooltip v-if="kindChip(transaction)" :text="kindChip(transaction)?.detail ?? undefined" :disabled="!kindChip(transaction)?.detail">
              <UBadge variant="outline" color="neutral" class="rounded-full px-2.5 py-1 text-xs font-bold text-subtle ring-accented">
                {{ kindChip(transaction)?.label }}
              </UBadge>
            </UTooltip>
            <template v-else>
              <CategoryPicker
                chip
                :model-value="transaction.category_id"
                size="xs"
                @update:model-value="emit('categorize', transaction, $event)"
              />
              <UTooltip v-if="transaction.category_source === 'rule'" :text="t('categories.setByRule')">
                <UIcon name="i-lucide-wand-sparkles" class="text-muted" />
              </UTooltip>
            </template>
          </div>

          <div class="col-start-3 row-start-1 text-right sm:min-w-24 sm:col-start-4">
            <span class="block text-[15px] font-extrabold whitespace-nowrap" :class="Number(transaction.amount) > 0 ? 'text-primary' : 'text-highlighted'">
              {{ formatSignedCurrency(Number(transaction.amount), accountsById.get(transaction.account_id)?.currency) }}
            </span>
            <span v-if="showAccount" class="hidden truncate text-xs text-muted sm:block">{{ accountsById.get(transaction.account_id)?.name }}</span>
          </div>

          <div class="col-start-4 row-start-1 sm:col-start-5">
            <EllipsisMenu :items="menuItems(transaction)" size="xs" />
          </div>
        </li>
      </ul>
    </section>
  </div>
</template>
