<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { ACCOUNT_TYPES, accountTypeLabel, CURRENCIES, SAVINGS_KINDS, type Account, type AccountCreate } from '../../api/types'
import { useCrudForm } from '../../composables/useCrudForm'
import { useAccountsStore } from '../../stores/accounts'
import { useCurrencyStore } from '../../stores/currency'
import EntityFormModal from '../EntityFormModal.vue'
import SharedField from '../SharedField.vue'

// Adding an account, or editing one's details (Accounts' "Add account" and a details panel's menu).
const emit = defineEmits<{ created: [account: Account] }>()

const { t } = useI18n()
const accountsStore = useAccountsStore()
const currencyStore = useCurrencyStore()

const accountTypeOptions = computed(() => ACCOUNT_TYPES.map((value) => ({ label: accountTypeLabel(value), value })))
const currencyOptions = computed(() => CURRENCIES.map((value) => ({ label: value, value })))
// Which regulated savings account it is: each has its own deposit ceiling (see Insights).
const savingsKindOptions = computed(() => SAVINGS_KINDS.map((value) => ({ label: t(`accounts.savingsKinds.${value}`), value })))

// The kind only means something for regulated savings: dropped when the type changes.
function normalized<T extends Partial<AccountCreate>>(payload: T): T {
  return payload.type === 'regulated_savings' ? payload : { ...payload, savings_kind: null }
}

const form = useCrudForm<Account, AccountCreate>({
  entityKey: 'account',
  createDefaults: () => ({
    name: '',
    type: 'checking',
    currency: currencyStore.referenceCurrency,
    institution: null,
    opened_at: null,
    savings_kind: null,
    is_emergency_fund: false,
    emergency_fund_target: null,
    notes: null,
    shared: false,
  }),
  toFormValues: (account) => ({
    name: account.name,
    type: account.type,
    currency: account.currency,
    institution: account.institution,
    opened_at: account.opened_at,
    savings_kind: account.savings_kind,
    is_emergency_fund: account.is_emergency_fund,
    emergency_fund_target: account.emergency_fund_target,
    notes: account.notes,
    shared: account.shared,
  }),
  create: async (payload) => {
    const created = await accountsStore.create(normalized(payload))
    emit('created', created)
    return created
  },
  update: (id, payload) => accountsStore.update(id, normalized(payload)),
})

defineExpose({ openCreate: form.openCreate, openEdit: form.openEdit })
</script>

<template>
  <EntityFormModal
    :open="form.state.open"
    :title="form.state.isEditing ? t('accounts.editTitle') : t('accounts.addTitle')"
    :loading="form.state.submitting"
    @update:open="form.state.open = $event"
    @submit="form.submit()"
  >
    <UFormField :label="t('accounts.fieldName')" class="sm:col-span-2">
      <UInput v-model="form.state.form.name" :placeholder="t('accounts.fieldNamePlaceholder')" class="w-full" />
    </UFormField>
    <UFormField :label="t('accounts.fieldType')">
      <USelect v-model="form.state.form.type" :items="accountTypeOptions" class="w-full" />
    </UFormField>
    <UFormField v-if="form.state.form.type === 'regulated_savings'" :label="t('accounts.fieldSavingsKind')">
      <USelect v-model="form.state.form.savings_kind" :items="savingsKindOptions" :placeholder="t('accounts.fieldSavingsKindPlaceholder')" class="w-full" />
    </UFormField>
    <UFormField :label="t('accounts.fieldCurrency')">
      <USelect v-model="form.state.form.currency" :items="currencyOptions" class="w-full" />
    </UFormField>
    <UFormField :label="t('accounts.fieldInstitution')">
      <UInput v-model="form.state.form.institution" :placeholder="t('accounts.fieldInstitutionPlaceholder')" class="w-full" />
    </UFormField>
    <UFormField :label="t('accounts.fieldOpenedOn')">
      <UInput v-model="form.state.form.opened_at" type="date" class="w-full" />
    </UFormField>
    <UCheckbox v-model="form.state.form.is_emergency_fund" :label="t('accounts.emergencyFundCheckbox')" class="sm:col-span-2" />
    <UFormField v-if="form.state.form.is_emergency_fund" :label="t('accounts.fieldEmergencyTarget')" class="sm:col-span-2">
      <UInput v-model="form.state.form.emergency_fund_target" type="number" :placeholder="t('accounts.fieldEmergencyTargetPlaceholder')" class="w-full" />
    </UFormField>
    <UFormField :label="t('accounts.fieldNotes')" class="sm:col-span-2">
      <UTextarea v-model="form.state.form.notes" :placeholder="t('accounts.fieldNotesPlaceholder')" class="w-full" />
    </UFormField>
    <SharedField v-model="form.state.form.shared" />
  </EntityFormModal>
</template>
