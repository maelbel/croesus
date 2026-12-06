<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useToast } from '@nuxt/ui/composables'
import type { Currency, Transaction } from '../../api/types'
import { errorMessage } from '../../lib/errors'
import { formatCurrency } from '../../lib/format'
import { canSaveSplit, leftToSplit, startingDrafts, toSplitParts, type SplitDraft } from '../../lib/splits'
import { useCashflowStore } from '../../stores/cashflow'
import CategoryPicker from './CategoryPicker.vue'

// Splitting one bank line across categories, inside the transaction's panel: one row per part (a
// category and an amount), what's left to give a part, and Save once the parts add up to the bank
// amount. Amounts are typed without a sign; the transaction's is applied.
const props = defineProps<{ transaction: Transaction; currency?: Currency }>()
const emit = defineEmits<{ done: [] }>()

const { t } = useI18n()
const toast = useToast()
const cashflowStore = useCashflowStore()

const drafts = ref<SplitDraft[]>(startingDrafts(props.transaction))
const saving = ref(false)

const left = computed(() => leftToSplit(props.transaction, drafts.value))
const ready = computed(() => canSaveSplit(props.transaction, drafts.value))
const leftText = computed(() => {
  if (left.value === 0) return t('panel.split.balanced')
  const amount = formatCurrency(Math.abs(left.value) / 100, props.currency)
  return left.value > 0 ? t('panel.split.left', { amount }) : t('panel.split.over', { amount })
})

function addPart() {
  // The new row starts with what's left, so the parts add up straight away.
  drafts.value.push({ categoryId: null, amount: left.value > 0 ? (left.value / 100).toFixed(2) : '' })
}

async function run(action: () => Promise<unknown>) {
  saving.value = true
  try {
    await action()
    emit('done')
  } catch (error) {
    toast.add({ title: t('panel.split.failed'), description: errorMessage(error), color: 'rust' })
  } finally {
    saving.value = false
  }
}

const save = () => run(() => cashflowStore.splitTransaction(props.transaction.id, toSplitParts(props.transaction, drafts.value)))
const unsplit = () => run(() => cashflowStore.removeSplit(props.transaction.id))

// The panel's field look (see TransactionPanel.vue).
const FIELD = 'min-h-11 !rounded-xl bg-accented px-3 py-0 text-sm leading-normal font-bold ring-accented'
const ACTION = 'min-h-11 px-4 py-0 text-[13px] leading-normal font-bold'
</script>

<template>
  <div class="flex flex-col gap-3">
    <h3 class="text-xs leading-normal font-bold tracking-wider text-muted uppercase">{{ t('panel.split.title') }}</h3>
    <div v-for="(draft, index) in drafts" :key="index" class="grid grid-cols-[minmax(0,1fr)_96px_auto] items-center gap-2">
      <CategoryPicker
        v-model="draft.categoryId"
        size="md"
        wrap
        class="w-full min-w-0"
        :ui="{ base: FIELD, trailingIcon: 'text-muted' }"
        :aria-label="t('panel.split.category', { n: index + 1 })"
      />
      <UInput
        v-model="draft.amount"
        inputmode="decimal"
        :placeholder="'0.00'"
        :aria-label="t('panel.split.amount', { n: index + 1 })"
        :ui="{ base: 'min-h-11 rounded-xl text-right text-sm font-bold' }"
      />
      <UButton
        icon="i-lucide-x"
        color="neutral"
        variant="ghost"
        :disabled="drafts.length <= 2"
        :aria-label="t('panel.split.removePart', { n: index + 1 })"
        @click="drafts.splice(index, 1)"
      />
    </div>
    <div class="flex flex-wrap items-center justify-between gap-2">
      <UButton :label="t('panel.split.addPart')" icon="i-lucide-plus" color="neutral" variant="ghost" :class="ACTION" @click="addPart" />
      <span class="text-sm font-bold" :class="left === 0 ? 'text-primary' : 'text-warning'" role="status">{{ leftText }}</span>
    </div>
    <div class="flex flex-wrap gap-2">
      <UButton :label="t('panel.split.save')" color="primary" :class="ACTION" :disabled="!ready" :loading="saving" @click="save" />
      <UButton :label="t('common.cancel')" color="neutral" variant="outline" :class="ACTION" @click="emit('done')" />
      <UButton
        v-if="transaction.splits.length"
        :label="t('panel.split.remove')"
        color="rust"
        variant="ghost"
        :class="[ACTION, 'ml-auto']"
        :disabled="saving"
        @click="unsplit"
      />
    </div>
  </div>
</template>
