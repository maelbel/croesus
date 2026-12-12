<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { CURRENCIES, LIABILITY_TYPES, liabilityTypeLabel, type Liability, type LiabilityCreate } from '../../api/types'
import { useCrudForm } from '../../composables/useCrudForm'
import { useAccountsStore } from '../../stores/accounts'
import { useCurrencyStore } from '../../stores/currency'
import { useLiabilitiesStore } from '../../stores/liabilities'
import EntityFormModal from '../EntityFormModal.vue'
import SharedField from '../SharedField.vue'

// Adding a liability, or editing one's details (Liabilities' "Add liability" and a details panel's
// menu). A loan can name the account holding what it paid for (the flat, the car), optional.
const emit = defineEmits<{ created: [liability: Liability] }>()

const { t } = useI18n()
const accountsStore = useAccountsStore()
const currencyStore = useCurrencyStore()
const liabilitiesStore = useLiabilitiesStore()

const typeOptions = computed(() => LIABILITY_TYPES.map((value) => ({ label: liabilityTypeLabel(value), value })))
const currencyOptions = computed(() => CURRENCIES.map((value) => ({ label: value, value })))
// "None" first, then every account by name.
const NONE = -1
const accountOptions = computed(() => [
  { label: t('liabilities.linkedToNone'), value: NONE },
  ...[...accountsStore.accounts].sort((a, b) => a.name.localeCompare(b.name)).map((account) => ({ label: account.name, value: account.id })),
])

const form = useCrudForm<Liability, LiabilityCreate>({
  entityKey: 'liability',
  createDefaults: () => ({
    name: '',
    type: 'mortgage',
    currency: currencyStore.referenceCurrency,
    initial_amount: '',
    remaining_amount: '',
    monthly_payment: null,
    interest_rate: null,
    start_date: null,
    end_date: null,
    linked_account_id: null,
    shared: false,
  }),
  toFormValues: (liability) => ({
    name: liability.name,
    type: liability.type,
    currency: liability.currency,
    initial_amount: liability.initial_amount,
    remaining_amount: liability.remaining_amount,
    monthly_payment: liability.monthly_payment,
    interest_rate: liability.interest_rate,
    start_date: liability.start_date,
    end_date: liability.end_date,
    linked_account_id: liability.linked_account_id,
    shared: liability.shared,
  }),
  create: async (payload) => {
    const created = await liabilitiesStore.create(payload)
    emit('created', created)
    return created
  },
  update: (id, payload) => liabilitiesStore.update(id, payload),
})

const linkedAccount = computed({
  get: () => form.state.form.linked_account_id ?? NONE,
  set: (value: number) => (form.state.form.linked_account_id = value === NONE ? null : value),
})

defineExpose({ openCreate: form.openCreate, openEdit: form.openEdit })
</script>

<template>
  <EntityFormModal
    :open="form.state.open"
    :title="form.state.isEditing ? t('liabilities.editTitle') : t('liabilities.addTitle')"
    :loading="form.state.submitting"
    @update:open="form.state.open = $event"
    @submit="form.submit()"
  >
    <UFormField :label="t('liabilities.fieldName')" class="sm:col-span-2">
      <UInput v-model="form.state.form.name" :placeholder="t('liabilities.fieldNamePlaceholder')" class="w-full" />
    </UFormField>
    <UFormField :label="t('liabilities.fieldType')">
      <USelect v-model="form.state.form.type" :items="typeOptions" class="w-full" />
    </UFormField>
    <UFormField :label="t('liabilities.fieldCurrency')">
      <USelect v-model="form.state.form.currency" :items="currencyOptions" class="w-full" />
    </UFormField>
    <UFormField :label="t('liabilities.fieldInitialAmount')">
      <UInput v-model="form.state.form.initial_amount" type="number" :placeholder="t('liabilities.fieldInitialAmountPlaceholder')" class="w-full" />
    </UFormField>
    <UFormField :label="t('liabilities.fieldRemainingBalance')">
      <UInput v-model="form.state.form.remaining_amount" type="number" :placeholder="t('liabilities.fieldRemainingBalancePlaceholder')" class="w-full" />
    </UFormField>
    <UFormField :label="t('liabilities.fieldMonthlyPayment')">
      <UInput v-model="form.state.form.monthly_payment" type="number" :placeholder="t('liabilities.fieldMonthlyPaymentPlaceholder')" class="w-full" />
    </UFormField>
    <UFormField :label="t('liabilities.fieldInterestRate')">
      <UInput v-model="form.state.form.interest_rate" type="number" step="0.01" :placeholder="t('liabilities.fieldInterestRatePlaceholder')" class="w-full" />
    </UFormField>
    <UFormField :label="t('liabilities.fieldStartDate')">
      <UInput v-model="form.state.form.start_date" type="date" class="w-full" />
    </UFormField>
    <UFormField :label="t('liabilities.fieldEndDate')">
      <UInput v-model="form.state.form.end_date" type="date" class="w-full" />
    </UFormField>
    <UFormField :label="t('liabilities.fieldLinkedTo')" :hint="t('liabilities.fieldLinkedToHint')" class="sm:col-span-2">
      <USelect v-model="linkedAccount" :items="accountOptions" class="w-full" />
    </UFormField>
    <SharedField v-model="form.state.form.shared" />
  </EntityFormModal>
</template>
