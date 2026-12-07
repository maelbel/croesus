<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useToast } from '@nuxt/ui/composables'
import { useCategoriesStore } from '../../../stores/categories'
import { useCashflowStore } from '../../../stores/cashflow'
import { useEnvelopesStore } from '../../../stores/envelopes'
import { useCashAccounts } from '../../../composables/useCashAccounts'
import { usePageAction, useSecondaryPageAction } from '../../../composables/usePageAction'
import { usePageTitle } from '../../../composables/usePageTitle'
import { errorMessage } from '../../../lib/errors'
import { formatMonth } from '../../../lib/format'
import CategoriesManager from '../CategoriesManager.vue'
import RuleFormModal from '../RuleFormModal.vue'
import RuleTester from '../RuleTester.vue'
import RulesManager from '../RulesManager.vue'

// Cash flow › Categories & rules, as the artboard draws it: the categories with this month's
// totals on the left; the label tester above the rules on the right. Applying the rules and
// creating one sit in the page header.
const { t } = useI18n()
const toast = useToast()
const categoriesStore = useCategoriesStore()
const cashflowStore = useCashflowStore()
const envelopesStore = useEnvelopesStore()
const accounts = useCashAccounts()

const now = new Date()
const month = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-01`

const totals = ref(new Map<number | null, number>())
async function loadTotals() {
  totals.value = await categoriesStore.fetchTotals(month).catch(() => new Map())
}

onMounted(() => {
  loadTotals()
  categoriesStore.fetchMatches().catch(() => undefined)
  if (!envelopesStore.envelopes.length) envelopesStore.fetchAll().catch(() => undefined)
})
// A category deleted, or rules applied, moves transactions between categories.
watch(() => categoriesStore.categories, loadTotals)

const ruleForm = ref<InstanceType<typeof RuleFormModal> | null>(null)
const matchedRuleId = ref<number | null>(null)

const applying = ref(false)
async function applyToPast() {
  if (applying.value) return
  applying.value = true
  try {
    const changed = await categoriesStore.applyRules()
    await Promise.all([cashflowStore.refreshAfterCategorizing(), loadTotals()])
    toast.add({ title: t('rules.applied', { count: changed }, changed), color: 'primary' })
  } catch (error) {
    toast.add({ title: t('rules.applyFailed'), description: errorMessage(error), color: 'rust' })
  } finally {
    applying.value = false
  }
}

usePageTitle(
  () => t('categories.kicker', { month: formatMonth(month) }),
  () => t('categories.tab'),
)
useSecondaryPageAction(() => t('rules.applyToPast'), applyToPast)
usePageAction(() => t('rules.newRule'), () => ruleForm.value?.openCreate())
</script>

<template>
  <div class="flex flex-wrap items-start gap-5">
    <RuleFormModal ref="ruleForm" :accounts="accounts" />

    <CategoriesManager :totals="totals" />

    <div class="flex min-w-0 flex-[999_1_600px] flex-col gap-5">
      <RuleTester v-model:matched-rule-id="matchedRuleId" />
      <RulesManager :highlight-id="matchedRuleId" @edit="ruleForm?.openEdit($event)" />
    </div>
  </div>
</template>
