<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { LABEL_OPERATORS, type Account, type Rule, type RuleCreate } from '../../api/types'
import { useCrudForm } from '../../composables/useCrudForm'
import { useCategoriesStore } from '../../stores/categories'
import EntityFormModal from '../EntityFormModal.vue'
import CategoryPicker from './CategoryPicker.vue'

const props = defineProps<{ accounts: Account[] }>()

const { t } = useI18n()
const categoriesStore = useCategoriesStore()

const ANY_ACCOUNT = -1

const form = useCrudForm<Rule, RuleCreate>({
  entityKey: 'rule',
  createDefaults: () => ({
    label_operator: 'contains',
    label_value: '',
    amount_min: null,
    amount_max: null,
    account_id: null,
    category_id: categoriesStore.categories[0]?.id ?? 0,
    enabled: true,
  }),
  toFormValues: (rule) => ({
    label_operator: rule.label_operator,
    label_value: rule.label_value,
    amount_min: rule.amount_min,
    amount_max: rule.amount_max,
    account_id: rule.account_id,
    category_id: rule.category_id,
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
    @submit="form.submit()"
  >
    <UFormField :label="t('rules.fieldLabel')">
      <USelect v-model="form.state.form.label_operator" :items="operatorOptions" class="w-full" />
    </UFormField>
    <UFormField :label="t('rules.fieldValue')" :hint="form.state.form.label_operator === 'regex' ? t('rules.regexHint') : undefined">
      <UInput v-model="form.state.form.label_value" required maxlength="200" class="w-full" />
    </UFormField>
    <UFormField :label="t('rules.fieldCategory')" class="sm:col-span-2">
      <CategoryPicker v-model="form.state.form.category_id as number | null" required class="w-full" />
    </UFormField>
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
