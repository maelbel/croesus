<script setup lang="ts">
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useToast } from '@nuxt/ui/composables'
import { useScopeStore } from '../../stores/scope'
import { download, fileDate } from '../../lib/download'
import { DATA_PATH, dataName, initialReportOptions, reportName, reportPath, reportScope } from '../../lib/exportData'

const { t, locale } = useI18n()
const toast = useToast()
const scopeStore = useScopeStore()

const options = ref(initialReportOptions(locale.value, scopeStore.scope))
const busy = ref<'data' | 'report' | null>(null)

const scopes = [
  { label: t('exportData.scopeMine'), value: 'mine' },
  { label: t('exportData.scopeHousehold'), value: 'household' },
]
const langs = [
  { label: 'English', value: 'en' },
  { label: 'Français', value: 'fr' },
]

async function run(kind: 'data' | 'report', path: string, name: string) {
  busy.value = kind
  try {
    await download(path, name)
  } catch {
    toast.add({ title: t('exportData.failed'), color: 'rust' })
  } finally {
    busy.value = null
  }
}

function exportData() {
  return run('data', DATA_PATH, dataName(fileDate()))
}

function exportReport() {
  const scope = reportScope(options.value.scope, scopeStore.available)
  return run('report', reportPath({ ...options.value, scope }), reportName(scope, fileDate()))
}
</script>

<template>
  <div class="flex flex-col gap-4">
    <div class="neu-surface flex flex-wrap items-center gap-4 bg-default px-5 py-4">
      <span class="flex min-w-0 flex-[1_1_280px] flex-col gap-0.5">
        <span class="text-[14.5px] font-semibold">{{ t('exportData.dataTitle') }}</span>
        <span class="text-[12.5px] text-muted">{{ t('exportData.dataDescription') }}</span>
      </span>
      <UButton
        icon="i-lucide-download"
        color="neutral"
        variant="outline"
        class="flex-none"
        :loading="busy === 'data'"
        :disabled="busy !== null"
        @click="exportData"
      >
        {{ t('exportData.dataButton') }}
      </UButton>
    </div>

    <form class="neu-surface flex flex-col gap-4 bg-default p-5" @submit.prevent="exportReport">
      <span class="flex flex-col gap-0.5">
        <span class="text-[14.5px] font-semibold">{{ t('exportData.reportTitle') }}</span>
        <span class="text-[12.5px] text-muted">{{ t('exportData.reportDescription') }}</span>
      </span>
      <div class="flex flex-wrap items-end gap-x-6 gap-y-4">
        <UFormField v-if="scopeStore.available" :label="t('exportData.scopeLabel')">
          <URadioGroup v-model="options.scope" :items="scopes" orientation="horizontal" />
        </UFormField>
        <UFormField :label="t('exportData.langLabel')">
          <URadioGroup v-model="options.lang" :items="langs" orientation="horizontal" />
        </UFormField>
        <USwitch v-model="options.charts" :label="t('exportData.chartsLabel')" />
      </div>
      <div>
        <UButton
          type="submit"
          icon="i-lucide-file-down"
          color="primary"
          :loading="busy === 'report'"
          :disabled="busy !== null"
        >
          {{ t('exportData.reportButton') }}
        </UButton>
      </div>
    </form>
  </div>
</template>
