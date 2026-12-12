<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import { useScopeStore, type Scope } from '../stores/scope'

// Mine / Household (#206), next to the net worth it changes: shown only once you're in a household.
const { t } = useI18n()
const scopeStore = useScopeStore()

const options: Scope[] = ['mine', 'household']
</script>

<template>
  <div v-if="scopeStore.available" role="group" :aria-label="t('scope.label')" class="flex flex-none rounded-full bg-accented p-1" data-scope-switch>
    <button
      v-for="option in options"
      :key="option"
      type="button"
      :aria-pressed="scopeStore.scope === option"
      class="min-h-9 cursor-pointer rounded-full px-3 text-[13px] font-bold whitespace-nowrap"
      :class="scopeStore.scope === option ? 'bg-default text-primary shadow-sm' : 'text-muted hover:text-toned'"
      @click="scopeStore.choose(option)"
    >
      {{ t(`scope.${option}`) }}
    </button>
  </div>
</template>
