<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useToast } from '@nuxt/ui/composables'
import type { Account, Transaction } from '../../api/types'
import { envelopeForCategory, isOwnMove } from '../../lib/cashflow'
import { categoryPath } from '../../lib/categories'
import { errorMessage } from '../../lib/errors'
import { formatDate, formatSignedCurrency } from '../../lib/format'
import { useCashflowStore } from '../../stores/cashflow'
import { useCategoriesStore } from '../../stores/categories'
import { useEnvelopesStore } from '../../stores/envelopes'
import { usePayeesStore } from '../../stores/payees'
import { useRuleOffer } from '../../composables/useRuleOffer'
import { useTransactionLinks } from '../../composables/useTransactionLinks'
import CategoryPicker from './CategoryPicker.vue'
import type { AllocationKind } from './AllocationModal.vue'

// Everything about one transaction, next to the list (or in a slide-over on narrow screens): its
// figures and bank label, its category and envelope, "Make it a rule?", where else it shows up,
// and what can be done with it (what the list's ⋯ menu used to hold).
const props = defineProps<{
  transaction: Transaction
  accounts: Account[]
  /** Every loaded transaction, to find the other side of a transfer. */
  lookup: Transaction[]
}>()

const emit = defineEmits<{
  edit: [transaction: Transaction]
  remove: [transaction: Transaction]
  pair: [transaction: Transaction]
  unpair: [transaction: Transaction]
  allocate: [transaction: Transaction, kind: AllocationKind]
  unallocate: [transaction: Transaction, kind: AllocationKind]
}>()

const { t, te } = useI18n()
const toast = useToast()
const cashflowStore = useCashflowStore()
const categoriesStore = useCategoriesStore()
const envelopesStore = useEnvelopesStore()
const payeesStore = usePayeesStore()

const account = computed(() => props.accounts.find((item) => item.id === props.transaction.account_id))
const amount = computed(() => Number(props.transaction.amount))
const payeeName = computed(() => {
  const payee = props.transaction.payee_id !== null ? payeesStore.byId.get(props.transaction.payee_id) : undefined
  return payee?.name ?? props.transaction.label_clean
})
const ownMove = computed(() => isOwnMove(props.transaction))
const envelope = computed(() =>
  envelopeForCategory(
    props.transaction.category_id,
    (id) => categoriesStore.byId.get(id)?.parent_id ?? null,
    envelopesStore.envelopes,
  ),
)
const links = useTransactionLinks(() => props.transaction, () => props.lookup)

// --- Category and "Make it a rule?" ---

const { offer, pick, justThisOne, createRule, preview } = useRuleOffer(() => props.transaction)
const saving = ref(false)
const ruleCount = ref<number | null>(null)
const offerCategory = computed(() => {
  const category = offer.value ? categoriesStore.byId.get(offer.value.categoryId) : undefined
  return category ? categoryPath(category, categoriesStore.byId, t, te) : ''
})

watch(
  offer,
  async (current) => {
    ruleCount.value = null
    if (!current) return
    try {
      const count = await preview(current)
      if (offer.value === current) ruleCount.value = count
    } catch {
      // The count is a hint: the offer stands without it.
    }
  },
  { immediate: true },
)

async function run(action: () => Promise<unknown>, failure: string) {
  saving.value = true
  try {
    await action()
  } catch (error) {
    toast.add({ title: t(failure), description: errorMessage(error), color: 'rust' })
  } finally {
    saving.value = false
  }
}

const pickCategory = (categoryId: number | null) => run(() => pick(categoryId), 'entities.transaction.saveError')
const keepJustThisOne = () => run(justThisOne, 'entities.transaction.saveError')
const makeRule = () =>
  run(async () => {
    const changed = await createRule()
    toast.add({ title: t('panel.rule.applied', { count: changed }, changed), color: 'primary' })
  }, 'panel.rule.failed')

// --- Note ---

const editingNote = ref(false)
const note = ref('')
watch(
  () => props.transaction.id,
  () => (editingNote.value = false),
)

function startNote() {
  note.value = props.transaction.note ?? ''
  editingNote.value = true
}

const saveNote = () =>
  run(async () => {
    await cashflowStore.updateTransaction(props.transaction.id, { note: note.value.trim() || null })
    editingNote.value = false
  }, 'entities.transaction.saveError')

// --- What it is: transfer, contribution, repayment (the old ⋯ menu's other actions) ---

const kindActions = computed(() => {
  const tx = props.transaction
  const actions = [
    tx.transfer_with == null
      ? { key: 'pair', label: t('transfers.markAsTransfer'), icon: 'i-lucide-arrow-left-right', onClick: () => emit('pair', tx) }
      : { key: 'unpair', label: t('transfers.notATransfer'), icon: 'i-lucide-unlink', onClick: () => emit('unpair', tx) },
  ]
  // Only a debit that isn't a transfer can pay into an investment or repay a loan.
  if (amount.value < 0 && tx.transfer_with == null) {
    actions.push(
      tx.contribution_to == null
        ? { key: 'contribution', label: t('allocations.markContribution'), icon: 'i-lucide-piggy-bank', onClick: () => emit('allocate', tx, 'contribution') }
        : { key: 'contribution', label: t('allocations.unmarkContribution'), icon: 'i-lucide-unlink', onClick: () => emit('unallocate', tx, 'contribution') },
      tx.repayment_of == null
        ? { key: 'repayment', label: t('allocations.markRepayment'), icon: 'i-lucide-landmark', onClick: () => emit('allocate', tx, 'repayment') }
        : { key: 'repayment', label: t('allocations.unmarkRepayment'), icon: 'i-lucide-unlink', onClick: () => emit('unallocate', tx, 'repayment') },
    )
  }
  return actions
})
</script>

<template>
  <div class="flex flex-col gap-5">
    <div>
      <p class="text-[13px] text-muted">{{ formatDate(transaction.date) }} · {{ account?.name ?? '…' }}</p>
      <p class="mt-1.5 text-[32px] leading-tight font-extrabold" :class="amount > 0 ? 'text-primary' : 'text-highlighted'">
        {{ formatSignedCurrency(amount, account?.currency) }}
      </p>
      <p class="mt-1 text-lg font-bold break-words">{{ payeeName }}</p>
    </div>

    <div>
      <h3 class="mb-1.5 text-xs font-bold tracking-wider text-muted uppercase">{{ t('panel.bankLabel') }}</h3>
      <!-- Bank text is untrusted: always rendered as plain text, never as HTML. -->
      <p class="rounded-[10px] bg-default px-3 py-2.5 ring-1 ring-default font-mono text-[13px] break-words text-toned">{{ transaction.label }}</p>
    </div>

    <div class="grid grid-cols-2 gap-3">
      <UFormField :label="t('cashflow.columnCategory')" :ui="{ label: 'text-xs font-bold tracking-wider text-muted uppercase' }">
        <p v-if="ownMove" class="flex min-h-11 items-center text-sm text-muted">{{ t('panel.noCategoryNeeded') }}</p>
        <CategoryPicker
          v-else
          :model-value="transaction.category_id"
          size="md"
          class="w-full min-w-0"
          :disabled="saving"
          @update:model-value="pickCategory"
        />
      </UFormField>
      <UFormField :label="t('panel.envelope')" :ui="{ label: 'text-xs font-bold tracking-wider text-muted uppercase' }">
        <UButton
          v-if="envelope"
          :to="{ name: 'envelope', params: { id: envelope.id } }"
          color="neutral"
          variant="outline"
          size="sm"
          trailing-icon="i-lucide-chevron-right"
          class="w-full justify-between bg-accented font-bold"
          :title="t('panel.envelopeHint')"
        >
          <span class="truncate">{{ envelope.name }}</span>
        </UButton>
        <p v-else class="flex min-h-11 items-center text-sm text-muted">—</p>
      </UFormField>
    </div>

    <UAlert
      v-if="offer"
      color="primary"
      variant="subtle"
      :title="t('panel.rule.title')"
      :ui="{ root: 'rounded-[14px] border border-dashed border-primary/45 ring-0', title: 'font-extrabold' }"
      :actions="[
        { label: t('panel.rule.create'), color: 'primary', size: 'lg', class: 'rounded-full', loading: saving, onClick: makeRule },
        { label: t('panel.rule.justThisOne'), color: 'neutral', variant: 'outline', size: 'lg', class: 'rounded-full', disabled: saving, onClick: keepJustThisOne },
      ]"
      orientation="vertical"
    >
      <template #description>
        <span v-if="offer.source === 'assistant'" class="mb-1 flex items-center gap-1 text-xs font-bold">
          <UIcon name="i-lucide-sparkles" />{{ t('panel.rule.suggested') }}
        </span>
        <i18n-t keypath="panel.rule.text" tag="span" class="text-sm text-toned">
          <template #text><strong class="font-mono text-[13px] text-highlighted">{{ offer.text }}</strong></template>
          <template #category>{{ offerCategory }}</template>
        </i18n-t>
        <span v-if="ruleCount !== null" class="text-sm text-toned">
          {{ ' ' + t('panel.rule.count', { count: ruleCount }, ruleCount) }}
        </span>
      </template>
    </UAlert>

    <div>
      <h3 class="mb-2 text-xs font-bold tracking-wider text-muted uppercase">{{ t('panel.links.title') }}</h3>
      <ul v-if="links.length" class="flex flex-col gap-2">
        <li v-for="link in links" :key="link.key">
          <ULink :to="link.to" class="flex min-h-11 items-center gap-3 rounded-xl bg-accented px-3 py-2.5 text-default hover:ring-1 hover:ring-primary/40">
            <UIcon :name="link.icon" class="size-[18px] flex-none text-primary" />
            <span class="min-w-0 flex-1">
              <span class="block truncate text-sm font-bold">{{ link.label }}</span>
              <span class="block truncate text-xs text-muted">{{ link.meta }}</span>
            </span>
            <UIcon name="i-lucide-chevron-right" class="flex-none text-muted" />
          </ULink>
        </li>
      </ul>
      <p v-else class="text-sm text-muted">{{ t('panel.links.none') }}</p>
      <div class="mt-2 flex flex-wrap gap-1">
        <UButton
          v-for="action in kindActions"
          :key="action.key"
          :icon="action.icon"
          :label="action.label"
          color="neutral"
          variant="ghost"
          size="sm"
          @click="action.onClick"
        />
      </div>
    </div>

    <div v-if="editingNote" class="flex flex-col gap-2">
      <UFormField :label="t('cashflow.fieldNote')">
        <UTextarea v-model="note" :rows="3" autoresize autofocus class="w-full" />
      </UFormField>
      <div class="flex gap-2">
        <UButton :label="t('common.save')" :loading="saving" @click="saveNote" />
        <UButton :label="t('common.cancel')" color="neutral" variant="ghost" @click="editingNote = false" />
      </div>
    </div>
    <div v-else-if="transaction.note">
      <h3 class="mb-1.5 text-xs font-bold tracking-wider text-muted uppercase">{{ t('cashflow.fieldNote') }}</h3>
      <p class="text-sm break-words whitespace-pre-line">{{ transaction.note }}</p>
    </div>

    <div class="flex flex-wrap gap-2 border-t border-default pt-4">
      <UButton :label="t('common.edit')" icon="i-lucide-pencil" color="neutral" variant="outline" class="rounded-full" @click="emit('edit', transaction)" />
      <UButton
        :label="transaction.note ? t('panel.editNote') : t('panel.addNote')"
        icon="i-lucide-sticky-note"
        color="neutral"
        variant="outline"
        class="rounded-full"
        @click="startNote"
      />
      <UButton :label="t('common.delete')" icon="i-lucide-trash-2" color="rust" variant="ghost" class="ml-auto rounded-full" @click="emit('remove', transaction)" />
    </div>
  </div>
</template>
