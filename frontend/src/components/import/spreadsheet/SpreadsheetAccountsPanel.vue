<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useValuationImportStore } from '../../../stores/valuationImport'

// Which of your accounts each name in the file is: the account column's names (one row per value)
// or the columns' headers (one column per account). A name like one of your accounts is
// pre-selected; you confirm it, pick another, or skip it. Only your own accounts are offered,
// never another member's shared one. Names come from the file and are rendered as plain text.
defineProps<{ labels: string[] }>()

const { t } = useI18n()
const flow = useValuationImportStore()

const SKIP = 'skip'
const options = computed(() => [
  ...flow.accounts.map((account) => ({ label: `${account.name} · ${account.currency}`, value: String(account.id) })),
  { label: t('valuationImport.skip'), value: SKIP },
])

function current(label: string): string | undefined {
  const mapping = flow.draft?.accounts ?? {}
  if (!(label in mapping)) return undefined
  return mapping[label] === null ? SKIP : String(mapping[label])
}

function choose(label: string, value: string) {
  flow.mapAccount(label, value === SKIP ? null : Number(value))
}
</script>

<template>
  <section aria-labelledby="valuations-accounts-title" class="neu-surface bg-default px-6 py-5">
    <h2 id="valuations-accounts-title" class="text-lg font-extrabold">{{ t('valuationImport.accountsTitle') }}</h2>
    <p class="mt-1 mb-4 text-sm text-muted">{{ t('valuationImport.accountsHint') }}</p>
    <p v-if="!flow.accounts.length" class="text-sm text-warning">{{ t('valuationImport.noAccounts') }}</p>
    <ul class="m-0 grid list-none grid-cols-[repeat(auto-fill,minmax(280px,1fr))] gap-x-6 gap-y-3 p-0">
      <li v-for="(label, index) in labels" :key="label" class="flex flex-col gap-1">
        <label :for="`valuation-account-${index}`" class="truncate font-mono text-[13px] text-toned" :title="label">{{ label }}</label>
        <USelect
          :id="`valuation-account-${index}`"
          :model-value="current(label)"
          :items="options"
          :placeholder="t('valuationImport.pickAccount')"
          class="w-full"
          :ui="{ base: current(label) === undefined ? 'min-h-11 ring-warning' : 'min-h-11' }"
          @update:model-value="choose(label, $event as string)"
        />
      </li>
    </ul>
  </section>
</template>
