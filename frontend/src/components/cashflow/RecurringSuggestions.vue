<script setup lang="ts">
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useToast } from '@nuxt/ui/composables'
import type { Currency, Recurring } from '../../api/types'
import { useRecurringStore } from '../../stores/recurring'
import { useScheduleLabel } from '../../composables/useScheduleLabel'
import { errorMessage } from '../../lib/errors'
import { formatCurrency, formatDate } from '../../lib/format'

const props = defineProps<{ suggestions: Recurring[]; currency?: Currency }>()
const { t } = useI18n()
const toast = useToast()
const recurringStore = useRecurringStore()
const scheduleLabel = useScheduleLabel()
// The suggestion whose answer is waiting on the server, so it can't be answered twice.
const pending = ref<number | null>(null)

async function answer(suggestion: Recurring, confirmed: boolean) {
  pending.value = suggestion.id
  try {
    if (confirmed) await recurringStore.confirm(suggestion.id)
    else await recurringStore.dismiss(suggestion.id)
    toast.add({
      title: t(confirmed ? 'recurring.confirmed' : 'recurring.dismissed', { name: suggestion.payee_name }),
      color: 'primary',
    })
  } catch (error) {
    toast.add({ title: t('recurring.saveFailed'), description: errorMessage(error), color: 'rust' })
  } finally {
    pending.value = null
  }
}

function title(suggestion: Recurring): string {
  return `${suggestion.payee_name} · ${formatCurrency(suggestion.amount, props.currency)} · ${t(`recurring.kind.${suggestion.kind}`)}`
}

function description(suggestion: Recurring): string {
  return t('recurring.suggestionSeen', {
    schedule: scheduleLabel(suggestion),
    dates: suggestion.payment_dates.slice(-3).map(formatDate).join(', '),
    next: formatDate(suggestion.next_date),
  })
}

function actions(suggestion: Recurring) {
  return [
    {
      label: t(suggestion.kind === 'income' ? 'recurring.confirmIncome' : 'recurring.confirmExpense'),
      color: 'primary' as const,
      loading: pending.value === suggestion.id,
      disabled: pending.value !== null,
      onClick: () => answer(suggestion, true),
    },
    {
      label: t('recurring.notRecurring'),
      color: 'neutral' as const,
      variant: 'outline' as const,
      disabled: pending.value !== null,
      onClick: () => answer(suggestion, false),
    },
  ]
}
</script>

<template>
  <section v-if="suggestions.length" :aria-label="t('recurring.suggestionsTitle')" class="flex flex-col gap-3">
    <h2 class="text-xs font-bold tracking-wider text-primary uppercase">{{ t('recurring.suggestionsTitle') }}</h2>
    <UAlert
      v-for="suggestion in suggestions"
      :key="suggestion.id"
      color="primary"
      variant="subtle"
      icon="i-lucide-repeat"
      orientation="vertical"
      :title="title(suggestion)"
      :description="description(suggestion)"
      :actions="actions(suggestion)"
    />
  </section>
</template>
