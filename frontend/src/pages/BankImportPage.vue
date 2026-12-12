<script setup lang="ts">
import { computed, onUnmounted, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { onBeforeRouteLeave, useRoute, useRouter } from 'vue-router'
import { useCashAccounts } from '../composables/useCashAccounts'
import { useCategories } from '../composables/useCategories'
import { importPage } from '../lib/importHub'
import { useImportFlowStore } from '../stores/importFlow'
import ImportColumnsStep from '../components/cashflow/import/ImportColumnsStep.vue'
import ImportFileStep from '../components/cashflow/import/ImportFileStep.vue'
import ImportReviewStep from '../components/cashflow/import/ImportReviewStep.vue'
import ImportSavedStep from '../components/cashflow/import/ImportSavedStep.vue'
import ImportSteps from '../components/cashflow/import/ImportSteps.vue'

// Import › a bank file, in steps, as the Import artboards draw them — File chosen, Columns (CSV
// only), Review, Saved. The file stays in memory for the flow only: Cancel, leaving the page or
// reloading it drops it, and nothing is saved before Save. ?account=… preselects the account; a
// file chosen on the Import page arrives with its account, and is read straight away.
const { t } = useI18n()
const route = useRoute()
const router = useRouter()
const flow = useImportFlowStore()
const accounts = useCashAccounts()
useCategories()

const account = computed(() => accounts.value.find((a) => a.id === flow.accountId) ?? null)

// The account: the one asked for, or the only cash account. Accounts may still be loading.
let settled = false
watch(
  accounts,
  (list) => {
    if (settled || !list.length) return
    settled = true
    const asked = Number(route.query.account)
    if (flow.accountId === null && list.some((a) => a.id === asked)) flow.accountId = asked
    if (flow.accountId === null && list.length === 1) flow.accountId = list[0].id
    // Arriving with a file and its account (chosen on the Import page): read it.
    if (flow.file && flow.accountId !== null && flow.step === 'file') flow.read()
  },
  { immediate: true },
)

// Leaving the flow, by any way, drops the file.
onBeforeRouteLeave(() => flow.reset())
onUnmounted(() => flow.reset())

function cancel() {
  router.push(importPage({ kind: 'bank' }))
}

const heading = computed(() => {
  switch (flow.step) {
    case 'columns':
      return { title: t('importFlow.columnsTitle'), intro: t('importFlow.columnsIntro', { account: account.value?.name ?? '' }) }
    case 'review':
      return { title: t('importFlow.reviewTitle'), intro: t('importFlow.reviewIntro', { account: account.value?.name ?? '' }) }
    case 'saved':
      return { title: t('importFlow.savedHeading'), intro: '' }
    default:
      return { title: t('importFlow.fileHeading'), intro: t('importFlow.fileIntro') }
  }
})
</script>

<template>
  <div class="flex flex-col gap-6">
    <div>
      <RouterLink :to="importPage()" class="text-sm font-bold text-primary no-underline hover:text-(--app-link-hover)">
        ← {{ t('importHub.title') }}
      </RouterLink>
      <h1 class="mt-2.5 text-[32px] leading-[1.15] font-extrabold tracking-[-0.02em] sm:text-[40px]">{{ heading.title }}</h1>
      <p v-if="heading.intro" class="mt-1.5 text-[15px] text-muted">
        <span v-if="flow.file && flow.step === 'columns'" class="font-mono text-highlighted">{{ flow.file.name }}</span>
        {{ heading.intro }}
      </p>
    </div>

    <ImportSteps :step="flow.step" :format="flow.format" />

    <ImportFileStep v-if="flow.step === 'file'" :accounts="accounts" @cancel="cancel" />
    <ImportColumnsStep
      v-else-if="flow.step === 'columns'"
      :account-name="account?.name ?? ''"
      :currency="account?.currency"
      @cancel="cancel"
    />
    <ImportReviewStep v-else-if="flow.step === 'review' && account" :account="account" :currency="account.currency" @cancel="cancel" />
    <ImportSavedStep v-else-if="flow.step === 'saved' && flow.saved" :saved="flow.saved" :account-name="account?.name ?? ''" />
  </div>
</template>
