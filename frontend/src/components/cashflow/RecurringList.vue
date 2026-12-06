<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import type { Account, Recurring } from '../../api/types'
import { useScheduleLabel } from '../../composables/useScheduleLabel'
import { formatCurrency, formatDate } from '../../lib/format'
import { cashflowTab } from '../../lib/cashflowTabs'

// Recurring payments shown on another page (an account, a payee): what's expected and when.
// Confirming, editing and stopping them stay in Cash flow › Upcoming.
const props = defineProps<{ items: Recurring[]; accounts: Account[]; showAccount?: boolean }>()

const { t } = useI18n()
const scheduleLabel = useScheduleLabel()
const account = (id: number) => props.accounts.find((a) => a.id === id)
</script>

<template>
  <section class="flex flex-col gap-3">
    <div class="flex items-center justify-between gap-4">
      <span class="text-xs tracking-wide text-muted uppercase">{{ t('recurring.panelTitle') }}</span>
      <RouterLink :to="cashflowTab('upcoming')" class="text-sm font-bold text-primary">{{ t('recurring.manage') }}</RouterLink>
    </div>
    <ul class="neu-surface flex flex-col px-5 py-2">
      <li v-for="item in items" :key="item.id" class="flex items-center gap-3 border-t border-default py-3 text-sm first:border-t-0">
        <span class="min-w-0 flex-1">
          <span class="flex items-center gap-2">
            <RouterLink :to="{ name: 'payee', params: { id: item.payee_id } }" class="truncate font-semibold hover:underline">{{ item.payee_name }}</RouterLink>
            <UBadge v-if="item.status === 'suggested'" variant="outline" size="sm" color="neutral">{{ t('recurring.suggestedBadge') }}</UBadge>
          </span>
          <span class="block text-muted">
            {{ t(`recurring.kind.${item.kind}`) }} · {{ scheduleLabel(item) }}
            <template v-if="showAccount && account(item.account_id)"> · {{ account(item.account_id)?.name }}</template>
          </span>
        </span>
        <span class="flex flex-none flex-col items-end">
          <span class="font-semibold" :class="item.kind === 'income' ? 'text-primary' : ''">
            {{ formatCurrency(item.kind === 'income' ? item.amount : -Number(item.amount), account(item.account_id)?.currency) }}
          </span>
          <span class="text-xs text-muted">{{ t('recurring.nextOn', { date: formatDate(item.next_date) }) }}</span>
        </span>
      </li>
    </ul>
  </section>
</template>
