<script setup lang="ts">
import { ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import type { Account, LinkedTransactions } from '../api/types'
import { useCashflowStore } from '../stores/cashflow'
import { formatCurrency, formatDate } from '../lib/format'

// What was paid into an investment account (PEA, life insurance…), listed and summed apart from
// what the account is worth. Contributions are marked from the cash flow, by hand or by a rule.
const props = defineProps<{ account: Account }>()

const { t } = useI18n()
const cashflowStore = useCashflowStore()
const contributions = ref<LinkedTransactions | null>(null)

watch(
  () => [props.account.id, cashflowStore.transactions] as const,
  async () => {
    contributions.value = await cashflowStore.fetchContributions(props.account.id)
  },
  { immediate: true },
)
</script>

<template>
  <section v-if="contributions" class="flex flex-col gap-3">
    <span class="text-xs tracking-wide text-muted uppercase">{{ t('allocations.contributionsHeading') }}</span>
    <div class="neu-surface flex flex-col gap-3 p-5">
      <span class="flex items-baseline gap-2">
        <span class="font-heading text-[26px] leading-none font-extrabold">{{ formatCurrency(contributions.total, account.currency) }}</span>
        <span class="text-sm text-muted">{{ t('allocations.contributedCount', { count: contributions.transactions.length }, contributions.transactions.length) }}</span>
      </span>
      <div v-for="contribution in contributions.transactions" :key="contribution.id" class="flex items-center gap-3 text-sm">
        <span class="w-24 flex-none text-muted">{{ formatDate(contribution.date) }}</span>
        <span class="min-w-0 flex-1 truncate" :title="contribution.label">{{ contribution.label_clean }}</span>
        <span class="flex-none font-semibold">{{ formatCurrency(-Number(contribution.amount), account.currency) }}</span>
      </div>
      <span v-if="!contributions.transactions.length" class="text-sm text-muted">{{ t('allocations.noContributions') }}</span>
    </div>
  </section>
</template>
