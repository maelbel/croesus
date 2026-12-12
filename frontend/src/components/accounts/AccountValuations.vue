<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import type { TableColumn, TableRow } from '@nuxt/ui'
import { AUTO_VALUATION_NOTE, LEDGER_VALUATION_NOTE, type Account, type Valuation, type ValuationCreate, type ValuationUpdate } from '../../api/types'
import { useValuationsStore } from '../../stores/valuations'
import { useCashflowStore } from '../../stores/cashflow'
import { useCrudForm } from '../../composables/useCrudForm'
import { useDeleteAction } from '../../composables/useDeleteAction'
import { isCashAccount } from '../../lib/cashflow'
import { canChange } from '../../lib/sharing'
import { formatCurrency, formatDate } from '../../lib/format'
import EllipsisMenu from '../EllipsisMenu.vue'

// An account's valuation history, at the end of its details (closed by default): add, edit and
// delete values. "Add valuation" (the staleness note) opens it with the form ready.
const props = defineProps<{ account: Account; hasHoldings: boolean }>()
/** Another member's shared account (#206): its history, without adding, editing or deleting. */
const editable = computed(() => canChange(props.account))

const { t } = useI18n()
const valuationsStore = useValuationsStore()
const cashflowStore = useCashflowStore()

const open = ref(false)
const valuations = computed(() => [...(valuationsStore.byAccount.get(props.account.id) ?? [])].reverse())

/** A manual value moves a cash account's ledger: the server recomputes the derived values. */
async function refreshLedger() {
  if (isCashAccount(props.account.type)) await cashflowStore.refreshAfterLedgerChange(props.account.id)
}

type ValuationFormValues = Omit<ValuationCreate, 'account_id'>
const form = useCrudForm<Valuation, ValuationFormValues, ValuationUpdate>({
  entityKey: 'valuation',
  createDefaults: () => ({ date: new Date().toISOString().slice(0, 10), value: '', note: null }),
  toFormValues: (valuation) => ({ date: valuation.date, value: valuation.value, note: valuation.note }),
  create: async (payload) => {
    const created = await valuationsStore.create({ ...payload, account_id: props.account.id })
    await refreshLedger()
    return created
  },
  update: async (id, payload) => {
    const updated = await valuationsStore.update(id, payload)
    await refreshLedger()
    return updated
  },
})
watch(() => props.account.id, () => {
  form.openCreate()
  open.value = false
})

const remove = useDeleteAction('valuation')
function menu(valuation: Valuation) {
  return [
    { label: t('common.edit'), icon: 'i-lucide-pencil', onSelect: () => form.openEdit(valuation) },
    {
      label: t('common.delete'),
      icon: 'i-lucide-trash-2',
      color: 'rust' as const,
      onSelect: () =>
        remove(t('accountDetail.deleteValuationConfirm', { date: formatDate(valuation.date) }), async () => {
          await valuationsStore.remove(valuation.id)
          await refreshLedger()
        }),
    },
  ]
}

const section = ref<HTMLElement | null>(null)
const valueInput = ref<{ inputRef?: HTMLInputElement } | null>(null)
/** Open the section with an empty form, ready to type the new value. It sits at the end of the
 * details, so it's brought into view first. */
function addValuation() {
  form.openCreate()
  open.value = true
  requestAnimationFrame(() => {
    section.value?.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
    valueInput.value?.inputRef?.focus({ preventScroll: true })
  })
}
defineExpose({ addValuation })

const columns = computed<TableColumn<Valuation>[]>(() => [
  { accessorKey: 'date', header: t('accountDetail.fieldDate') },
  { accessorKey: 'value', header: t('accountDetail.fieldValue'), meta: { class: { th: 'text-right', td: 'text-right whitespace-nowrap' } } },
  { id: 'note', header: t('accountDetail.fieldNote') },
  { id: 'actions', header: '', meta: { class: { td: 'text-right whitespace-nowrap' } } },
])
</script>

<template>
  <section ref="section" class="border-t border-default pt-4">
    <button
      type="button"
      class="flex min-h-11 w-full cursor-pointer items-center justify-between gap-3 text-left"
      :aria-expanded="open"
      @click="open = !open"
    >
      <span class="text-[15px] font-extrabold">{{ t('accounts.valuationsTitle', { count: valuations.length }, valuations.length) }}</span>
      <UIcon name="i-lucide-chevron-down" class="size-4 text-muted transition-transform" :class="open ? 'rotate-180' : ''" aria-hidden="true" />
    </button>

    <div v-if="open" class="flex flex-col gap-3.5 pt-2">
      <p v-if="hasHoldings" class="text-sm text-muted">{{ t('accountDetail.autoValueNote') }}</p>
      <UForm v-if="editable" class="neu-inset flex flex-wrap items-end gap-3 p-4" @submit="form.submit()">
        <UFormField :label="t('accountDetail.fieldDate')">
          <UInput v-model="form.state.form.date" type="date" />
        </UFormField>
        <UFormField :label="t('accountDetail.fieldValue')">
          <UInput ref="valueInput" v-model="form.state.form.value" type="number" :placeholder="t('accountDetail.fieldValuePlaceholder')" />
        </UFormField>
        <UFormField :label="t('accountDetail.fieldNote')" class="min-w-[140px] flex-1">
          <UInput v-model="form.state.form.note" :placeholder="t('accountDetail.fieldNotePlaceholder')" />
        </UFormField>
        <UButton type="submit" :loading="form.state.submitting">{{ form.state.isEditing ? t('common.save') : t('common.add') }}</UButton>
        <UButton v-if="form.state.isEditing" variant="ghost" color="neutral" @click="form.openCreate()">{{ t('common.cancel') }}</UButton>
      </UForm>

      <div v-if="valuations.length" class="overflow-x-auto">
        <UTable :data="valuations" :columns="columns">
          <template #date-cell="{ row }: { row: TableRow<Valuation> }">
            <span class="text-sm whitespace-nowrap text-muted">{{ formatDate(row.original.date) }}</span>
          </template>
          <template #value-cell="{ row }: { row: TableRow<Valuation> }">
            <span class="text-[15px] font-semibold whitespace-nowrap">{{ formatCurrency(row.original.value, account.currency) }}</span>
          </template>
          <template #note-cell="{ row }: { row: TableRow<Valuation> }">
            <span class="text-sm text-muted">
              <UBadge v-if="row.original.note === AUTO_VALUATION_NOTE" variant="outline" size="sm" icon="i-lucide-refresh-cw">{{ t('accountDetail.autoHoldingsBadge') }}</UBadge>
              <UBadge v-else-if="row.original.note === LEDGER_VALUATION_NOTE" variant="outline" size="sm" icon="i-lucide-arrow-left-right">{{ t('accountDetail.ledgerBadge') }}</UBadge>
              <template v-else>{{ row.original.note }}</template>
            </span>
          </template>
          <template #actions-cell="{ row }: { row: TableRow<Valuation> }">
            <EllipsisMenu v-if="editable" :items="menu(row.original)" size="xs" />
          </template>
        </UTable>
      </div>
      <p v-else class="text-sm text-muted">{{ t('accountDetail.emptyValuationsDescription') }}</p>
    </div>
  </section>
</template>
