<script setup lang="ts">
import { useCashAccounts } from '../../../composables/useCashAccounts'
import CategoriesManager from '../CategoriesManager.vue'
import RulesManager from '../RulesManager.vue'

const accounts = useCashAccounts()
</script>

<template>
  <div class="flex flex-col gap-10">
    <RulesManager :accounts="accounts" />
    <CategoriesManager />
  </div>
</template>
