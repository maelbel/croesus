<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import type { Payee } from '../../api/types'
import { categoryName } from '../../lib/categories'
import { useCategoriesStore } from '../../stores/categories'
import { usePayeesStore } from '../../stores/payees'

// Merging a payee by hand, as the "Payee details: merge & delete" artboard (state B) draws it: in
// place of the details, what moves, a search, the payees to pick from, then "Merge into …".
const props = defineProps<{ payee: Payee; busy: boolean }>()
const emit = defineEmits<{ merge: [into: Payee]; cancel: [] }>()

const { t, te } = useI18n()
const payeesStore = usePayeesStore()
const categoriesStore = useCategoriesStore()

const search = ref('')
const chosenId = ref<number | null>(null)
const options = computed(() => {
  const needle = search.value.trim().toLowerCase()
  return payeesStore.payees.filter((p) => p.id !== props.payee.id && (!needle || p.name.toLowerCase().includes(needle)))
})
const chosen = computed(() => (chosenId.value !== null ? payeesStore.byId.get(chosenId.value) : undefined))
const label = computed(() => props.payee.labels[0] ?? props.payee.name)

function sub(payee: Payee): string {
  const category = payee.top_category_id !== null ? categoriesStore.byId.get(payee.top_category_id) : undefined
  return t(
    'payees.rowCount',
    { category: category ? categoryName(category, t, te) : t('categories.none'), count: payee.transaction_count },
    payee.transaction_count,
  )
}

const ACTION = 'min-h-11 px-4 py-0 text-[13px] leading-normal'
</script>

<template>
  <section
    :aria-label="t('payees.mergeTitle', { name: payee.name })"
    class="flex min-w-0 flex-[999_1_560px] flex-col gap-4 rounded-2xl bg-elevated p-6 leading-normal"
  >
    <div>
      <h3 class="text-[15px] leading-normal !font-extrabold">{{ t('payees.mergeTitle', { name: payee.name }) }}</h3>
      <i18n-t keypath="payees.mergeWhat" tag="p" class="mt-1 text-sm text-toned">
        <template #count>{{ t('payees.duplicateCount', { count: payee.transaction_count }, payee.transaction_count) }}</template>
        <template #label><span class="font-mono text-[13px] text-highlighted">{{ label }}</span></template>
      </i18n-t>
    </div>
    <UInput
      v-model="search"
      type="search"
      class="w-full"
      autofocus
      :placeholder="t('payees.searchShort')"
      :aria-label="t('payees.search')"
      :ui="{ base: 'min-h-11 rounded-xl bg-default px-3.5 text-sm ring-1 ring-accented' }"
    />
    <div role="listbox" :aria-label="t('payees.allPayees')" class="max-h-[360px] overflow-y-auto rounded-xl bg-default">
      <p v-if="!options.length" class="px-4 py-6 text-center text-sm text-muted">{{ t('payees.nothingFound') }}</p>
      <!-- A row, not a pill: style.css rounds every Nuxt UI button, hence the important radius. -->
      <UButton
        v-for="option in options"
        :key="option.id"
        role="option"
        :aria-selected="option.id === chosenId"
        color="neutral"
        variant="ghost"
        class="flex min-h-15 w-full items-center gap-3 !rounded-none border-t border-l-[3px] border-t-default px-4 py-2.5 text-left leading-normal font-normal first-of-type:border-t-0"
        :class="option.id === chosenId ? 'border-l-primary bg-accented hover:bg-accented' : 'border-l-transparent'"
        @click="chosenId = option.id"
      >
        <UAvatar
          :text="option.name.charAt(0).toUpperCase() || '?'"
          size="lg"
          :ui="{ root: option.id === chosenId ? 'bg-elevated' : 'bg-accented', fallback: 'font-extrabold text-subtle' }"
          aria-hidden="true"
        />
        <span class="min-w-0 flex-1">
          <span class="block truncate text-[15px] font-bold text-highlighted">{{ option.name }}</span>
          <span class="block truncate text-[13px] text-muted">{{ sub(option) }}</span>
        </span>
      </UButton>
    </div>
    <div class="flex flex-wrap gap-2">
      <UButton
        :label="chosen ? t('payees.mergeInto', { name: chosen.name }) : t('payees.mergeChoose')"
        color="primary"
        :class="[ACTION, 'font-extrabold']"
        :disabled="!chosen"
        :loading="busy"
        @click="chosen && emit('merge', chosen)"
      />
      <UButton
        :label="t('common.cancel')"
        color="neutral"
        variant="outline"
        :class="[ACTION, 'border border-accented bg-transparent font-bold ring-0']"
        @click="emit('cancel')"
      />
    </div>
  </section>
</template>
