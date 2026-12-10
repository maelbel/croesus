<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useToast } from '@nuxt/ui/composables'
import type { CsvLayoutDraft, SavedCsvLayout } from '../../api/types'
import { useCashflowStore } from '../../stores/cashflow'
import { CASH_COLUMNS, completeLayout, missingChoices } from '../../lib/csvLayout'
import { editableColumnCount } from '../../lib/imports'
import { errorMessage } from '../../lib/errors'
import CsvMappingForm from './CsvMappingForm.vue'

// Edit a saved CSV layout without a file: the same settings and column roles as when importing,
// with the columns named by letter. The account's next CSV file starts from what's saved here.
const props = defineProps<{ saved: SavedCsvLayout | null; accountName: string }>()
const emit = defineEmits<{ close: [] }>()

const { t } = useI18n()
const toast = useToast()
const cashflowStore = useCashflowStore()

const draft = ref<CsvLayoutDraft | null>(null)
const columnCount = ref(0)
const saving = ref(false)
watch(
  () => props.saved,
  (saved) => {
    draft.value = saved ? { ...saved.layout, label_columns: [...saved.layout.label_columns] } : null
    columnCount.value = saved ? editableColumnCount(saved.layout) : 0
  },
  { immediate: true },
)
const layout = computed(() => (draft.value ? completeLayout(draft.value) : null))
const missing = computed(() => (draft.value ? missingChoices(draft.value).map((key) => t(key)) : []))

async function save() {
  if (!props.saved || !layout.value) return
  saving.value = true
  try {
    await cashflowStore.saveCsvLayout(props.saved.account_id, layout.value)
    toast.add({ title: t('imports.layoutSaved', { account: props.accountName }), color: 'primary' })
    emit('close')
  } catch (error) {
    toast.add({ title: t('imports.layoutSaveFailed'), description: errorMessage(error), color: 'rust' })
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <UModal
    :open="saved !== null"
    :title="t('imports.editLayoutTitle', { account: accountName })"
    :description="t('imports.editLayoutDescription')"
    :ui="{ content: 'sm:max-w-3xl' }"
    @update:open="!$event && emit('close')"
  >
    <template #body>
      <CsvMappingForm v-if="draft" v-model="draft" :mapping="CASH_COLUMNS" :rows="[]" :column-count="columnCount" />
      <p v-if="missing.length" class="mt-4 text-sm text-warning">{{ t('csv.stillNeeded') }} {{ missing.join(', ') }}</p>
    </template>
    <template #footer>
      <div class="flex flex-1 justify-end gap-2.5">
        <UButton variant="ghost" color="neutral" :label="t('common.cancel')" @click="emit('close')" />
        <UButton :label="t('common.save')" :disabled="!layout" :loading="saving" @click="save" />
      </div>
    </template>
  </UModal>
</template>
