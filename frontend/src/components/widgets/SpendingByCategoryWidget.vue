<script setup lang="ts">
import { computed, onMounted } from 'vue'
import { useI18n } from 'vue-i18n'
import { useCashflowStatsStore } from '../../stores/cashflowStats'
import { useCategories } from '../../composables/useCategories'
import { categoryName } from '../../lib/categories'
import { formatCurrency } from '../../lib/format'
import { lastCompleteMonth } from '../../lib/cashflowStats'

const MAX_ROWS = 6

defineProps<{ source?: string }>()

const { t, te } = useI18n()
const statsStore = useCashflowStatsStore()
const categoriesStore = useCategories()

// The last complete month: the running one is only partly spent.
const month = computed(() => lastCompleteMonth())
const data = computed(() => statsStore.byCategory[month.value] ?? null)

onMounted(() => {
  if (!data.value) statsStore.fetchByCategory(month.value)
})

const rows = computed(() => {
  const lines = data.value?.categories ?? []
  const top = Number(lines[0]?.amount ?? 0)
  return lines.slice(0, MAX_ROWS).map((line, idx) => {
    const category = line.category_id === null ? undefined : categoriesStore.byId.get(line.category_id)
    return {
      key: line.category_id ?? 'none',
      name: category ? categoryName(category, t, te) : t('dashboardGrid.uncategorized'),
      width: top > 0 ? `${(Number(line.amount) / top) * 100}%` : '0%',
      amount: formatCurrency(line.amount, data.value?.currency),
      highlight: idx === 0,
    }
  })
})
</script>

<template>
  <div class="flex flex-col gap-3">
    <div v-for="row in rows" :key="row.key" class="grid grid-cols-[minmax(90px,160px)_minmax(0,1fr)_auto] items-center gap-3 text-sm">
      <span class="truncate font-semibold">{{ row.name }}</span>
      <span class="h-2.5 overflow-hidden rounded-full bg-elevated">
        <span class="block h-full rounded-full" :class="row.highlight ? 'bg-primary' : 'bg-accented'" :style="{ width: row.width }" />
      </span>
      <span class="text-right font-bold whitespace-nowrap">{{ row.amount }}</span>
    </div>
    <p v-if="data && rows.length === 0" class="text-sm text-muted">{{ t('dashboardGrid.noSpending') }}</p>
  </div>
</template>
