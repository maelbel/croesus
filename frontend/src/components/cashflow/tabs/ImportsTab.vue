<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import { useCashAccounts } from '../../../composables/useCashAccounts'
import { useCashflowStore } from '../../../stores/cashflow'
import ImportsList from '../ImportsList.vue'

const { t } = useI18n()
const accounts = useCashAccounts()
const cashflowStore = useCashflowStore()
</script>

<template>
  <ImportsList v-if="cashflowStore.imports.length" :imports="cashflowStore.imports" :accounts="accounts" />
  <UEmpty
    v-else
    icon="i-lucide-file-up"
    :title="t('cashflow.noImportsTitle')"
    :description="t('cashflow.noImportsDescription')"
    class="neu-inset"
  />
</template>
