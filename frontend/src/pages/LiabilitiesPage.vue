<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import type { Liability } from '../api/types'
import { formatCurrency } from '../lib/format'
import { usePageAction } from '../composables/usePageAction'
import { usePageTitle } from '../composables/usePageTitle'
import { useFxRatesStore } from '../stores/fxRates'
import { useLiabilitiesStore } from '../stores/liabilities'
import LiabilitiesList from '../components/liabilities/LiabilitiesList.vue'
import LiabilityDetails from '../components/liabilities/LiabilityDetails.vue'
import LiabilityFormModal from '../components/liabilities/LiabilityFormModal.vue'
import PageLoadingSkeleton from '../components/PageLoadingSkeleton.vue'

// Wealth › Liabilities, as the artboard draws it: the loans, and the selected one's details beside
// them (below them on narrow screens). /liabilities/:id selects a loan, so links to it keep working;
// without one, the first loan is shown.
const props = defineProps<{ id?: string }>()

const { t } = useI18n()
const router = useRouter()
const fxRatesStore = useFxRatesStore()
const liabilitiesStore = useLiabilitiesStore()

// Mine / Household (#206): the list follows the switch; a shared loan opens from a link in either scope.
const liabilities = computed(() => liabilitiesStore.visibleLiabilities)
const initialLoading = computed(() => liabilitiesStore.loading && liabilities.value.length === 0)

// Each loan in its own currency; the sums in the reference one.
const totalLeft = computed(() => liabilities.value.reduce((sum, l) => sum + fxRatesStore.convert(Number(l.remaining_amount), l.currency), 0))
const totalMonthly = computed(() => liabilities.value.reduce((sum, l) => sum + fxRatesStore.convert(Number(l.monthly_payment ?? 0), l.currency), 0))
usePageTitle(
  () =>
    liabilities.value.length
      ? t('liabilities.kicker', { count: liabilities.value.length, left: formatCurrency(totalLeft.value), monthly: formatCurrency(totalMonthly.value) }, liabilities.value.length)
      : t('router.liabilities.kicker'),
  () => t('router.liabilities.title'),
)

const form = ref<InstanceType<typeof LiabilityFormModal> | null>(null)
usePageAction(() => t('liabilities.addLiability'), () => form.value?.openCreate())

const sorted = computed(() => [...liabilities.value].sort((a, b) => a.name.localeCompare(b.name)))
const selected = computed<Liability | null>(
  () => (props.id ? liabilitiesStore.find(Number(props.id)) : undefined) ?? sorted.value[0] ?? null,
)
// A bad or deleted id in the URL falls back to the list.
watch(
  () => [props.id, liabilitiesStore.allLiabilities.length, liabilitiesStore.loading] as const,
  ([id, , loading]) => {
    if (id && !loading && liabilitiesStore.allLiabilities.length && !liabilitiesStore.find(Number(id))) {
      router.replace({ name: 'liabilities' })
    }
  },
  { immediate: true },
)

const details = ref<HTMLElement | null>(null)
function select(liability: Liability) {
  router.replace({ name: 'liability', params: { id: String(liability.id) } })
  // On a narrow screen the details sit below the list: bring them into view.
  if (window.matchMedia('(max-width: 1000px)').matches) nextTick(() => details.value?.scrollIntoView({ block: 'start', behavior: 'smooth' }))
}
</script>

<template>
  <div class="flex flex-col gap-6">
    <LiabilityFormModal ref="form" @created="select" />

    <PageLoadingSkeleton v-if="initialLoading" />

    <div v-else-if="liabilities.length || selected" class="flex flex-wrap items-start gap-5">
      <LiabilitiesList :liabilities="liabilities" :selected-id="selected?.id ?? null" @select="select" />
      <div ref="details" class="flex min-w-0 flex-[999_1_600px] scroll-mt-20">
        <LiabilityDetails v-if="selected" :key="selected.id" :liability="selected" @edit="form?.openEdit($event)" />
      </div>
    </div>

    <UEmpty v-else icon="i-lucide-landmark" :title="t('liabilities.emptyTitle')" :description="t('liabilities.emptyDescription')" class="neu-inset" />
  </div>
</template>
