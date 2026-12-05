<script setup lang="ts">
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useToast } from '@nuxt/ui/composables'
import type { Currency, Recurring } from '../../api/types'
import { useRecurringStore } from '../../stores/recurring'
import { useScheduleLabel } from '../../composables/useScheduleLabel'
import { errorMessage } from '../../lib/errors'
import { formatCurrency, formatDate } from '../../lib/format'

defineProps<{ suggestions: Recurring[]; currency?: Currency }>()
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
</script>

<template>
  <section
    v-if="suggestions.length"
    :aria-label="t('recurring.suggestionsTitle')"
    class="flex flex-col gap-4 rounded-2xl border border-dashed border-primary/50 bg-primary/5 p-5"
  >
    <h2 class="text-xs font-bold tracking-wider text-primary uppercase">{{ t('recurring.suggestionsTitle') }}</h2>
    <div v-for="suggestion in suggestions" :key="suggestion.id" class="flex flex-col gap-3">
      <div>
        <p class="text-[16px] font-extrabold">
          {{ suggestion.payee_name }} · {{ formatCurrency(suggestion.amount, currency) }}
          <span class="text-sm font-bold text-muted">{{ t(`recurring.kind.${suggestion.kind}`) }}</span>
        </p>
        <p class="mt-1 text-sm text-toned">
          {{
            t('recurring.suggestionSeen', {
              schedule: scheduleLabel(suggestion),
              dates: suggestion.payment_dates.slice(-3).map(formatDate).join(', '),
              next: formatDate(suggestion.next_date),
            })
          }}
        </p>
      </div>
      <div class="flex flex-wrap gap-2">
        <UButton :loading="pending === suggestion.id" :disabled="pending !== null" @click="answer(suggestion, true)">
          {{ t(suggestion.kind === 'income' ? 'recurring.confirmIncome' : 'recurring.confirmExpense') }}
        </UButton>
        <UButton color="neutral" variant="outline" :disabled="pending !== null" @click="answer(suggestion, false)">
          {{ t('recurring.notRecurring') }}
        </UButton>
      </div>
    </div>
  </section>
</template>
