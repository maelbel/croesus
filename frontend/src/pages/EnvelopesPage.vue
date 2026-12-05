<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import { useEnvelopesStore } from '../stores/envelopes'
import { useAccountsStore } from '../stores/accounts'
import { useValuationsStore } from '../stores/valuations'
import { useCrudForm } from '../composables/useCrudForm'
import { usePageAction } from '../composables/usePageAction'
import { formatCurrency } from '../lib/format'
import type { Envelope, EnvelopeCreate } from '../api/types'
import EntityFormModal from '../components/EntityFormModal.vue'
import PageLoadingSkeleton from '../components/PageLoadingSkeleton.vue'
import EnvelopeCategoriesField from '../components/EnvelopeCategoriesField.vue'
import { useCategories } from '../composables/useCategories'
import { ENVELOPE_STATUS_COLOR, envelopePayload, envelopeStatus, envelopeStatusLabelKey, fillRatio } from '../lib/envelopeStatus'

const { t } = useI18n()
const router = useRouter()
const envelopesStore = useEnvelopesStore()
useCategories()

// Only while the very first fetch is still in flight — once any envelopes
// exist, later refetches (after a create/update/remove) don't re-show this.
const initialLoading = computed(() => envelopesStore.loading && envelopesStore.envelopes.length === 0)
const accountsStore = useAccountsStore()
const valuationsStore = useValuationsStore()

const totalAllocated = computed(() =>
  envelopesStore.envelopes.reduce((sum, e) => sum + Number(e.current_amount), 0),
)
const totalTargets = computed(() =>
  envelopesStore.envelopes.reduce((sum, e) => sum + Number(e.target_amount ?? 0), 0),
)
const fundedRatio = computed(() => (totalTargets.value > 0 ? totalAllocated.value / totalTargets.value : null))

const checkingBalance = computed(() =>
  accountsStore.accounts
    .filter((a) => a.type === 'checking')
    .reduce((sum, a) => sum + valuationsStore.currentValue(a.id), 0),
)
const unallocated = computed(() => Math.max(0, checkingBalance.value - totalAllocated.value))

function status(envelope: Envelope) {
  const key = envelopeStatus(envelope)
  return { key, label: t(envelopeStatusLabelKey(key)), color: ENVELOPE_STATUS_COLOR[key] }
}

const sortedEnvelopes = computed(() =>
  [...envelopesStore.envelopes].sort((a, b) => a.name.localeCompare(b.name)),
)

function formatAmount(value: string | null) {
  if (value === null) return '—'
  return formatCurrency(value)
}

function envelopeFormDefaults(): EnvelopeCreate {
  return {
    name: '',
    target_amount: null,
    current_amount: '0',
    color: null,
    icon: null,
    category_ids: [],
  }
}

const envelopeForm = useCrudForm<Envelope, EnvelopeCreate>({
  entityKey: 'envelope',
  createDefaults: envelopeFormDefaults,
  toFormValues: (envelope) => ({
    name: envelope.name,
    target_amount: envelope.target_amount,
    current_amount: envelope.current_amount,
    color: envelope.color,
    icon: envelope.icon,
    category_ids: [...envelope.category_ids],
  }),
  create: (payload) => envelopesStore.create(envelopePayload(payload)),
  update: (id, payload) => envelopesStore.update(id, envelopePayload(payload)),
})

usePageAction(() => t('envelopes.addTitle'), () => envelopeForm.openCreate())

function openEnvelope(envelope: Envelope) {
  router.push({ name: 'envelope', params: { id: envelope.id } })
}
</script>

<template>
  <div class="flex flex-col gap-7">
    <EntityFormModal
      :open="envelopeForm.state.open"
      :title="envelopeForm.state.isEditing ? t('envelopes.editTitle') : t('envelopes.addTitle')"
      :loading="envelopeForm.state.submitting"
      @update:open="envelopeForm.state.open = $event"
      @submit="envelopeForm.submit()"
    >
      <UFormField :label="t('envelopes.fieldName')" class="sm:col-span-2">
        <UInput v-model="envelopeForm.state.form.name" :placeholder="t('envelopes.fieldNamePlaceholder')" class="w-full" />
      </UFormField>
      <UFormField :label="t('envelopes.fieldTarget')">
        <UInput v-model="envelopeForm.state.form.target_amount" type="number" :placeholder="t('envelopes.fieldTargetPlaceholder')" class="w-full" />
      </UFormField>
      <UFormField v-if="!envelopeForm.state.form.category_ids.length" :label="t('envelopes.fieldCurrentAmount')">
        <UInput v-model="envelopeForm.state.form.current_amount" type="number" :placeholder="t('envelopes.fieldCurrentAmountPlaceholder')" class="w-full" />
      </UFormField>
      <EnvelopeCategoriesField v-model="envelopeForm.state.form.category_ids" />
    </EntityFormModal>

    <PageLoadingSkeleton v-if="initialLoading" />

    <template v-else-if="envelopesStore.envelopes.length > 0">
      <div class="flex flex-col gap-3">
        <span class="text-xs tracking-wide text-muted uppercase">{{ t('envelopes.heroKicker') }}</span>
        <span class="flex flex-wrap items-baseline gap-2.5">
          <span class="font-heading text-[clamp(38px,5vw,60px)] leading-none font-extrabold tracking-tight">{{ formatCurrency(totalAllocated) }}</span>
          <span v-if="totalTargets > 0" class="text-[17px] font-semibold text-muted">{{ t('envelopes.heroOfTargets', { targets: formatCurrency(totalTargets) }) }}</span>
        </span>
        <span v-if="fundedRatio !== null" class="stripe-track max-w-[560px]">
          <span class="stripe-fill" :style="{ width: `${Math.min(1, fundedRatio) * 100}%` }" />
        </span>
        <span class="text-sm text-muted">{{ t('envelopes.heroNote', { unallocated: formatCurrency(unallocated) }, envelopesStore.envelopes.length) }}</span>
      </div>

      <div class="grid grid-cols-[repeat(auto-fill,minmax(250px,1fr))] gap-2.5">
        <div
          v-for="envelope in sortedEnvelopes"
          :key="envelope.id"
          role="button"
          tabindex="0"
          class="neu-surface flex cursor-pointer flex-col gap-4 bg-default p-5"
          @click="openEnvelope(envelope)"
          @keydown.enter="openEnvelope(envelope)"
        >
          <span class="flex items-center justify-between gap-2.5">
            <span class="text-[14.5px] font-bold">{{ envelope.name }}</span>
            <span class="flex items-center gap-1.5">
              <UTooltip v-if="envelope.linked" :text="t('envelopes.filledByCategories')">
                <UIcon name="i-lucide-arrow-left-right" class="text-muted" />
              </UTooltip>
              <UBadge variant="soft" size="sm" :color="status(envelope).color">{{ status(envelope).label }}</UBadge>
            </span>
          </span>
          <span class="flex flex-col gap-1">
            <span class="font-heading text-[26px] leading-none font-extrabold tracking-tight">{{ formatAmount(envelope.current_amount) }}</span>
            <span v-if="envelope.linked && envelope.target_amount" class="text-[12.5px] text-muted">
              {{ t('envelopes.spentOfTarget', { spent: formatAmount(envelope.spent_this_month ?? '0'), target: formatAmount(envelope.target_amount) }) }}
            </span>
            <span v-else-if="envelope.target_amount" class="text-[12.5px] text-muted">{{ t('envelopes.ofTarget', { target: formatAmount(envelope.target_amount) }) }}</span>
          </span>
          <span class="flex flex-col gap-1.5">
            <span class="stripe-track">
              <span class="stripe-fill" :style="{ width: `${fillRatio(envelope) * 100}%` }" />
            </span>
            <span class="text-[12.5px] text-muted">
              {{ t('envelopes.fundedPct', { pct: Math.round(fillRatio(envelope) * 100) }) }}
            </span>
          </span>
        </div>
      </div>
    </template>

    <UEmpty
      v-else
      icon="i-lucide-mail"
      :title="t('envelopes.emptyTitle')"
      :description="t('envelopes.emptyDescription')"
      class="neu-inset"
    />
  </div>
</template>
