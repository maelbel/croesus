<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import { fileSize } from '../../../lib/importFlow'
import { usePositionImportStore } from '../../../stores/positionImport'
import ImportDropZone from '../../cashflow/ImportDropZone.vue'

// Step 1, File chosen: the broker's positions file, dropped or chosen here. The account is the one
// whose page started the import.
const emit = defineEmits<{ cancel: [] }>()

const { t } = useI18n()
const flow = usePositionImportStore()
</script>

<template>
  <div class="flex flex-col gap-6">
    <ImportDropZone v-if="!flow.file" :title="t('positionImport.dropTitle')" :hint="t('positionImport.dropHint')" @file="flow.file = $event" />
    <section v-else :aria-label="t('importFlow.fileTitle')" class="neu-surface flex flex-wrap items-center gap-4 bg-default px-6 py-5">
      <span aria-hidden="true" class="flex size-12 flex-none items-center justify-center rounded-[14px] bg-accented text-primary">
        <UIcon name="i-lucide-file-text" class="size-5.5" />
      </span>
      <div class="min-w-0 flex-[1_1_260px]">
        <p class="font-mono text-[15px] font-medium break-all">{{ flow.file.name }}</p>
        <p class="mt-0.5 text-sm text-muted">{{ fileSize(flow.file.size) }} · {{ t('importFlow.readOnce') }}</p>
      </div>
      <UButton variant="outline" color="neutral" class="min-h-11 rounded-full px-4" @click="flow.file = null">{{ t('importFlow.chooseAnother') }}</UButton>
    </section>

    <p class="neu-inset flex items-start gap-2 px-5 py-4 text-sm text-toned">
      <UIcon name="i-lucide-info" class="mt-0.5 size-5 flex-none text-muted" aria-hidden="true" />
      <span>{{ t('positionImport.fileHint') }}</span>
    </p>

    <UAlert v-if="flow.error" color="rust" variant="subtle" icon="i-lucide-file-x" :title="t('importFlow.fileRejected')" :description="flow.error" />

    <div class="flex flex-wrap justify-end gap-2.5">
      <UButton variant="outline" color="neutral" class="min-h-11 rounded-full px-4.5" @click="emit('cancel')">{{ t('common.cancel') }}</UButton>
      <UButton class="min-h-11 rounded-full px-5 font-extrabold" :disabled="!flow.file" :loading="flow.busy" @click="flow.read()">
        {{ t('importFlow.continue') }}
      </UButton>
    </div>
  </div>
</template>
