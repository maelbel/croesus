<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useToast } from '@nuxt/ui/composables'
import type { Account, Rule, RuleTestResult } from '../../api/types'
import { useCategoriesStore } from '../../stores/categories'
import { usePayeesStore } from '../../stores/payees'
import { useLiabilitiesStore } from '../../stores/liabilities'
import { useAccountsStore } from '../../stores/accounts'
import { useCashflowStore } from '../../stores/cashflow'
import { useDeleteAction } from '../../composables/useDeleteAction'
import { categoryPath } from '../../lib/categories'
import { errorMessage } from '../../lib/errors'
import { formatCurrency } from '../../lib/format'
import EllipsisMenu from '../EllipsisMenu.vue'
import RuleFormModal from './RuleFormModal.vue'

const props = defineProps<{ accounts: Account[] }>()

const { t, te } = useI18n()
const toast = useToast()
const categoriesStore = useCategoriesStore()
const payeesStore = usePayeesStore()
const liabilitiesStore = useLiabilitiesStore()
const allAccounts = computed(() => useAccountsStore().accounts)
const cashflowStore = useCashflowStore()
const remove = useDeleteAction('rule')

const ruleForm = ref<InstanceType<typeof RuleFormModal> | null>(null)
const accountsById = computed(() => new Map(props.accounts.map((account) => [account.id, account])))

function categoryLabel(id: number | null) {
  const category = id !== null ? categoriesStore.byId.get(id) : undefined
  return category ? categoryPath(category, categoriesStore.byId, t, te) : '—'
}

/** What a matching rule sets: "Food › Groceries", "payee Carrefour", or both. */
function outcome(rule: Rule): string {
  const parts = []
  if (rule.category_id !== null) parts.push(categoryLabel(rule.category_id))
  if (rule.payee_id !== null) parts.push(t('rules.setsPayee', { payee: payeesStore.byId.get(rule.payee_id)?.name ?? '—' }))
  if (rule.contribution_account_id !== null) {
    const name = allAccounts.value.find((a) => a.id === rule.contribution_account_id)?.name ?? '—'
    parts.push(t('allocations.contributionTo', { name }))
  }
  if (rule.repayment_liability_id !== null) {
    const name = liabilitiesStore.liabilities.find((l) => l.id === rule.repayment_liability_id)?.name ?? '—'
    parts.push(t('allocations.repaymentOf', { name }))
  }
  return parts.join(' · ')
}

function describe(rule: Rule) {
  return t(`rules.describe_${rule.label_operator}`, { value: rule.label_value })
}

function conditions(rule: Rule): string[] {
  const parts: string[] = []
  if (rule.amount_min !== null) parts.push(t('rules.fromAmount', { amount: formatCurrency(rule.amount_min) }))
  if (rule.amount_max !== null) parts.push(t('rules.toAmount', { amount: formatCurrency(rule.amount_max) }))
  if (rule.account_id !== null) parts.push(accountsById.value.get(rule.account_id)?.name ?? '—')
  return parts
}

async function run(action: () => Promise<unknown>) {
  try {
    await action()
  } catch (error) {
    toast.add({ title: t('entities.rule.saveError'), description: errorMessage(error), color: 'rust' })
  }
}

function menu(rule: Rule, index: number) {
  return [
    { label: t('common.edit'), icon: 'i-lucide-pencil', onSelect: () => ruleForm.value?.openEdit(rule) },
    ...(index > 0 ? [{ label: t('rules.moveUp'), icon: 'i-lucide-arrow-up', onSelect: () => run(() => categoriesStore.moveRule(rule.id, -1)) }] : []),
    ...(index < categoriesStore.rules.length - 1
      ? [{ label: t('rules.moveDown'), icon: 'i-lucide-arrow-down', onSelect: () => run(() => categoriesStore.moveRule(rule.id, 1)) }]
      : []),
    {
      label: t('common.delete'),
      icon: 'i-lucide-trash-2',
      color: 'rust' as const,
      onSelect: () => remove(t('rules.deleteConfirm', { rule: describe(rule) }), () => categoriesStore.deleteRule(rule.id)),
    },
  ]
}

const applying = ref(false)
async function applyToPast() {
  applying.value = true
  try {
    const changed = await categoriesStore.applyRules()
    await cashflowStore.refreshAfterCategorizing()
    toast.add({ title: t('rules.applied', { count: changed }, changed), color: 'primary' })
  } catch (error) {
    toast.add({ title: t('rules.applyFailed'), description: errorMessage(error), color: 'rust' })
  } finally {
    applying.value = false
  }
}

// "Try a bank label": which rule, and so which category, a label would get.
const testLabel = ref('')
const testAmount = ref('')
const testResult = ref<RuleTestResult | null>(null)
async function runTest() {
  testResult.value = testLabel.value.trim() ? await categoriesStore.testLabel(testLabel.value.trim(), testAmount.value) : null
}
const testedRule = computed(() => categoriesStore.rules.find((rule) => rule.id === testResult.value?.rule_id))
</script>

<template>
  <section class="flex flex-col gap-3">
    <RuleFormModal ref="ruleForm" :accounts="accounts" />

    <div class="flex flex-wrap items-center justify-between gap-3">
      <div class="flex flex-col">
        <h2 class="text-lg font-bold">{{ t('rules.title') }}</h2>
        <span class="text-sm text-muted">{{ t('rules.description') }}</span>
      </div>
      <div class="flex gap-2">
        <UButton size="sm" variant="outline" color="neutral" icon="i-lucide-refresh-cw" :loading="applying" @click="applyToPast">
          {{ t('rules.applyToPast') }}
        </UButton>
        <UButton size="sm" icon="i-lucide-plus" @click="ruleForm?.openCreate()">{{ t('rules.addTitle') }}</UButton>
      </div>
    </div>

    <ol v-if="categoriesStore.rules.length" class="neu-surface flex flex-col divide-y divide-default bg-default">
      <li v-for="(rule, index) in categoriesStore.rules" :key="rule.id" class="flex items-center gap-3 px-4 py-2.5" :class="rule.enabled ? '' : 'opacity-60'">
        <span class="w-6 flex-none text-sm text-muted">{{ index + 1 }}.</span>
        <span class="flex min-w-0 flex-1 flex-col gap-0.5">
          <span class="truncate text-[15px]">
            {{ describe(rule) }} <UIcon name="i-lucide-arrow-right" class="align-middle text-muted" />
            <b>{{ outcome(rule) }}</b>
          </span>
          <span v-if="conditions(rule).length" class="truncate text-xs text-muted">{{ conditions(rule).join(' · ') }}</span>
        </span>
        <USwitch
          :model-value="rule.enabled"
          size="sm"
          :aria-label="t('rules.enabledLabel')"
          @update:model-value="run(() => categoriesStore.updateRule(rule.id, { enabled: $event }))"
        />
        <EllipsisMenu :items="menu(rule, index)" size="xs" />
      </li>
    </ol>
    <UEmpty v-else icon="i-lucide-wand-sparkles" :title="t('rules.emptyTitle')" :description="t('rules.emptyDescription')" class="neu-inset" />

    <form class="neu-inset flex flex-wrap items-end gap-3 p-4" @submit.prevent="runTest">
      <UFormField :label="t('rules.testLabel')" class="min-w-56 flex-1">
        <UInput v-model="testLabel" :placeholder="t('rules.testPlaceholder')" class="w-full" />
      </UFormField>
      <UFormField :label="t('rules.testAmount')">
        <UInput v-model="testAmount" type="number" step="0.01" class="w-32" />
      </UFormField>
      <UButton type="submit" variant="outline" color="neutral">{{ t('rules.test') }}</UButton>
      <p v-if="testResult" class="w-full text-sm">
        <template v-if="testedRule">{{ t('rules.testMatch', { rule: describe(testedRule), category: categoryLabel(testResult.category_id) }) }}</template>
        <template v-else-if="testResult.payee_id === null">{{ t('rules.testNoMatch') }}</template>
        <template v-if="testResult.payee_id !== null">
          {{ (testedRule ? ' · ' : '') + t('rules.setsPayee', { payee: payeesStore.byId.get(testResult.payee_id)?.name ?? '—' }) }}
        </template>
      </p>
    </form>
  </section>
</template>
