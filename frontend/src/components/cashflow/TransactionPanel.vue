<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useToast } from '@nuxt/ui/composables'
import type { Account, Transaction } from '../../api/types'
import { envelopesForCategories, isOwnMove } from '../../lib/cashflow'
import { categoryPath } from '../../lib/categories'
import { errorMessage } from '../../lib/errors'
import { formatCurrency, formatDayHeading, formatSignedCurrency } from '../../lib/format'
import { useCashflowStore } from '../../stores/cashflow'
import { useCategoriesStore } from '../../stores/categories'
import { useEnvelopesStore } from '../../stores/envelopes'
import { usePayeesStore } from '../../stores/payees'
import { useRuleOffer } from '../../composables/useRuleOffer'
import { useTransactionLinks } from '../../composables/useTransactionLinks'
import CategoryPicker from './CategoryPicker.vue'
import SplitEditor from './SplitEditor.vue'
import type { AllocationKind } from './AllocationModal.vue'

// Everything about one transaction, next to the list (or in a slide-over on narrow screens): its
// figures and bank label, its category (or its parts, when split) and envelope, "Make it a rule?",
// where else it shows up, and what can be done with it: split it, note it, and what the list's ⋯
// menu used to hold.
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
const split = computed(() => props.transaction.splits.length > 0)
// A split transaction's parts may fill several envelopes.
const envelopes = computed(() =>
  envelopesForCategories(
    split.value ? props.transaction.splits.map((part) => part.category_id) : [props.transaction.category_id],
    (id) => categoriesStore.byId.get(id)?.parent_id ?? null,
    envelopesStore.envelopes,
  ),
)
const envelope = computed(() => (envelopes.value.length === 1 ? envelopes.value[0] : undefined))
const partName = (categoryId: number | null) => {
  const category = categoryId !== null ? categoriesStore.byId.get(categoryId) : undefined
  return category ? categoryPath(category, categoriesStore.byId, t, te) : t('categories.none')
}
const links = useTransactionLinks(() => props.transaction, () => props.lookup)

// The design's field look (44px, raised background), and its 44px text buttons. style.css rounds every
// Nuxt UI button into a pill, hence the important radius on fields.
const FIELD = 'min-h-11 !rounded-xl bg-accented px-3 py-0 text-sm leading-normal font-bold ring-accented'
const FIELD_LABEL = 'text-xs leading-normal font-bold tracking-wider text-muted uppercase'
const ACTION = 'min-h-11 px-4 py-0 text-[13px] leading-normal font-bold'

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

// --- Split and note ---

const editingSplit = ref(false)
const editingNote = ref(false)
const note = ref('')
watch(
  () => props.transaction.id,
  () => {
    editingNote.value = false
    editingSplit.value = false
  },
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

// --- More: Edit, and what it is (transfer, contribution, repayment): the old ⋯ menu's other actions ---

const moreItems = computed(() => {
  const tx = props.transaction
  const actions = [
    { label: t('common.edit'), icon: 'i-lucide-pencil', onSelect: () => emit('edit', tx) },
    tx.transfer_with == null
      ? { label: t('transfers.markAsTransfer'), icon: 'i-lucide-arrow-left-right', onSelect: () => emit('pair', tx) }
      : { label: t('transfers.notATransfer'), icon: 'i-lucide-unlink', onSelect: () => emit('unpair', tx) },
  ]
  // Only a debit that isn't a transfer can pay into an investment or repay a loan.
  if (amount.value < 0 && tx.transfer_with == null) {
    actions.push(
      tx.contribution_to == null
        ? { label: t('allocations.markContribution'), icon: 'i-lucide-piggy-bank', onSelect: () => emit('allocate', tx, 'contribution') }
        : { label: t('allocations.unmarkContribution'), icon: 'i-lucide-unlink', onSelect: () => emit('unallocate', tx, 'contribution') },
      tx.repayment_of == null
        ? { label: t('allocations.markRepayment'), icon: 'i-lucide-landmark', onSelect: () => emit('allocate', tx, 'repayment') }
        : { label: t('allocations.unmarkRepayment'), icon: 'i-lucide-unlink', onSelect: () => emit('unallocate', tx, 'repayment') },
    )
  }
  return actions
})
</script>

<template>
  <!-- The design's spacing: 20px between sections, 6px under a label, 8px between links, line height 1.5. -->
  <div class="flex flex-col gap-5 leading-normal">
    <div>
      <p class="text-[13px] text-muted">{{ formatDayHeading(transaction.date) }} · {{ account?.name ?? '…' }}</p>
      <p class="mt-1.5 text-[32px] leading-[1.1] font-extrabold" :class="amount > 0 ? 'text-primary' : 'text-highlighted'">
        {{ formatSignedCurrency(amount, account?.currency) }}
      </p>
      <p class="mt-1 text-lg leading-normal font-bold break-words">{{ payeeName }}</p>
    </div>

    <div class="flex flex-col gap-1.5">
      <h3 class="text-xs leading-normal font-bold tracking-wider text-muted uppercase">{{ t('panel.bankLabel') }}</h3>
      <!-- Bank text is untrusted: always rendered as plain text, never as HTML. -->
      <p class="rounded-[10px] bg-default px-3 py-2.5 font-mono text-[13px] break-words text-toned">{{ transaction.label }}</p>
    </div>

    <div class="grid grid-cols-2 gap-3">
      <UFormField :label="t('cashflow.columnCategory')" :ui="{ label: FIELD_LABEL, container: 'mt-1.5' }">
        <p v-if="ownMove" class="flex min-h-11 items-center text-sm text-muted">{{ t('panel.noCategoryNeeded') }}</p>
        <!-- While split (or being split), the parts below say the categories: no single picker. -->
        <UButton
          v-else-if="split || editingSplit"
          color="neutral"
          variant="outline"
          trailing-icon="i-lucide-chevron-down"
          :class="[FIELD, 'w-full justify-between']"
          :ui="{ trailingIcon: 'text-muted' }"
          :disabled="editingSplit"
          @click="editingSplit = true"
        >
          <span class="line-clamp-2 text-left">
            {{ editingSplit ? t('panel.split.editing') : t('panel.split.summary', { count: transaction.splits.length }) }}
          </span>
        </UButton>
        <CategoryPicker
          v-else
          :model-value="transaction.category_id"
          :placeholder="transaction.category_id === null ? t('panel.chooseCategory') : undefined"
          empty-warning
          wrap
          size="md"
          class="w-full min-w-0"
          :ui="{ base: FIELD, trailingIcon: 'text-muted' }"
          :disabled="saving"
          @update:model-value="pickCategory"
        />
      </UFormField>
      <UFormField :label="t('panel.envelope')" :ui="{ label: FIELD_LABEL, container: 'mt-1.5' }">
        <UButton
          v-if="envelope"
          :to="{ name: 'envelope', params: { id: envelope.id } }"
          color="neutral"
          variant="outline"
          trailing-icon="i-lucide-chevron-right"
          :class="[FIELD, 'w-full justify-between']"
          :ui="{ trailingIcon: 'text-muted' }"
          :title="t('panel.envelopeHint')"
        >
          <span class="truncate">{{ envelope.name }}</span>
        </UButton>
        <p v-else-if="envelopes.length > 1" :class="[FIELD, 'flex w-full items-center rounded-xl ring-1 ring-accented']">
          {{ t('panel.envelopeCount', { count: envelopes.length }) }}
        </p>
        <p v-else :class="[FIELD, 'flex w-full items-center rounded-xl ring-1 ring-accented']">—</p>
      </UFormField>
    </div>

    <SplitEditor v-if="editingSplit" :transaction="transaction" :currency="account?.currency" @done="editingSplit = false" />
    <ul v-else-if="split" class="flex flex-col gap-1.5" :aria-label="t('panel.split.title')">
      <li v-for="(part, index) in transaction.splits" :key="index" class="flex justify-between gap-3 text-sm">
        <span class="min-w-0 truncate text-toned">{{ partName(part.category_id) }}</span>
        <span class="font-bold whitespace-nowrap">{{ formatCurrency(part.amount, account?.currency) }}</span>
      </li>
    </ul>

    <UAlert
      v-if="offer"
      color="primary"
      variant="subtle"
      :title="t('panel.rule.title')"
      :ui="{
        root: 'rounded-[14px] border border-dashed border-primary/45 p-4 ring-0',
        wrapper: 'gap-0',
        title: 'text-sm leading-normal font-extrabold',
        description: 'mt-1 text-sm leading-normal opacity-100',
        actions: 'mt-3 gap-2',
      }"
      :actions="[
        { label: t('panel.rule.create'), color: 'primary', class: ACTION, loading: saving, onClick: makeRule },
        {
          label: t('panel.rule.justThisOne'),
          color: 'neutral',
          variant: 'outline',
          class: [ACTION, 'bg-transparent'].join(' '),
          disabled: saving,
          onClick: keepJustThisOne,
        },
      ]"
      orientation="vertical"
    >
      <template #description>
        <span v-if="offer.source === 'assistant'" class="mb-1 flex items-center gap-1 text-xs font-bold">
          <UIcon name="i-lucide-sparkles" />{{ t('panel.rule.suggested') }}
        </span>
        <i18n-t keypath="panel.rule.text" tag="span" class="text-toned">
          <template #text><strong class="font-mono text-[13px] text-highlighted">{{ offer.text }}</strong></template>
          <template #category>{{ offerCategory }}</template>
        </i18n-t>
        <span v-if="ruleCount !== null" class="text-toned">{{ ' ' + t('panel.rule.count', { count: ruleCount }, ruleCount) }}</span>
      </template>
    </UAlert>

    <div class="flex flex-col gap-2">
      <h3 class="text-xs leading-normal font-bold tracking-wider text-muted uppercase">{{ t('panel.links.title') }}</h3>
      <ul v-if="links.length" class="flex flex-col gap-2">
        <li v-for="link in links" :key="link.key">
          <ULink :to="link.to" class="flex min-h-16 items-center gap-3 rounded-xl bg-accented px-3 py-2.5 text-default hover:ring-1 hover:ring-primary/40">
            <UIcon :name="link.icon" class="size-[18px] flex-none text-primary" />
            <span class="min-w-0 flex-1">
              <span class="block truncate text-sm leading-normal font-bold">{{ link.label }}</span>
              <span class="block truncate text-xs leading-normal text-muted">{{ link.meta }}</span>
            </span>
            <UIcon name="i-lucide-chevron-right" class="flex-none text-muted" />
          </ULink>
        </li>
      </ul>
      <p v-else class="text-sm text-muted">{{ t('panel.links.none') }}</p>
    </div>

    <div v-if="editingNote" class="flex flex-col gap-2">
      <UFormField :label="t('cashflow.fieldNote')" :ui="{ label: FIELD_LABEL, container: 'mt-1.5' }">
        <UTextarea v-model="note" :rows="3" autoresize autofocus class="w-full" />
      </UFormField>
      <div class="flex gap-2">
        <UButton :label="t('common.save')" :class="ACTION" :loading="saving" @click="saveNote" />
        <UButton :label="t('common.cancel')" color="neutral" variant="ghost" :class="ACTION" @click="editingNote = false" />
      </div>
    </div>
    <div v-else-if="transaction.note" class="flex flex-col gap-1.5">
      <h3 class="text-xs leading-normal font-bold tracking-wider text-muted uppercase">{{ t('cashflow.fieldNote') }}</h3>
      <p class="text-sm break-words whitespace-pre-line">{{ transaction.note }}</p>
    </div>

    <div class="flex flex-wrap gap-2 border-t border-default pt-4">
      <UButton
        v-if="!ownMove"
        :label="t('panel.split.action')"
        color="neutral"
        variant="outline"
        :class="[ACTION, 'px-3.5']"
        :disabled="editingSplit"
        @click="editingSplit = true"
      />
      <UButton
        :label="transaction.note ? t('panel.editNote') : t('panel.addNote')"
        color="neutral"
        variant="outline"
        :class="[ACTION, 'px-3.5']"
        @click="startNote"
      />
      <UDropdownMenu :items="moreItems" :content="{ side: 'bottom', align: 'start' }">
        <!-- Icon only: Split, Add note and Delete (the design's row) must still fit beside it. -->
        <UButton :aria-label="t('panel.more')" color="neutral" variant="outline" icon="i-lucide-ellipsis" :class="[ACTION, 'w-11 justify-center px-0']" />
      </UDropdownMenu>
      <UButton :label="t('common.delete')" color="rust" variant="ghost" :class="[ACTION, 'ml-auto px-3.5']" @click="emit('remove', transaction)" />
    </div>
  </div>
</template>
