<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import { useToast } from '@nuxt/ui/composables'
import type { Currency, Recurring, Subscriptions } from '../../api/types'
import { useRecurringStore } from '../../stores/recurring'
import { useConfirm } from '../../composables/useConfirm'
import { useScheduleLabel } from '../../composables/useScheduleLabel'
import { errorMessage } from '../../lib/errors'
import { formatCurrency, formatDesignDay } from '../../lib/format'
import EllipsisMenu from '../EllipsisMenu.vue'

const props = defineProps<{ subscriptions: Subscriptions; currency?: Currency }>()
const { t } = useI18n()
const toast = useToast()
const confirm = useConfirm()
const recurringStore = useRecurringStore()
const scheduleLabel = useScheduleLabel()


function note(item: Recurring): string {
  const change = item.last_price_change
  if (change) {
    return t(change.went_up ? 'recurring.priceUp' : 'recurring.priceDown', {
      previous: formatCurrency(change.previous_amount, props.currency),
      date: formatDesignDay(change.date, { short: true }),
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
  <!-- As designed: the totals beside the title, then Name / Month / Year. -->
  <section aria-labelledby="subscriptions-title" class="neu-surface flex flex-col overflow-hidden bg-default">
    <div class="flex flex-wrap items-baseline justify-between gap-3 px-6 pt-5 pb-3">
      <h2 id="subscriptions-title" class="text-lg font-extrabold">{{ t('recurring.subscriptionsTitle') }}</h2>
      <span v-if="subscriptions.items.length" class="text-[13px] text-muted">
        {{
          t('recurring.subscriptionsTotal', {
            month: formatCurrency(subscriptions.monthly_total, currency),
            year: formatCurrency(subscriptions.yearly_total, currency),
          })
        }}
      </span>
    </div>
    <div v-if="subscriptions.items.length" class="overflow-x-auto">
      <table class="w-full min-w-[380px] border-collapse text-sm">
        <thead>
          <tr class="text-left text-xs text-muted">
            <th scope="col" class="py-2 pl-6 font-bold">{{ t('recurring.columnName') }}</th>
            <th scope="col" class="px-3 py-2 text-right font-bold">{{ t('recurring.columnMonth') }}</th>
            <th scope="col" class="py-2 pr-2 pl-3 text-right font-bold">{{ t('recurring.columnYear') }}</th>
            <th scope="col" class="w-10 pr-4"><span class="sr-only">{{ t('recurring.columnActions') }}</span></th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="item in subscriptions.items" :key="item.id" class="border-t border-default">
            <td class="py-3 pl-6">
              <span class="block font-bold">{{ item.payee_name }}</span>
              <span class="block text-xs" :class="item.last_price_change?.went_up ? 'text-rust' : 'text-muted'">{{ note(item) }}</span>
            </td>
            <td class="p-3 text-right font-bold whitespace-nowrap">{{ formatCurrency(item.monthly_amount, currency) }}</td>
            <td class="py-3 pr-2 pl-3 text-right whitespace-nowrap text-toned">{{ formatCurrency(item.yearly_amount, currency) }}</td>
            <td class="w-10 pr-4 text-right">
              <EllipsisMenu :items="[{ label: t('recurring.stop'), icon: 'i-lucide-circle-off', color: 'rust', onSelect: () => stopTracking(item) }]">
                <UButton variant="ghost" color="neutral" icon="i-lucide-ellipsis-vertical" size="sm" :aria-label="t('recurring.actionsFor', { name: item.payee_name })" />
              </EllipsisMenu>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <p v-else class="px-6 pb-5 text-sm text-muted">{{ t('recurring.subscriptionsEmpty') }}</p>
  </section>
</template>
