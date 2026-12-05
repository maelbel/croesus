<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useToast } from '@nuxt/ui/composables'
import type { Account, Transaction } from '../../api/types'
import { useCashflowStore } from '../../stores/cashflow'
import { errorMessage } from '../../lib/errors'
import { formatCurrency, formatDate } from '../../lib/format'

// Pick the other side of a transfer Croesus didn't pair on its own (e.g. more than 3 days apart):
// a transaction on another account with the opposite amount.
const props = defineProps<{ transaction: Transaction | null; accounts: Account[] }>()
const emit = defineEmits<{ close: [] }>()

const { t } = useI18n()
const toast = useToast()
const cashflowStore = useCashflowStore()

const candidates = ref<Transaction[]>([])
const loading = ref(false)
const saving = ref(false)
const accountsById = computed(() => new Map(props.accounts.map((account) => [account.id, account])))

watch(
  () => props.transaction,
  async (transaction) => {
    candidates.value = []
    if (!transaction) return
    loading.value = true
    try {
      candidates.value = await cashflowStore.transferCandidates(transaction)
    } finally {
      loading.value = false
    }
  },
  { immediate: true },
)

async function pair(other: Transaction) {
  if (!props.transaction) return
  saving.value = true
  try {
    await cashflowStore.pairTransfer(props.transaction, other)
    emit('close')
  } catch (error) {
    toast.add({ title: t('transfers.pairFailed'), description: errorMessage(error), color: 'rust' })
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <UModal
    :open="transaction !== null"
    :title="t('transfers.pairTitle')"
    :description="t('transfers.pairDescription')"
    @update:open="!$event && emit('close')"
  >
    <template #body>
      <p v-if="loading" class="text-sm text-muted">{{ t('cashflow.reading') }}</p>
      <p v-else-if="!candidates.length" class="text-sm text-muted">{{ t('transfers.noCandidates') }}</p>
      <ul v-else class="flex flex-col divide-y divide-default">
        <li v-for="candidate in candidates" :key="candidate.id" class="flex items-center gap-3 py-2.5">
          <span class="w-24 flex-none text-sm text-muted">{{ formatDate(candidate.date) }}</span>
          <span class="min-w-0 flex-1">
            <span class="block truncate text-[15px] font-semibold" :title="candidate.label">{{ candidate.label_clean }}</span>
            <span class="block truncate text-xs text-muted">{{ accountsById.get(candidate.account_id)?.name }}</span>
          </span>
          <span class="flex-none text-sm font-semibold">
            {{ formatCurrency(candidate.amount, accountsById.get(candidate.account_id)?.currency) }}
          </span>
          <UButton size="xs" :loading="saving" @click="pair(candidate)">{{ t('transfers.pick') }}</UButton>
        </li>
      </ul>
    </template>
  </UModal>
</template>
