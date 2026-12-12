<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { liabilityTypeLabel, type Liability } from '../../api/types'
import { formatCurrency } from '../../lib/format'
import { paidRatio } from '../../lib/liabilityMath'
import OwnerBadge from '../OwnerBadge.vue'

// The loans, as the artboard lists them: name and what's left, the kind and the monthly payment,
// and how much is paid off. The selected one is outlined; choosing one shows its details.
const props = defineProps<{ liabilities: Liability[]; selectedId: number | null }>()
const emit = defineEmits<{ select: [liability: Liability] }>()

const { t } = useI18n()

const rows = computed(() =>
  [...props.liabilities]
    .sort((a, b) => a.name.localeCompare(b.name))
    .map((liability) => ({
      liability,
      left: formatCurrency(liability.remaining_amount, liability.currency),
      sub: liability.monthly_payment
        ? t('liabilities.rowSub', { kind: liabilityTypeLabel(liability.type), monthly: formatCurrency(liability.monthly_payment, liability.currency) })
        : liabilityTypeLabel(liability.type),
      paid: paidRatio(liability),
    })),
)
</script>

<template>
  <section :aria-label="t('liabilities.listLabel')" class="neu-surface min-w-0 flex-[1_1_340px] bg-default py-4">
    <button
      v-for="row in rows"
      :key="row.liability.id"
      type="button"
      :aria-pressed="row.liability.id === selectedId"
      class="block w-full cursor-pointer border-l-[3px] px-5 py-4 text-left"
      :class="row.liability.id === selectedId ? 'border-primary bg-accented' : 'border-transparent hover:bg-accented/50'"
      @click="emit('select', row.liability)"
    >
      <span class="flex justify-between gap-3">
        <span class="min-w-0 truncate text-[15px] font-bold">{{ row.liability.name }}</span>
        <span class="flex-none text-[15px] font-extrabold whitespace-nowrap">{{ row.left }}</span>
      </span>
      <span class="block text-[13px] text-muted">{{ row.sub }}</span>
      <OwnerBadge v-if="row.liability.owner" :item="row.liability" class="mt-1" />
      <span class="mt-2.5 block h-1.5 overflow-hidden rounded-full bg-default" role="img" :aria-label="t('liabilities.paidOffPct', { pct: Math.round(row.paid * 100) })">
        <span class="block h-1.5 bg-primary" :style="{ width: `${row.paid * 100}%` }" />
      </span>
    </button>
  </section>
</template>
