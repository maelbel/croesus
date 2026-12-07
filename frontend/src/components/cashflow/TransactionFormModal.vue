<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import type { Account, Transaction, TransactionCreate, TransactionUpdate } from '../../api/types'
import { useCrudForm } from '../../composables/useCrudForm'
import { useCashflowStore } from '../../stores/cashflow'
import EntityFormModal from '../EntityFormModal.vue'

const props = defineProps<{
  /** The cash accounts a new transaction can go to. */
  accounts: Account[]
}>()

const emit = defineEmits<{ saved: [transaction: Transaction] }>()

const { t } = useI18n()
const cashflowStore = useCashflowStore()

const today = () => new Date().toISOString().slice(0, 10)

const form = useCrudForm<Transaction, TransactionCreate, TransactionUpdate>({
  entityKey: 'transaction',
  createDefaults: () => ({ account_id: props.accounts[0]?.id ?? 0, date: today(), amount: '', label: '', note: null }),
  toFormValues: (transaction) => ({
    account_id: transaction.account_id,
    date: transaction.date,
    amount: transaction.amount,
    label: transaction.label,
    note: transaction.note,
  }),
  create: async (payload) => {
    const created = await cashflowStore.createTransaction({ ...payload, note: payload.note || null })
    emit('saved', created)
    return created
  },
  update: (id, payload) => cashflowStore.updateTransaction(id, payload),
  // The account can't change once a transaction exists.
  toUpdatePayload: ({ date, amount, label, note }) => ({ date, amount, label, note: note || null }),
})

const accountOptions = computed(() => props.accounts.map((account) => ({ label: account.name, value: account.id })))

/** A new transaction, in this account and with these values when given (the import review's
 * "Add the missing one" starts from the difference). */
function openCreate(accountId?: number, prefill: Partial<Pick<TransactionCreate, 'date' | 'amount' | 'label'>> = {}) {
  form.openCreate()
  if (accountId !== undefined) form.state.form.account_id = accountId
  Object.assign(form.state.form, prefill)
}

defineExpose({ openCreate, openEdit: form.openEdit })
</script>

<template>
  <EntityFormModal
    :open="form.state.open"
    :title="form.state.isEditing ? t('cashflow.editTitle') : t('cashflow.addTitle')"
    :loading="form.state.submitting"
    @update:open="form.state.open = $event"
    @submit="form.submit()"
  >
    <UFormField v-if="!form.state.isEditing" :label="t('cashflow.fieldAccount')" class="sm:col-span-2">
      <USelect v-model="form.state.form.account_id" :items="accountOptions" class="w-full" />
    </UFormField>
    <UFormField :label="t('cashflow.fieldDate')">
      <UInput v-model="form.state.form.date" type="date" required class="w-full" />
    </UFormField>
    <UFormField :label="t('cashflow.fieldAmount')" :hint="t('cashflow.fieldAmountHint')">
      <UInput v-model="form.state.form.amount" type="number" step="0.01" required class="w-full" />
    </UFormField>
    <UFormField :label="t('cashflow.fieldLabel')" class="sm:col-span-2">
      <UInput v-model="form.state.form.label" required maxlength="500" class="w-full" />
    </UFormField>
    <UFormField :label="t('cashflow.fieldNote')" class="sm:col-span-2">
      <UInput v-model="form.state.form.note" class="w-full" />
    </UFormField>
  </EntityFormModal>
</template>
