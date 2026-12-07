<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import type { Account, BankImport } from '../../api/types'
import { useCashflowStore } from '../../stores/cashflow'
import { useDeleteAction } from '../../composables/useDeleteAction'
import { formatCurrency, formatDate, formatDayMonth } from '../../lib/format'
import { formatLabel, importCheck, type CheckTone } from '../../lib/imports'

// The Imports history, as the artboard draws it: each file with its date and format, the account,
// what it added and skipped, how its balance check came out when it was confirmed, and Undo while
// that's possible. An undone import stays, greyed, with how many transactions went.
const props = defineProps<{ imports: BankImport[]; accounts: Account[] }>()

const { t } = useI18n()
const cashflowStore = useCashflowStore()
const remove = useDeleteAction('import')

const accountsById = computed(() => new Map(props.accounts.map((account) => [account.id, account])))
const thisYear = String(new Date().getFullYear())

const TONE_CLASS: Record<CheckTone, string> = { ok: 'text-primary font-bold', warn: 'text-warning font-bold', muted: 'text-muted' }

const rows = computed(() =>
  props.imports.map((bankImport) => {
    const account = accountsById.value.get(bankImport.account_id)
    const day = bankImport.imported_at.slice(0, 10)
    const check = importCheck(bankImport)
    const params = 'amount' in check.params ? { amount: formatCurrency(check.params.amount, account?.currency) } : check.params
    return {
      bankImport,
      when: day.startsWith(thisYear) ? formatDayMonth(day) : formatDate(day),
      format: formatLabel(bankImport.format),
      account: account?.name ?? '—',
      check: check.count !== undefined ? t(check.key, params, check.count) : t(check.key, params),
      checkClass: TONE_CLASS[check.tone],
      undone: bankImport.undone_at !== null,
    }
  }),
)

function undo(bankImport: BankImport) {
  return remove(t('imports.undoConfirm', { count: bankImport.new_count, file: bankImport.file_name }, bankImport.new_count), () =>
    cashflowStore.undoImport(bankImport),
  )
}
</script>

<template>
  <section aria-labelledby="imports-history-title" class="neu-surface min-w-0 flex-[999_1_680px] overflow-hidden bg-default">
    <h2 id="imports-history-title" class="px-6 pt-4.5 pb-2.5 text-lg font-extrabold">{{ t('imports.historyTitle') }}</h2>
    <div v-if="rows.length" class="overflow-x-auto">
      <table class="w-full min-w-180 border-collapse text-sm">
        <thead>
          <tr class="text-left text-xs text-muted">
            <th scope="col" class="px-6 py-2 font-bold">{{ t('imports.columnFile') }}</th>
            <th scope="col" class="px-3 py-2 font-bold">{{ t('imports.columnAccount') }}</th>
            <th scope="col" class="px-3 py-2 text-right font-bold">{{ t('imports.columnNew') }}</th>
            <th scope="col" class="px-3 py-2 text-right font-bold">{{ t('imports.columnSkipped') }}</th>
            <th scope="col" class="px-3 py-2 font-bold">{{ t('imports.columnCheck') }}</th>
            <th scope="col" class="px-6 py-2"><span class="sr-only">{{ t('imports.columnActions') }}</span></th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in rows" :key="row.bankImport.id" class="border-t border-default" :class="row.undone ? 'text-muted' : ''">
            <td class="px-6 py-3">
              <span class="block font-mono text-[13px] break-all">{{ row.bankImport.file_name }}</span>
              <span class="block text-xs text-muted">{{ row.when }} · {{ row.format }}</span>
            </td>
            <td class="px-3 py-3 whitespace-nowrap">{{ row.account }}</td>
            <td class="px-3 py-3 text-right font-extrabold">{{ row.bankImport.new_count }}</td>
            <td class="px-3 py-3 text-right text-muted">{{ row.bankImport.duplicate_count }}</td>
            <td class="px-3 py-3 whitespace-nowrap"><span :class="row.checkClass">{{ row.check }}</span></td>
            <td class="px-6 py-3 text-right whitespace-nowrap">
              <span v-if="row.undone" class="text-[13px] text-muted">
                {{ t('imports.undone', { count: row.bankImport.removed_count ?? row.bankImport.new_count }) }}
              </span>
              <UButton
                v-else-if="row.bankImport.can_undo"
                variant="link"
                color="error"
                size="sm"
                class="min-h-11 font-bold"
                @click="undo(row.bankImport)"
              >
                {{ t('imports.undo') }}
              </UButton>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <p v-else class="border-t border-default px-6 py-4 text-sm text-muted">{{ t('imports.historyEmpty') }}</p>
    <p class="border-t border-default px-6 py-3 text-[13px] text-muted">{{ t('imports.undoNote') }}</p>
  </section>
</template>
