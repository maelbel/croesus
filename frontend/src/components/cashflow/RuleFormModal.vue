<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { LABEL_OPERATORS, type Account, type Rule, type RuleCreate } from '../../api/types'
import { useCrudForm } from '../../composables/useCrudForm'
import { useCategoriesStore } from '../../stores/categories'
import { usePayeesStore } from '../../stores/payees'
import { useAccountsStore } from '../../stores/accounts'
import { useLiabilitiesStore } from '../../stores/liabilities'
import { isCashAccount } from '../../lib/cashflow'
import EntityFormModal from '../EntityFormModal.vue'
import CategoryPicker from './CategoryPicker.vue'

const props = defineProps<{ accounts: Account[] }>()

const { t } = useI18n()
const categoriesStore = useCategoriesStore()
const payeesStore = usePayeesStore()
const accountsStore = useAccountsStore()
const liabilitiesStore = useLiabilitiesStore()

const ANY_ACCOUNT = -1

const form = useCrudForm<Rule, RuleCreate>({
  entityKey: 'rule',
  createDefaults: () => ({
    label_operator: 'contains',
    label_value: '',
    amount_min: null,
    amount_max: null,
    account_id: null,
    category_id: null,
    payee_id: null,
    contribution_account_id: null,
    repayment_liability_id: null,
    enabled: true,
  }),
  toFormValues: (rule) => ({
    label_operator: rule.label_operator,
    label_value: rule.label_value,
    amount_min: rule.amount_min,
    amount_max: rule.amount_max,
    account_id: rule.account_id,
    category_id: rule.category_id,
    payee_id: rule.payee_id,
    contribution_account_id: rule.contribution_account_id,
    repayment_liability_id: rule.repayment_liability_id,
    enabled: rule.enabled,
  }),
  create: (payload) => categoriesStore.createRule(clean(payload)),
  update: (id, payload) => categoriesStore.updateRule(id, clean(payload as RuleCreate)),
})

function clean(payload: RuleCreate): RuleCreate {
  return { ...payload, amount_min: payload.amount_min || null, amount_max: payload.amount_max || null }
}

const operatorOptions = computed(() => LABEL_OPERATORS.map((value) => ({ value, label: t(`rules.operator_${value}`) })))
const accountOptions = computed(() => [
  { value: ANY_ACCOUNT, label: t('rules.anyAccount') },
  ...props.accounts.map((account) => ({ value: account.id, label: account.name })),
])
const NO_PAYEE = -1
const payeeOptions = computed(() => [
  { value: NO_PAYEE, label: t('rules.noPayee') },
  ...payeesStore.payees.map((payee) => ({ value: payee.id, label: payee.name })),
])
const payeeValue = computed({
  get: () => form.state.form.payee_id ?? NO_PAYEE,
  set: (value: number) => (form.state.form.payee_id = value === NO_PAYEE ? null : value),
})
// Contribution and repayment targets: "none" is -1 in the selects, null in the rule.
const NONE = -1
const contributionOptions = computed(() => [
  { value: NONE, label: t('rules.noAllocation') },
  ...accountsStore.accounts.filter((a) => !isCashAccount(a.type)).map((a) => ({ value: a.id, label: a.name })),
])
const repaymentOptions = computed(() => [
  { value: NONE, label: t('rules.noAllocation') },
  ...liabilitiesStore.liabilities.map((l) => ({ value: l.id, label: l.name })),
])
const contributionValue = computed({
  get: () => form.state.form.contribution_account_id ?? NONE,
  set: (value: number) => (form.state.form.contribution_account_id = value === NONE ? null : value),
})
const repaymentValue = computed({
  get: () => form.state.form.repayment_liability_id ?? NONE,
  set: (value: number) => (form.state.form.repayment_liability_id = value === NONE ? null : value),
})
const nothingSet = computed(
  () =>
    form.state.form.category_id === null &&
    form.state.form.payee_id === null &&
    form.state.form.contribution_account_id === null &&
    form.state.form.repayment_liability_id === null,
)

const accountValue = computed({
  get: () => form.state.form.account_id ?? ANY_ACCOUNT,
  set: (value: number) => (form.state.form.account_id = value === ANY_ACCOUNT ? null : value),
})

function openCreate(prefill: Partial<RuleCreate> = {}) {
  form.openCreate()
  Object.assign(form.state.form, prefill)
}

defineExpose({ openCreate, openEdit: form.openEdit })
</script>

<template>
  <EntityFormModal
    :open="form.state.open"
    :title="form.state.isEditing ? t('rules.editTitle') : t('rules.addTitle')"
    :loading="form.state.submitting"
    @update:open="form.state.open = $event"
    @submit="!nothingSet && form.submit()"
  >
    <UFormField :label="t('rules.fieldLabel')">
      <USelect v-model="form.state.form.label_operator" :items="operatorOptions" class="w-full" />
    </UFormField>
    <UFormField :label="t('rules.fieldValue')" :hint="form.state.form.label_operator === 'regex' ? t('rules.regexHint') : undefined">
      <UInput v-model="form.state.form.label_value" required maxlength="200" class="w-full" />
    </UFormField>
    <UFormField :label="t('rules.fieldCategory')">
      <CategoryPicker v-model="form.state.form.category_id" :none-label="t('rules.noCategory')" class="w-full" />
    </UFormField>
    <UFormField :label="t('rules.fieldPayee')">
      <USelectMenu v-model="payeeValue" :items="payeeOptions" value-key="value" class="w-full" />
    </UFormField>
    <UFormField :label="t('rules.fieldContribution')">
      <USelect v-model="contributionValue" :items="contributionOptions" class="w-full" />
    </UFormField>
    <UFormField :label="t('rules.fieldRepayment')">
      <USelect v-model="repaymentValue" :items="repaymentOptions" class="w-full" />
    </UFormField>
    <p v-if="nothingSet" class="text-sm text-rust sm:col-span-2">{{ t('rules.setSomething') }}</p>
    <UFormField :label="t('rules.fieldAmountMin')" :hint="t('rules.amountHint')">
      <UInput v-model="form.state.form.amount_min" type="number" step="0.01" class="w-full" />
    </UFormField>
    <UFormField :label="t('rules.fieldAmountMax')">
      <UInput v-model="form.state.form.amount_max" type="number" step="0.01" class="w-full" />
    </UFormField>
    <UFormField :label="t('rules.fieldAccount')">
      <USelect v-model="accountValue" :items="accountOptions" class="w-full" />
    </UFormField>
    <UFormField :label="t('rules.fieldEnabled')">
      <UCheckbox v-model="form.state.form.enabled" :label="t('rules.enabledLabel')" />
    </UFormField>
  </EntityFormModal>
</template>
