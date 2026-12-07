<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import type { Account } from '../../../api/types'
import { useImportFlowStore } from '../../../stores/importFlow'
import { fileSize } from '../../../lib/importFlow'
import ImportDropZone from '../ImportDropZone.vue'

// Step 1, File chosen: the file (dropped or chosen here) and the account it goes into.
const props = defineProps<{ accounts: Account[] }>()
const emit = defineEmits<{ cancel: [] }>()

const { t } = useI18n()
const flow = useImportFlowStore()

const accountOptions = computed(() => props.accounts.map((account) => ({ label: account.name, value: account.id })))
const ready = computed(() => flow.file !== null && flow.accountId !== null)
</script>

<template>
  <div class="flex flex-col gap-6">
    <ImportDropZone v-if="!flow.file" @file="flow.file = $event" />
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

    <section class="neu-surface flex flex-col gap-3 bg-default px-6 py-5">
      <UFormField :label="t('importFlow.intoAccount')">
        <USelect
          :model-value="flow.accountId ?? undefined"
          :items="accountOptions"
          :placeholder="t('importFlow.pickAccount')"
          class="w-full max-w-sm"
          @update:model-value="flow.accountId = $event ?? null"
        />
      </UFormField>
    </section>

    <UAlert v-if="flow.error" color="rust" variant="subtle" icon="i-lucide-file-x" :title="t('importFlow.fileRejected')" :description="flow.error" />

    <div class="flex flex-wrap justify-end gap-2.5">
      <UButton variant="outline" color="neutral" class="min-h-11 rounded-full px-4.5" @click="emit('cancel')">{{ t('common.cancel') }}</UButton>
      <UButton class="min-h-11 rounded-full px-5 font-extrabold" :disabled="!ready" :loading="flow.busy" @click="flow.read()">
        {{ t('importFlow.continue') }}
      </UButton>
    </div>
  </div>
</template>
