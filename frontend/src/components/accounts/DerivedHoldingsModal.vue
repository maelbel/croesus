<script setup lang="ts">
import { computed, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useToast } from '@nuxt/ui/composables'
import type { Account } from '../../api/types'
import { errorMessage } from '../../lib/errors'
import { trimNumber } from '../../lib/positionImport'
import { useDerivedHoldingsStore } from '../../stores/derivedHoldings'
import HoldingChangesTable from './positionImport/HoldingChangesTable.vue'

// Before an account's holdings are computed from its operations: what they'd be against the
// current ones (added, changed, and those the ledger doesn't hold, which go). Confirming applies
// exactly that and turns the mode on.
const props = defineProps<{ account: Account; open: boolean }>()
const emit = defineEmits<{ close: [] }>()

const { t } = useI18n()
const toast = useToast()
const store = useDerivedHoldingsStore()

watch(
  () => [props.open, props.account.id] as const,
  async ([open, id]) => {
    if (!open) return
    try {
      await store.fetchPreview(id)
    } catch (error) {
      toast.add({ title: t('derivedHoldings.previewFailed'), description: errorMessage(error), color: 'rust' })
      emit('close')
    }
  },
  { immediate: true },
)

const preview = computed(() => store.preview)
const summary = computed(() => {
  const p = preview.value
  if (!p) return ''
  return [
    t('derivedHoldings.added', { count: p.added_count }, p.added_count),
    t('derivedHoldings.changed', { count: p.changed_count }, p.changed_count),
    t('derivedHoldings.unchanged', { count: p.unchanged_count }, p.unchanged_count),
    t('derivedHoldings.removed', { count: p.removed_count }, p.removed_count),
  ].join(' · ')
})

async function confirm() {
  try {
    await store.enable(props.account.id)
    toast.add({ title: t('derivedHoldings.enabled'), color: 'primary' })
    emit('close')
  } catch (error) {
    toast.add({ title: t('derivedHoldings.enableFailed'), description: errorMessage(error), color: 'rust' })
  }
}
</script>

<template>
  <UModal
    :open="open"
    :title="t('derivedHoldings.reviewTitle')"
    :description="t('derivedHoldings.reviewDescription')"
    :ui="{ content: 'sm:max-w-4xl' }"
    @update:open="!$event && emit('close')"
  >
    <template #body>
      <p v-if="store.loading || !preview" class="text-sm text-muted">{{ t('derivedHoldings.reading') }}</p>
      <p v-else-if="preview.operation_count === 0" class="text-sm text-muted">{{ t('derivedHoldings.noOperations') }}</p>
      <div v-else class="flex flex-col gap-4">
        <p class="text-sm font-semibold">{{ summary }}</p>
        <UAlert
          v-if="preview.incomplete.length"
          color="warning"
          variant="subtle"
          icon="i-lucide-triangle-alert"
          :title="t('derivedHoldings.incompleteTitle')"
          :description="t('derivedHoldings.incompleteHint', { names: preview.incomplete.join(', ') })"
        />
        <HoldingChangesTable v-if="preview.holdings.length" :holdings="preview.holdings" :currency="account.currency" />
        <p v-else class="text-sm text-muted">{{ t('derivedHoldings.nothingHeld') }}</p>
        <section v-if="preview.missing.length" aria-labelledby="derived-missing-title">
          <h3 id="derived-missing-title" class="text-sm font-extrabold">{{ t('derivedHoldings.missingTitle') }}</h3>
          <p class="mt-0.5 mb-2 text-[13px] text-muted">{{ t('derivedHoldings.missingHint') }}</p>
          <ul class="m-0 flex list-none flex-col gap-1 p-0 text-sm">
            <li v-for="missing in preview.missing" :key="missing.asset_id" data-missing>
              <span class="font-semibold">{{ missing.name }}</span>
              <span class="text-muted"> · {{ t('positionImport.quantityHeld', { quantity: trimNumber(missing.quantity) }) }}</span>
            </li>
          </ul>
        </section>
        <p class="text-[13px] text-muted">{{ t('derivedHoldings.whileOn') }}</p>
      </div>
    </template>
    <template #footer>
      <div class="flex w-full flex-wrap justify-end gap-2.5">
        <UButton variant="outline" color="neutral" class="min-h-11 rounded-full px-4.5" @click="emit('close')">{{ t('common.cancel') }}</UButton>
        <UButton
          class="min-h-11 rounded-full px-5 font-extrabold"
          :disabled="!preview || preview.operation_count === 0"
          :loading="store.busy"
          @click="confirm"
        >
          {{ t('derivedHoldings.confirm') }}
        </UButton>
      </div>
    </template>
  </UModal>
</template>
