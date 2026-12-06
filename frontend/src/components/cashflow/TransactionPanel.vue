<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useToast } from '@nuxt/ui/composables'
import type { Account, Transaction } from '../../api/types'
import { envelopeForCategory, isOwnMove } from '../../lib/cashflow'
import { categoryName, categoryPath } from '../../lib/categories'
import { errorMessage } from '../../lib/errors'
import { formatDayHeading, formatSignedCurrency } from '../../lib/format'
import { useCashflowStore } from '../../stores/cashflow'
import { useCategoriesStore } from '../../stores/categories'
import { useEnvelopesStore } from '../../stores/envelopes'
import { usePayeesStore } from '../../stores/payees'
import { useRuleOffer } from '../../composables/useRuleOffer'
import { useTransactionLinks } from '../../composables/useTransactionLinks'
import CategoryPicker from './CategoryPicker.vue'
import SplitEditor from './SplitEditor.vue'
import type { AllocationKind } from './AllocationModal.vue'

// Everything about one transaction, next to the list (or in a slide-over on narrow screens), as
// the Transactions and "Transaction panel: split & actions" artboards draw it: its figures and bank
// label, its category and envelope (or its parts, once split), "Make it a rule?", what links to it
// in other apps (and marking it a transfer, a contribution or a repayment), and Split, Add note,
// Delete. Edit is the link at the top right.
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
const parentOf = (id: number) => categoriesStore.byId.get(id)?.parent_id ?? null
const envelope = computed(() => envelopeForCategory(props.transaction.category_id, parentOf, envelopesStore.envelopes))
const links = useTransactionLinks(() => props.transaction, () => props.lookup)

/** A split's parts as the artboard lists them: "Groceries · Courses   −€30.72". */
const parts = computed(() =>
  props.transaction.splits.map((part, index) => {
    const category = part.category_id !== null ? categoriesStore.byId.get(part.category_id) : undefined
    return {
      key: index,
      name: category ? categoryName(category, t, te) : t('categories.none'),
      title: category ? categoryPath(category, categoriesStore.byId, t, te) : undefined,
      envelope: envelopeForCategory(part.category_id, parentOf, envelopesStore.envelopes)?.name ?? null,
      amount: formatSignedCurrency(Number(part.amount), account.value?.currency),
    }
  }),
)

// The design's field look (44px, raised background), and its 44px text buttons. style.css rounds every
// Nuxt UI button into a pill, hence the important radius on fields.
const FIELD = 'min-h-11 !rounded-xl bg-accented px-3 py-0 text-sm leading-normal font-bold ring-accented'
const FIELD_LABEL = 'text-xs leading-normal font-bold tracking-wider text-muted uppercase'
const ACTION = 'min-h-11 px-3.5 py-0 text-[13px] leading-normal font-bold'
// The design's outline is a real 1px border; Nuxt UI's outline variant draws a ring inside instead.
const OUTLINE = 'border border-accented bg-transparent ring-0'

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

// --- "Transfer, contribution or repayment…": the menu under the links (state C) ---

const linkItems = computed(() => {
  const tx = props.transaction
  const items = [
    tx.transfer_with == null
      ? { label: t('panel.linkMenu.transfer'), description: t('panel.linkMenu.transferHint'), onSelect: () => emit('pair', tx) }
      : { label: t('panel.linkMenu.unlinkTransfer'), onSelect: () => emit('unpair', tx) },
  ]
  // Only money going out that isn't a transfer can pay into an investment or repay a loan.
  if (amount.value < 0 && tx.transfer_with == null) {
    items.push(
      tx.contribution_to == null
        ? { label: t('panel.linkMenu.contribution'), description: t('panel.linkMenu.contributionHint'), onSelect: () => emit('allocate', tx, 'contribution') }
        : { label: t('panel.linkMenu.unlinkContribution'), onSelect: () => emit('unallocate', tx, 'contribution') },
      tx.repayment_of == null
        ? { label: t('panel.linkMenu.repayment'), description: t('panel.linkMenu.repaymentHint'), onSelect: () => emit('allocate', tx, 'repayment') }
        : { label: t('panel.linkMenu.unlinkRepayment'), onSelect: () => emit('unallocate', tx, 'repayment') },
    )
  }
  return items
})
</script>

<template>
  <!-- The design's spacing: 20px between sections, 6px under a label, 8px between links, line height 1.5. -->
  <div class="flex flex-col gap-5 leading-normal">
    <div>
      <div class="flex justify-between gap-3 text-[13px]">
        <span class="text-muted">{{ formatDayHeading(transaction.date) }} · {{ account?.name ?? '…' }}</span>
        <ULink as="button" class="font-bold text-primary hover:text-link-hover" @click="emit('edit', transaction)">{{ t('common.edit') }}</ULink>
      </div>
      <p class="mt-1.5 text-[32px] leading-[1.1] font-extrabold" :class="amount > 0 ? 'text-primary' : 'text-highlighted'">
        {{ formatSignedCurrency(amount, account?.currency) }}
      </p>
      <p class="mt-1 text-lg leading-normal font-bold break-words">{{ payeeName }}</p>
    </div>

    <div class="flex flex-col gap-1.5">
      <h3 class="text-xs leading-normal !font-bold tracking-wider text-muted uppercase">{{ t('panel.bankLabel') }}</h3>
      <!-- Bank text is untrusted: always rendered as plain text, never as HTML. -->
      <p class="rounded-[10px] bg-default px-3 py-2.5 font-mono text-[13px] break-words text-toned">{{ transaction.label }}</p>
    </div>

    <!-- Splitting (artboard state A): the parts take the place of the Category and Envelope fields. -->
    <SplitEditor v-if="editingSplit" :transaction="transaction" :currency="account?.currency" @done="editingSplit = false" />

    <!-- Split (state B): its parts, each with its envelope. -->
    <div v-else-if="split" class="flex flex-col gap-1.5">
      <h3 class="text-xs leading-normal !font-bold tracking-wider text-muted uppercase">{{ t('panel.split.title') }}</h3>
      <ul class="divide-y divide-default rounded-xl bg-accented">
        <li v-for="part in parts" :key="part.key" class="flex justify-between gap-3 px-3 py-2.5 text-sm leading-normal">
          <span class="min-w-0" :title="part.title">
            <span class="font-bold">{{ part.name }}</span>
            <span v-if="part.envelope" class="text-muted"> · {{ part.envelope }}</span>
          </span>
          <span class="font-extrabold whitespace-nowrap">{{ part.amount }}</span>
        </li>
      </ul>
      <p class="text-xs leading-normal text-muted">{{ t('panel.split.hint') }}</p>
    </div>

    <div v-else class="grid grid-cols-2 gap-3">
      <UFormField :label="t('cashflow.columnCategory')" :ui="{ label: FIELD_LABEL, container: 'mt-1.5' }">
        <p v-if="ownMove" class="flex min-h-11 items-center text-sm text-muted">{{ t('panel.noCategoryNeeded') }}</p>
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
        <p v-else :class="[FIELD, 'flex w-full items-center rounded-xl ring-1 ring-accented']">—</p>
      </UFormField>
    </div>

    <template v-if="!editingSplit">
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
          { label: t('panel.rule.create'), color: 'primary', class: [ACTION, 'px-4 font-extrabold'].join(' '), loading: saving, onClick: makeRule },
          {
            label: t('panel.rule.justThisOne'),
            color: 'neutral',
            variant: 'outline',
            class: [ACTION, OUTLINE, 'px-4 bg-transparent'].join(' '),
            disabled: saving,
            onClick: keepJustThisOne,
          },
        ]"
        orientation="vertical"
      >
        <template #description>
          <i18n-t keypath="panel.rule.text" tag="span" class="text-toned">
            <template #text><strong class="font-mono text-[13px] text-highlighted">{{ offer.text }}</strong></template>
            <template #category>{{ offerCategory }}</template>
          </i18n-t>
          <span v-if="ruleCount !== null" class="text-toned">{{ ' ' + t('panel.rule.count', { count: ruleCount }, ruleCount) }}</span>
        </template>
      </UAlert>

      <div class="flex flex-col gap-2">
        <h3 class="text-xs leading-normal !font-bold tracking-wider text-muted uppercase">{{ t('panel.links.title') }}</h3>
        <ul class="flex flex-col gap-2">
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
          <!-- State C: marking it a transfer, a contribution or a repayment (never a split, which is spending). -->
          <li v-if="!split">
            <UDropdownMenu
              :items="linkItems" :content="{ side: 'bottom', align: 'start' }" :ui="{
                content: 'w-(--reka-dropdown-menu-trigger-width) rounded-xl bg-accented p-1.5 ring-1 ring-accented',
                item: '!rounded-[8px] px-2.5 py-2 before:!rounded-[8px] data-highlighted:before:bg-elevated',
                itemLabel: 'text-sm leading-normal font-bold whitespace-normal',
                itemDescription: 'text-xs leading-normal text-muted',
              }"
            >
              <UButton
                color="neutral"
                variant="outline"
                icon="i-lucide-plus"
                :label="t('panel.linkMenu.trigger')"
                class="min-h-16 w-full !rounded-xl border border-dashed border-accented bg-transparent px-3 py-2.5 text-sm leading-normal font-bold ring-0"
                :ui="{ leadingIcon: 'size-[18px] text-primary', label: 'whitespace-normal text-left' }"
              />
            </UDropdownMenu>
          </li>
        </ul>
      </div>

      <div v-if="editingNote" class="flex flex-col gap-2">
        <UFormField :label="t('cashflow.fieldNote')" :ui="{ label: FIELD_LABEL }">
          <UTextarea v-model="note" :rows="3" autoresize autofocus class="w-full" />
        </UFormField>
        <div class="flex gap-2">
          <UButton :label="t('common.save')" :class="[ACTION, 'px-4']" :loading="saving" @click="saveNote" />
          <UButton :label="t('common.cancel')" color="neutral" variant="ghost" :class="[ACTION, 'px-4']" @click="editingNote = false" />
        </div>
      </div>
      <div v-else-if="transaction.note" class="flex flex-col gap-1.5">
        <h3 class="text-xs leading-normal !font-bold tracking-wider text-muted uppercase">{{ t('cashflow.fieldNote') }}</h3>
        <p class="text-sm break-words whitespace-pre-line">{{ transaction.note }}</p>
      </div>
    </template>

    <div class="flex flex-wrap gap-2 border-t border-default pt-4">
      <UButton
        v-if="!ownMove"
        :label="t('panel.split.action')"
        color="neutral"
        variant="outline"
        :class="[ACTION, OUTLINE]"
        :disabled="editingSplit"
        @click="editingSplit = true"
      />
      <UButton
        :label="transaction.note ? t('panel.editNote') : t('panel.addNote')"
        color="neutral"
        variant="outline"
        :class="[ACTION, OUTLINE]"
        @click="startNote"
      />
      <UButton :label="t('common.delete')" color="rust" variant="ghost" :class="[ACTION, 'ml-auto']" @click="emit('remove', transaction)" />
    </div>
  </div>
</template>
