<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import type { Envelope, EnvelopeCreate } from '../../api/types'
import { useCrudForm } from '../../composables/useCrudForm'
import { envelopePayload } from '../../lib/envelopeStatus'
import { useEnvelopesStore } from '../../stores/envelopes'
import EntityFormModal from '../EntityFormModal.vue'
import EnvelopeCategoriesField from '../EnvelopeCategoriesField.vue'

// Adding an envelope or editing one (Envelopes' "New envelope", a details panel's menu, "Change" and
// "Link categories"). Without categories, its amount is typed by hand; with them, it's filled from
// Cash flow and the amount is worked out.
const emit = defineEmits<{ created: [envelope: Envelope] }>()

const { t } = useI18n()
const envelopesStore = useEnvelopesStore()

const form = useCrudForm<Envelope, EnvelopeCreate>({
  entityKey: 'envelope',
  createDefaults: () => ({ name: '', target_amount: null, current_amount: '0', color: null, icon: null, category_ids: [] }),
  toFormValues: (envelope) => ({
    name: envelope.name,
    target_amount: envelope.target_amount,
    current_amount: envelope.current_amount,
    color: envelope.color,
    icon: envelope.icon,
    category_ids: [...envelope.category_ids],
  }),
  create: async (payload) => {
    const created = await envelopesStore.create(envelopePayload(payload))
    emit('created', created)
    return created
  },
  update: (id, payload) => envelopesStore.update(id, envelopePayload(payload)),
})

defineExpose({ openCreate: form.openCreate, openEdit: form.openEdit })
</script>

<template>
  <EntityFormModal
    :open="form.state.open"
    :title="form.state.isEditing ? t('envelopes.editTitle') : t('envelopes.addTitle')"
    :loading="form.state.submitting"
    @update:open="form.state.open = $event"
    @submit="form.submit()"
  >
    <UFormField :label="t('envelopes.fieldName')" class="sm:col-span-2">
      <UInput v-model="form.state.form.name" :placeholder="t('envelopes.fieldNamePlaceholder')" class="w-full" />
    </UFormField>
    <UFormField :label="t('envelopes.fieldTarget')">
      <UInput v-model="form.state.form.target_amount" type="number" :placeholder="t('envelopes.fieldTargetPlaceholder')" class="w-full" />
    </UFormField>
    <UFormField v-if="!form.state.form.category_ids.length" :label="t('envelopes.fieldCurrentAmount')">
      <UInput v-model="form.state.form.current_amount" type="number" :placeholder="t('envelopes.fieldCurrentAmountPlaceholder')" class="w-full" />
    </UFormField>
    <EnvelopeCategoriesField v-model="form.state.form.category_ids" />
  </EntityFormModal>
</template>
