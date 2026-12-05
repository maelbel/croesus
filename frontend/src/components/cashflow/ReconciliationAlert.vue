<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import type { Currency, Reconciliation } from '../../api/types'
import { formatCurrency, formatDate } from '../../lib/format'

// Shows how a bank file's closing balance compares with the ledger. It only ever reports: nothing
// is corrected automatically.
const props = defineProps<{
  reconciliation: Reconciliation
  currency?: Currency
}>()

const emit = defineEmits<{
  /** Save the file's balance as the account's starting value (status no_anchor). */
  useFileBalance: []
}>()

const { t } = useI18n()

const content = computed(() => {
  const r = props.reconciliation
  const money = (value: string | null) => (value === null ? '—' : formatCurrency(value, props.currency))
  const day = r.file_balance_date ? formatDate(r.file_balance_date) : ''
  switch (r.status) {
    case 'matched':
      return {
        color: 'primary' as const,
        icon: 'i-lucide-circle-check',
        title: t('cashflow.reconciliationMatchedTitle'),
        description: t('cashflow.reconciliationMatched', { amount: money(r.file_balance), date: day }),
      }
    case 'mismatch':
      return {
        color: 'rust' as const,
        icon: 'i-lucide-triangle-alert',
        title: t('cashflow.reconciliationMismatchTitle'),
        description: t('cashflow.reconciliationMismatch', {
          bank: money(r.file_balance),
          ledger: money(r.ledger_balance),
          difference: money(r.difference),
          date: day,
        }),
      }
    case 'no_anchor':
      return {
        color: 'neutral' as const,
        icon: 'i-lucide-info',
        title: t('cashflow.reconciliationNoAnchorTitle'),
        description: t('cashflow.reconciliationNoAnchor', { amount: money(r.file_balance), date: day }),
      }
    default:
      return null
  }
})
</script>

<template>
  <UAlert
    v-if="content"
    :color="content.color"
    variant="subtle"
    :icon="content.icon"
    :title="content.title"
    :description="content.description"
    :actions="
      reconciliation.status === 'no_anchor'
        ? [{ label: t('cashflow.useFileBalance'), color: 'neutral', variant: 'outline', onClick: () => emit('useFileBalance') }]
        : []
    "
  />
</template>
