<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import type { Currency, ScheduledPayment } from '../../../api/types'
import { formatCurrency, formatDayMonth } from '../../../lib/format'

// A read-only list of a month's recurring payments (fixed bills, or savings), each due or done.
defineProps<{
  title: string
  payments: ScheduledPayment[]
  currency: Currency
  empty: string
  note: string
}>()

const { t } = useI18n()
</script>

<template>
  <section class="neu-surface flex min-w-0 flex-col bg-default py-2">
    <div class="flex items-baseline justify-between gap-3 px-5 pt-3 pb-2">
      <h2 class="text-lg font-extrabold">{{ title }}</h2>
      <slot name="link" />
    </div>
    <ul v-if="payments.length">
      <li
        v-for="payment in payments"
        :key="`${payment.recurring_id}-${payment.due}`"
        class="flex items-center gap-3 border-t border-default px-5 py-2.5 text-sm"
      >
        <span class="min-w-0 flex-1 truncate">
          <strong>{{ payment.payee_name }}</strong>
          <span class="text-muted"> · {{ formatDayMonth(payment.due) }}</span>
        </span>
        <UBadge
          :label="t(payment.done ? 'budget.done' : 'budget.due')"
          :color="payment.done ? 'primary' : 'neutral'"
          :variant="payment.done ? 'subtle' : 'outline'"
          size="sm"
          class="flex-none"
        />
        <span class="min-w-21 flex-none text-right font-extrabold">{{ formatCurrency(payment.amount, currency) }}</span>
      </li>
    </ul>
    <p v-else class="border-t border-default px-5 py-3 text-sm text-muted">{{ empty }}</p>
    <p class="px-5 pt-2 text-[13px] text-muted">{{ note }}</p>
  </section>
</template>
