<script setup lang="ts">
import { nextTick, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute } from 'vue-router'
import { CASHFLOW_TAB_LABELS, CASHFLOW_TABS, cashflowTab } from '../../lib/cashflowTabs'

// Cash flow's sections as the design draws them: a row of links, the open one underlined.
const { t } = useI18n()
const route = useRoute()
const nav = ref<HTMLElement | null>(null)

// On a phone the row scrolls sideways: keep the open section in view.
function revealCurrent() {
  nextTick(() => nav.value?.querySelector('[aria-current="page"]')?.scrollIntoView({ block: 'nearest', inline: 'nearest' }))
}
onMounted(revealCurrent)
watch(() => route.name, revealCurrent)
</script>

<template>
  <!-- The grey line is drawn inside the row (not as its border) so the open tab's underline sits on it without
       sticking out: a scrolling row would otherwise scroll up and down by that pixel. -->
  <nav
    ref="nav"
    :aria-label="t('cashflow.sections')"
    class="flex gap-1 overflow-x-auto shadow-[inset_0_-1px_0_var(--ui-border)] [scrollbar-width:none]"
  >
    <RouterLink
      v-for="tab in CASHFLOW_TABS"
      :key="tab"
      :to="cashflowTab(tab)"
      class="flex-none border-b-2 border-transparent px-3.5 py-2.5 text-sm font-bold whitespace-nowrap text-muted no-underline hover:text-toned"
      exact-active-class="!border-primary !text-highlighted"
    >
      {{ t(CASHFLOW_TAB_LABELS[tab]) }}
    </RouterLink>
  </nav>
</template>
