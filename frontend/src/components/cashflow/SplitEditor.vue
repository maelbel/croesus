<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useToast } from '@nuxt/ui/composables'
import type { Currency, Transaction } from '../../api/types'
import { errorMessage } from '../../lib/errors'
import { formatCurrency, formatSignedCurrency } from '../../lib/format'
import { canSaveSplit, leftToSplit, startingDrafts, toSplitParts, type SplitDraft } from '../../lib/splits'
import { useCashflowStore } from '../../stores/cashflow'
import CategoryPicker from './CategoryPicker.vue'

// Splitting one bank line across categories, as the artboard's state A draws it: one row per part
// (a category, an amount, ×), "+ Add a part", a line saying whether the parts add up, then Save
// split and Cancel. Amounts are typed without a sign; the transaction's is applied.
const props = defineProps<{ transaction: Transaction; currency?: Currency }>()
const emit = defineEmits<{ done: [] }>()

const { t } = useI18n()
const toast = useToast()
const cashflowStore = useCashflowStore()

const drafts = ref<SplitDraft[]>(startingDrafts(props.transaction))
const saving = ref(false)

const left = computed(() => leftToSplit(props.transaction, drafts.value))
const ready = computed(() => canSaveSplit(props.transaction, drafts.value))
const status = computed(() => {
  if (left.value === 0) return t('panel.split.addsUp', { amount: formatSignedCurrency(Number(props.transaction.amount), props.currency) })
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

// The panel's field and button looks (see TransactionPanel.vue).
const FIELD = 'min-h-11 !rounded-xl bg-accented px-3 py-0 text-sm leading-normal font-bold ring-accented'
const ACTION = 'min-h-11 px-4 py-0 text-[13px] leading-normal'
</script>

<template>
  <div class="flex flex-col gap-2">
    <!-- A p, as on the artboard: style.css resets heading margins, and this label sits 2px closer. -->
    <p class="-mb-0.5 text-xs leading-normal font-bold tracking-wider text-muted uppercase">{{ t('panel.split.title') }}</p>
    <div v-for="(draft, index) in drafts" :key="index" class="grid grid-cols-[minmax(0,1fr)_92px_44px] items-center gap-2">
      <CategoryPicker
        v-model="draft.categoryId"
        size="md"
        short
        class="w-full min-w-0"
        :ui="{ base: FIELD, trailingIcon: 'text-muted' }"
        :aria-label="t('panel.split.category', { n: index + 1 })"
      />
      <UInput
        v-model="draft.amount"
        inputmode="decimal"
        placeholder="0,00"
        :aria-label="t('panel.split.amount', { n: index + 1 })"
        :ui="{ base: 'min-h-11 rounded-xl bg-default px-3 text-right !text-[15px] font-bold ring-1 ring-accented' }"
      />
      <UButton
        icon="i-lucide-x"
        color="neutral"
        variant="ghost"
        class="size-11 justify-center text-muted"
        :disabled="drafts.length <= 2"
        :aria-label="t('panel.split.removePart', { n: index + 1 })"
        @click="drafts.splice(index, 1)"
      />
    </div>
    <div class="flex items-center justify-between gap-2">
      <UButton
        :label="t('panel.split.addPart')"
        color="primary"
        variant="link"
        class="min-h-11 px-0 py-0 text-[13px] font-bold"
        @click="addPart"
      />
      <p role="status" class="text-[13px] font-bold" :class="left === 0 ? 'text-primary' : 'text-warning'">{{ status }}</p>
    </div>
    <div class="flex flex-wrap gap-2">
      <UButton :label="t('panel.split.save')" color="primary" :class="[ACTION, 'font-extrabold']" :disabled="!ready" :loading="saving" @click="save" />
      <UButton :label="t('common.cancel')" color="neutral" variant="outline" :class="[ACTION, 'border border-accented bg-transparent font-bold ring-0']" @click="emit('done')" />
      <!-- Not on the artboard: undoing a split has to live somewhere, and only an existing split has it. -->
      <UButton
        v-if="transaction.splits.length"
        :label="t('panel.split.remove')"
        color="rust"
        variant="ghost"
        :class="[ACTION, 'ml-auto font-bold']"
        :disabled="saving"
        @click="unsplit"
      />
    </div>
  </div>
</template>
