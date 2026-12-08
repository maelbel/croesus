<script setup lang="ts">
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useToast } from '@nuxt/ui/composables'
import type { Currency, Recurring } from '../../api/types'
import { useRecurringStore } from '../../stores/recurring'
import { useScheduleLabel } from '../../composables/useScheduleLabel'
import { errorMessage } from '../../lib/errors'
import { formatCurrency, formatDesignDay } from '../../lib/format'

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
    dates: suggestion.payment_dates.slice(-3).map((date) => formatDesignDay(date, { short: true })).join(', '),
    next: formatDesignDay(suggestion.next_date, { short: true }),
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
  <!-- As designed: one dashed card, its label inside, each suggestion a question with two 44px pills. -->
  <section
    v-if="suggestions.length"
    aria-labelledby="suggestions-title"
    class="flex flex-col gap-5 rounded-2xl border border-dashed border-primary/45 bg-primary/6 px-6 py-5"
  >
    <h2 id="suggestions-title" class="text-xs font-bold tracking-[0.06em] text-primary uppercase">{{ t('recurring.suggestionsTitle') }}</h2>
    <div v-for="suggestion in suggestions" :key="suggestion.id" class="-mt-3">
      <p class="text-[17px] font-extrabold">{{ title(suggestion) }}</p>
      <p class="mt-1 text-sm text-toned">{{ description(suggestion) }}</p>
      <div class="mt-3.5 flex flex-wrap gap-2">
        <UButton
          v-for="action in actions(suggestion)"
          :key="action.label"
          :color="action.color"
          :variant="action.variant ?? 'solid'"
          :loading="action.loading"
          :disabled="action.disabled"
          size="sm"
          class="min-h-11 rounded-full px-4 text-[13px]"
          :class="action.variant ? 'font-bold' : 'font-extrabold'"
          @click="action.onClick"
        >
          {{ action.label }}
        </UButton>
      </div>
    </div>
  </section>
</template>
