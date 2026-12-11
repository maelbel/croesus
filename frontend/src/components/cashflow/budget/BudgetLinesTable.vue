<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import type { BudgetMonth, BudgetMonthLine, PlannedLine } from '../../../api/types'
import { lineStatus, lineUsed, type LineStatus } from '../../../lib/budgetMonth'
import { formatCurrency, formatShare } from '../../../lib/format'
import { parseAmount } from '../../../lib/recurring'

// The month's spending budgets: one line per envelope filled by categories, plus everything
// else, with the planned amount typed in place (current and next month only).
const props = defineProps<{
  plan: BudgetMonth
  /** Each envelope's categories, for the line's subtitle. */
  categories: (envelopeId: number) => string
}>()
const emit = defineEmits<{ plan: [line: PlannedLine] }>()

const { t } = useI18n()
const money = (value: string | number) => formatCurrency(value, props.plan.currency)
const share = (ratio: number) => formatShare(Math.max(ratio, 0))
const toWidth = (ratio: number) => `${Math.round(Math.min(Math.max(ratio, 0), 1) * 100)}%`
const elapsed = computed(() => Number(props.plan.month_elapsed))

const lineKey = (line: BudgetMonthLine) => String(line.envelope_id ?? 'else')
const lineName = (line: BudgetMonthLine) => (line.envelope_id === null ? t('leftToSpend.everythingElse') : line.name)

// What's typed, by line, until it's saved.
const drafts = ref<Record<string, string>>({})
watch(
  () => props.plan,
  (plan) => {
    drafts.value = Object.fromEntries(plan.lines.map((line) => [lineKey(line), line.planned ?? '']))
  },
  { immediate: true },
)

function commit(line: BudgetMonthLine) {
  const key = lineKey(line)
  const typed = drafts.value[key].trim()
  // Clearing "everything else" stops budgeting it; an envelope always needs an amount.
  if (typed === '' && line.envelope_id === null) {
    if (line.planned !== null) emit('plan', { envelope_id: null, planned: null })
    return
  }
  const amount = parseAmount(typed, true)
  if (amount === null) {
    drafts.value[key] = line.planned ?? ''
    return
  }
  const planned = amount.toFixed(2)
  if (planned !== line.planned) emit('plan', { envelope_id: line.envelope_id, planned })
}

const statusColor: Record<LineStatus, string> = { unbudgeted: 'bg-accented', over: 'bg-rust', ahead: 'bg-warning', onTrack: 'bg-primary' }
const statusText: Record<LineStatus, string> = { unbudgeted: 'text-muted', over: 'text-rust', ahead: 'text-warning', onTrack: 'text-primary' }

const rows = computed(() =>
  props.plan.lines.map((line) => {
    const status = lineStatus(line, elapsed.value)
    const left = Number(line.left)
    return {
      line,
      key: lineKey(line),
      name: lineName(line),
      subtitle: line.envelope_id === null ? t('budget.everythingElseHint') : props.categories(line.envelope_id),
      used: status === 'unbudgeted' ? 0 : lineUsed(line),
      status,
      left: status === 'unbudgeted' ? '—' : left < 0 ? t('leftToSpend.lineOver', { amount: money(-left) }) : money(left),
      perDay:
        line.left_per_day === null || status === 'unbudgeted'
          ? null
          : Number(line.left_per_day) > 0
            ? t('budget.perDay', { amount: money(line.left_per_day) })
            : t('budget.nothingLeft'),
    }
  }),
)

const totalLeft = computed(() => Number(props.plan.planned_total) - Number(props.plan.spent))
</script>

<template>
  <div class="overflow-x-auto">
    <table class="w-full min-w-[760px] border-collapse text-sm">
      <thead>
        <tr class="text-left text-xs text-muted">
          <th scope="col" class="px-5 py-2 font-bold">{{ t('budget.columns.budget') }}</th>
          <th scope="col" class="w-40 px-3 py-2 font-bold">{{ t('budget.columns.planned') }}</th>
          <th scope="col" class="px-3 py-2 text-right font-bold">{{ t('budget.columns.spent') }}</th>
          <th scope="col" class="w-56 px-3 py-2 font-bold">{{ t('budget.columns.progress') }}</th>
          <th scope="col" class="px-5 py-2 text-right font-bold">{{ t('budget.columns.left') }}</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="row.key" class="border-t border-default">
          <td class="px-5 py-3.5">
            <span class="block font-extrabold">{{ row.name }}</span>
            <span class="block text-xs text-muted">{{ row.subtitle }}</span>
          </td>
          <td class="px-3 py-3.5">
            <UInput
              v-if="plan.editable"
              v-model="drafts[row.key]"
              inputmode="decimal"
              :placeholder="row.line.envelope_id === null ? t('budget.notBudgeted') : '0'"
              :aria-label="t('budget.plannedFor', { name: row.name })"
              class="w-full"
              :ui="{ base: 'font-extrabold' }"
              @change="commit(row.line)"
            />
            <span v-else class="font-extrabold">{{ row.line.planned !== null ? money(row.line.planned) : '—' }}</span>
          </td>
          <td class="px-3 py-3.5 text-right font-bold">{{ money(row.line.spent) }}</td>
          <td class="px-3 py-3.5">
            <!-- The mark shows where even spending would be. -->
            <div
              role="img"
              :aria-label="t('budget.progressLabel', { name: row.name, used: share(row.used), elapsed: share(elapsed) })"
              class="relative h-2.5 rounded-full bg-elevated"
            >
              <div class="h-2.5 rounded-full" :class="statusColor[row.status]" :style="{ width: toWidth(row.used) }" />
              <span aria-hidden="true" class="absolute -top-1 h-4.5 w-0.5 rounded bg-inverted" :style="{ left: toWidth(elapsed) }" />
            </div>
            <span class="mt-1.5 block text-xs" :class="statusText[row.status]">{{ t(`budget.status.${row.status}`) }}</span>
          </td>
          <td class="px-5 py-3.5 text-right">
            <span class="block font-extrabold" :class="row.status === 'over' ? 'text-rust' : ''">{{ row.left }}</span>
            <span v-if="row.perDay" class="block text-xs text-muted">{{ row.perDay }}</span>
          </td>
        </tr>
        <tr class="border-t border-accented bg-muted">
          <td class="px-5 py-3.5 font-extrabold">{{ t('budget.total') }}</td>
          <td class="px-3 py-3.5 font-extrabold">{{ money(plan.planned_total) }}</td>
          <td class="px-3 py-3.5 text-right font-extrabold">{{ money(plan.spent) }}</td>
          <td class="px-3 py-3.5 text-xs text-muted">{{ t('budget.markIsPace') }}</td>
          <td class="px-5 py-3.5 text-right font-extrabold" :class="totalLeft < 0 ? 'text-rust' : ''">
            {{ totalLeft < 0 ? t('leftToSpend.lineOver', { amount: money(-totalLeft) }) : money(totalLeft) }}
          </td>
        </tr>
      </tbody>
    </table>
  </div>
</template>
