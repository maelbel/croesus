<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useToast } from '@nuxt/ui/composables'
import type { TableColumn } from '@nuxt/ui'
import type { Currency, Recurring, Subscriptions } from '../../api/types'
import { useRecurringStore } from '../../stores/recurring'
import { useConfirm } from '../../composables/useConfirm'
import { useScheduleLabel } from '../../composables/useScheduleLabel'
import { errorMessage } from '../../lib/errors'
import { formatCurrency, formatDate } from '../../lib/format'
import EllipsisMenu from '../EllipsisMenu.vue'

const props = defineProps<{ subscriptions: Subscriptions; currency?: Currency }>()
const { t } = useI18n()
const toast = useToast()
const confirm = useConfirm()
const recurringStore = useRecurringStore()
const scheduleLabel = useScheduleLabel()

const columns = computed<TableColumn<Recurring>[]>(() => [
  { id: 'name', header: t('recurring.columnName') },
  { id: 'month', header: t('recurring.columnMonth'), meta: { class: { th: 'text-right', td: 'text-right whitespace-nowrap' } } },
  { id: 'year', header: t('recurring.columnYear'), meta: { class: { th: 'text-right', td: 'text-right whitespace-nowrap text-toned' } } },
  { id: 'actions', header: '', meta: { class: { td: 'text-right w-10' } } },
])

function note(item: Recurring): string {
  const change = item.last_price_change
  if (change) {
    return t(change.went_up ? 'recurring.priceUp' : 'recurring.priceDown', {
      previous: formatCurrency(change.previous_amount, props.currency),
      date: formatDate(change.date),
    })
  }
  return scheduleLabel(item)
}

async function stopTracking(item: Recurring) {
  const confirmed = await confirm(t('recurring.stopConfirm', { name: item.payee_name }), {
    confirmLabel: t('recurring.stop'),
    confirmColor: 'rust',
  })
  if (!confirmed) return
  try {
    await recurringStore.dismiss(item.id)
  } catch (error) {
    toast.add({ title: t('recurring.saveFailed'), description: errorMessage(error), color: 'rust' })
  }
}
</script>

<template>
  <section :aria-labelledby="'subscriptions-title'" class="neu-surface flex flex-col bg-default">
    <div class="flex flex-wrap items-baseline justify-between gap-3 px-5 pt-5 pb-2">
      <h2 id="subscriptions-title" class="text-lg font-extrabold">{{ t('recurring.subscriptionsTitle') }}</h2>
      <span v-if="subscriptions.items.length" class="text-sm text-muted">
        {{
          t('recurring.subscriptionsTotal', {
            month: formatCurrency(subscriptions.monthly_total, currency),
            year: formatCurrency(subscriptions.yearly_total, currency),
          })
        }}
      </span>
    </div>
    <UTable v-if="subscriptions.items.length" :data="subscriptions.items" :columns="columns" class="overflow-x-auto">
      <template #name-cell="{ row }">
        <span class="block font-bold">{{ row.original.payee_name }}</span>
        <span class="block text-xs" :class="row.original.last_price_change?.went_up ? 'text-rust' : 'text-muted'">
          {{ note(row.original) }}
        </span>
      </template>
      <template #month-cell="{ row }">
        <span class="font-bold">{{ formatCurrency(row.original.monthly_amount, currency) }}</span>
      </template>
      <template #year-cell="{ row }">{{ formatCurrency(row.original.yearly_amount, currency) }}</template>
      <template #actions-cell="{ row }">
        <EllipsisMenu
          :items="[{ label: t('recurring.stop'), icon: 'i-lucide-circle-off', color: 'rust', onSelect: () => stopTracking(row.original) }]"
        >
          <UButton
            variant="ghost"
            color="neutral"
            icon="i-lucide-ellipsis-vertical"
            size="sm"
            :aria-label="t('recurring.actionsFor', { name: row.original.payee_name })"
          />
        </EllipsisMenu>
      </template>
    </UTable>
    <p v-else class="px-5 pb-5 text-sm text-muted">{{ t('recurring.subscriptionsEmpty') }}</p>
  </section>
</template>
