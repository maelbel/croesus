<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import type { Currency, OperationType } from '../../../api/types'
import { formatCurrency, formatDate } from '../../../lib/format'
import { OPERATION_TYPE_TONE } from '../../../lib/operationImport'
import { trimNumber } from '../../../lib/positionImport'

// Operations as a table: date, type, security, quantity × price, fees and the cash effect. Used by
// the import's review (with each row's status, and rejected rows with their reason) and by the
// account's ledger. Text from the broker's file is shown as plain text only.
export interface OperationRow {
  status?: 'new' | 'duplicate' | 'rejected'
  date: string | null
  type: OperationType | null
  name: string | null
  isin: string | null
  symbol: string | null
  quantity: string | null
  price: string | null
  fees: string | null
  amount: string | null
  split_ratio?: string | null
  label: string | null
  reason?: string | null
}

defineProps<{ rows: OperationRow[]; currency?: Currency; withStatus?: boolean }>()

const { t } = useI18n()

const TONE_CHIP = { in: 'border-primary/50 text-primary', out: 'border-rust/50 text-rust', neutral: 'border-accented text-toned' } as const
const STATUS_CHIP = { new: 'border-primary/50 text-primary', duplicate: 'border-accented text-muted', rejected: 'border-error/50 text-error' } as const
</script>

<template>
  <div class="overflow-x-auto">
    <table class="w-full min-w-190 border-collapse text-sm">
      <thead>
        <tr class="text-left text-xs text-muted">
          <th v-if="withStatus" scope="col" class="px-5 py-2.5 font-bold">{{ t('importFlow.columnStatus') }}</th>
          <th scope="col" class="px-5 py-2.5 font-bold">{{ t('importFlow.columnDate') }}</th>
          <th scope="col" class="px-3 py-2.5 font-bold">{{ t('operationImport.columnType') }}</th>
          <th scope="col" class="px-3 py-2.5 font-bold">{{ t('operationImport.columnSecurity') }}</th>
          <th scope="col" class="px-3 py-2.5 text-right font-bold">{{ t('operationImport.columnQuantity') }}</th>
          <th scope="col" class="px-3 py-2.5 text-right font-bold">{{ t('operationImport.columnFees') }}</th>
          <th scope="col" class="px-5 py-2.5 text-right font-bold">{{ t('importFlow.columnAmount') }}</th>
        </tr>
      </thead>
      <tbody>
        <tr
          v-for="(row, index) in rows"
          :key="index"
          :data-status="row.status"
          class="border-t border-default"
          :class="row.status && row.status !== 'new' ? 'text-muted' : ''"
        >
          <td v-if="withStatus" class="px-5 py-3">
            <span v-if="row.status" class="inline-block rounded-full border px-2.5 py-0.5 text-xs font-extrabold whitespace-nowrap" :class="STATUS_CHIP[row.status]">
              {{ t(`importFlow.status_${row.status}`) }}
            </span>
          </td>
          <template v-if="row.status === 'rejected'">
            <td colspan="6" class="px-5 py-3 font-mono text-[13px]">{{ row.reason }}</td>
          </template>
          <template v-else>
            <td class="px-5 py-3 whitespace-nowrap">{{ row.date ? formatDate(row.date) : '—' }}</td>
            <td class="px-3 py-3">
              <span v-if="row.type" class="inline-block rounded-full border px-2.5 py-0.5 text-xs font-bold whitespace-nowrap" :class="TONE_CHIP[OPERATION_TYPE_TONE[row.type]]">
                {{ t(`operationImport.type_${row.type}`) }}
              </span>
            </td>
            <td class="px-3 py-3">
              <template v-if="row.name || row.symbol || row.isin">
                <p>{{ row.name ?? row.symbol ?? row.isin }}</p>
                <p class="flex flex-wrap gap-x-1.5 text-xs text-muted">
                  <span v-if="row.isin && (row.name || row.symbol)" class="font-mono">{{ row.isin }}</span>
                  <span v-if="row.label">{{ row.label }}</span>
                </p>
              </template>
              <p v-else :class="row.label ? '' : 'text-muted'">{{ row.label ?? '—' }}</p>
            </td>
            <td class="px-3 py-3 text-right whitespace-nowrap">
              <template v-if="row.type === 'split' && row.split_ratio">{{ t('operationImport.splitRatio', { ratio: trimNumber(row.split_ratio) }) }}</template>
              <template v-else-if="row.quantity">
                {{ trimNumber(row.quantity) }}<template v-if="row.price"> × {{ formatCurrency(row.price, currency) }}</template>
              </template>
            </td>
            <td class="px-3 py-3 text-right whitespace-nowrap text-muted">{{ row.fees && Number(row.fees) ? formatCurrency(row.fees, currency) : '' }}</td>
            <td class="px-5 py-3 text-right font-extrabold whitespace-nowrap" :class="Number(row.amount) > 0 ? 'text-primary' : ''">
              {{ row.amount !== null && row.type !== 'split' ? formatCurrency(row.amount, currency) : '' }}
            </td>
          </template>
        </tr>
      </tbody>
    </table>
  </div>
</template>
