<script setup lang="ts">
import { computed, onMounted } from 'vue'
import { useI18n } from 'vue-i18n'
import type { Account } from '../../api/types'
import { useInsightsStore } from '../../stores/insights'
import { formatCurrency, formatShare } from '../../lib/format'

// A Livret A, LDDS or LEP against its deposit ceiling, as the PEA shows its own (see
// AccountInvestmentSection). The figure comes from Insights: the balance less the interest in the
// ledger, since interest can legally take a balance past the ceiling.
const props = defineProps<{ account: Account }>()

const { t } = useI18n()
const insightsStore = useInsightsStore()

onMounted(() => {
  if (!insightsStore.insights) insightsStore.fetch().catch(() => undefined)
})

const ceiling = computed(() => insightsStore.insights?.ceilings?.find((c) => c.account_id === props.account.id) ?? null)
const ratio = computed(() => (ceiling.value ? Math.min(1, Number(ceiling.value.ratio)) : 0))
</script>

<template>
  <section v-if="ceiling" aria-labelledby="account-savings-ceiling-title">
    <div class="mb-2 flex flex-wrap justify-between gap-3 text-sm">
      <h3 id="account-savings-ceiling-title" class="text-[15px] font-extrabold">{{ t('accounts.ceilingTitle') }}</h3>
      <span class="text-muted">
        {{ t('accounts.ceilingUsed', { contributed: formatCurrency(ceiling.used, account.currency), ceiling: formatCurrency(ceiling.ceiling, account.currency), share: formatShare(Number(ceiling.ratio)) }) }}
      </span>
    </div>
    <div class="h-2 overflow-hidden rounded-full bg-accented">
      <div class="h-2" :class="ratio >= 0.95 ? 'bg-warning' : 'bg-primary'" :style="{ width: `${ratio * 100}%` }" />
    </div>
    <p class="mt-2 text-[13px] text-muted">{{ t('accounts.ceilingSavingsNote') }}</p>
  </section>
</template>
