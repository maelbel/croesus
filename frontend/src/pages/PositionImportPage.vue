<script setup lang="ts">
import { computed, onUnmounted, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { onBeforeRouteLeave, useRouter } from 'vue-router'
import { useAccountsStore } from '../stores/accounts'
import { usePositionImportStore } from '../stores/positionImport'
import { canImportBrokerFiles } from '../lib/positionImport'
import { importPage } from '../lib/importHub'
import ImportSteps from '../components/cashflow/import/ImportSteps.vue'
import PositionColumnsStep from '../components/accounts/positionImport/PositionColumnsStep.vue'
import BrokerFileStep from '../components/accounts/brokerImport/BrokerFileStep.vue'
import PositionReviewStep from '../components/accounts/positionImport/PositionReviewStep.vue'
import PositionSavedStep from '../components/accounts/positionImport/PositionSavedStep.vue'

// An investment account's "Import positions": a broker's positions file in the import's steps —
// File chosen, Columns (CSV only), Review, Saved. The file stays in memory for the flow only:
// Cancel, leaving the page or reloading it drops it, and nothing is saved before Save.
const props = defineProps<{ id: string }>()

const { t } = useI18n()
const router = useRouter()
const accountsStore = useAccountsStore()
const flow = usePositionImportStore()

const account = computed(() => accountsStore.accounts.find((a) => a.id === Number(props.id)) ?? null)
const accountRoute = computed(() => ({ name: 'account', params: { id: props.id } }))

// A file chosen on the Import page arrives with its account: read it straight away. Otherwise
// (a reload, or a link) start with the file step.
watch(
  () => props.id,
  (id) => {
    if (flow.accountId !== Number(id)) flow.start(Number(id))
    else if (flow.file && flow.step === 'file') void flow.read()
  },
  { immediate: true },
)
// Not an account positions can be imported into (or not one at all, once accounts are loaded).
watch(account, (found) => {
  if (found && !canImportBrokerFiles(found)) router.replace(accountRoute.value)
})

onBeforeRouteLeave(() => flow.reset())
onUnmounted(() => flow.reset())

function cancel() {
  router.push(importPage({ account: Number(props.id), kind: 'positions' }))
}

const heading = computed(() => {
  const name = account.value?.name ?? ''
  switch (flow.step) {
    case 'columns':
      return { title: t('importFlow.columnsTitle'), intro: t('positionImport.columnsIntro', { account: name }) }
    case 'review':
      return { title: t('importFlow.reviewTitle'), intro: t('positionImport.reviewIntro', { account: name }) }
    case 'saved':
      return { title: t('importFlow.savedHeading'), intro: '' }
    default:
      return { title: t('positionImport.fileHeading'), intro: t('positionImport.fileIntro', { account: name }) }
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

    <BrokerFileStep
      v-if="flow.step === 'file'"
      v-model:file="flow.file"
      :busy="flow.busy"
      :error="flow.error"
      :drop-title="t('positionImport.dropTitle')"
      :drop-hint="t('positionImport.dropHint')"
      :hint="t('positionImport.fileHint')"
      @continue="flow.read()"
      @cancel="cancel"
    />
    <PositionColumnsStep v-else-if="flow.step === 'columns'" :account-name="account?.name ?? ''" :currency="account?.currency" @cancel="cancel" />
    <PositionReviewStep v-else-if="flow.step === 'review' && account" :account="account" @cancel="cancel" />
    <PositionSavedStep v-else-if="flow.step === 'saved' && flow.saved" :saved="flow.saved" :account-name="account?.name ?? ''" />
  </div>
</template>
