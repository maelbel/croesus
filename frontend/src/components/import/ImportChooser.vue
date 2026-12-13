<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import type { Account } from '../../api/types'
import type { ImportKind } from '../../lib/importHub'
import { fileSize } from '../../lib/importFlow'
import { IMPORT_EXTENSIONS } from '../../lib/imports'
import ImportDropZone from '../cashflow/ImportDropZone.vue'

// The Import page's start: a file (dropped or chosen), the account it goes into, and for a broker
// account whether it holds positions or operations. Continue opens that kind's steps with the
// file already loaded. `kinds` are the chosen account's, as importKindsFor gives them. A
// spreadsheet of valuation history (#174) isn't tied to one account: `spreadsheet` takes the file
// there instead (an XLSX workbook goes there straight away, see ImportPage).
const EXTENSIONS = [...IMPORT_EXTENSIONS, '.xlsx']
const props = defineProps<{ accounts: Account[]; kinds: ImportKind[] }>()
const file = defineModel<File | null>('file', { required: true })
const account = defineModel<number | null>('account', { required: true })
const kind = defineModel<ImportKind | null>('kind', { required: true })
const emit = defineEmits<{ continue: []; spreadsheet: [] }>()

const { t } = useI18n()

const accountOptions = computed(() => props.accounts.map((item) => ({ label: item.name, value: item.id })))
const kindOptions = computed(() =>
  props.kinds.map((value) => ({ value, label: t(`importHub.kind_${value}`), description: t(`importHub.kindHint_${value}`) })),
)
const ready = computed(() => file.value !== null && account.value !== null && kind.value !== null)
</script>

<template>
  <div class="flex flex-col gap-4">
    <ImportDropZone v-if="!file" :title="t('importHub.dropTitle')" :hint="t('importHub.dropHint')" :extensions="EXTENSIONS" @file="file = $event" />
    <section v-else :aria-label="t('importFlow.fileTitle')" class="neu-surface flex flex-col gap-5 bg-default px-6 py-5">
      <div class="flex flex-wrap items-center gap-4">
        <span aria-hidden="true" class="flex size-12 flex-none items-center justify-center rounded-[14px] bg-accented text-primary">
          <UIcon name="i-lucide-file-text" class="size-5.5" />
        </span>
        <div class="min-w-0 flex-[1_1_260px]">
          <p class="font-mono text-[15px] font-medium break-all">{{ file.name }}</p>
          <p class="mt-0.5 text-sm text-muted">{{ fileSize(file.size) }} · {{ t('importFlow.readOnce') }}</p>
        </div>
        <UButton variant="outline" color="neutral" class="min-h-11 rounded-full px-4" @click="file = null">{{ t('importFlow.chooseAnother') }}</UButton>
      </div>

      <UFormField :label="t('importFlow.intoAccount')">
        <USelect
          :model-value="account ?? undefined"
          :items="accountOptions"
          :placeholder="t('importFlow.pickAccount')"
          class="w-full max-w-sm"
          @update:model-value="account = $event ?? null"
        />
      </UFormField>
      <p v-if="!accounts.length" class="text-sm text-muted">{{ t('importHub.noAccounts') }}</p>

      <UFormField v-if="kinds.length > 1" :label="t('importHub.kindLabel')">
        <URadioGroup v-model="kind" :items="kindOptions" />
      </UFormField>

      <p class="text-sm text-muted">
        {{ t('importHub.spreadsheetInstead') }}
        <UButton variant="link" class="min-h-11 px-0 font-bold" @click="emit('spreadsheet')">{{ t('importHub.spreadsheetInsteadAction') }}</UButton>
      </p>

      <div class="flex flex-wrap justify-end gap-2.5">
        <UButton class="min-h-11 rounded-full px-5 font-extrabold" :disabled="!ready" @click="emit('continue')">
          {{ t('importFlow.continue') }}
        </UButton>
      </div>
    </section>
  </div>
</template>
