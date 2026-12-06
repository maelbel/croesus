<script setup lang="ts">
import { ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import type { Envelope, Transaction } from '../api/types'
import { useEnvelopesStore } from '../stores/envelopes'
import { useAccountsStore } from '../stores/accounts'
import { formatCurrency, formatDate } from '../lib/format'

// What filled a linked envelope this month: the transactions in its categories.
const props = defineProps<{ envelope: Envelope }>()

const { t } = useI18n()
const envelopesStore = useEnvelopesStore()
const accountsStore = useAccountsStore()
const transactions = ref<Transaction[]>([])
const failed = ref(false)

const accountName = (id: number) => accountsStore.accounts.find((a) => a.id === id)?.name ?? '—'
const currency = (id: number) => accountsStore.accounts.find((a) => a.id === id)?.currency

// Reloaded whenever the envelope's own figures move (a new, edited or recategorized transaction).
watch(
  () => [props.envelope.id, props.envelope.spent_this_month, props.envelope.category_ids.join()],
  async () => {
    try {
      transactions.value = await envelopesStore.fetchTransactions(props.envelope.id)
      failed.value = false
    } catch {
      failed.value = true
    }
  },
  { immediate: true },
)
</script>

<template>
  <section class="flex flex-col gap-3">
    <span class="text-xs tracking-wide text-muted uppercase">{{ t('envelopeDetail.filledByHeading') }}</span>
    <div class="neu-surface flex flex-col px-5 py-2">
      <div v-for="tx in transactions" :key="tx.id" class="flex items-center gap-3 border-t border-default py-3 text-sm first:border-t-0">
        <span class="w-24 flex-none text-muted">{{ formatDate(tx.date) }}</span>
        <span class="min-w-0 flex-1">
          <span class="block truncate font-semibold" :title="tx.label">{{ tx.label_clean }}</span>
          <span class="block text-muted">{{ accountName(tx.account_id) }}</span>
        </span>
        <span class="flex-none font-semibold" :class="Number(tx.amount) > 0 ? 'text-primary' : ''">{{ formatCurrency(tx.amount, currency(tx.account_id)) }}</span>
      </div>
      <p v-if="!transactions.length" class="py-3 text-sm text-muted">
        {{ failed ? t('envelopeDetail.filledByFailed') : t('envelopeDetail.filledByEmpty') }}
      </p>
    </div>
  </section>
</template>
