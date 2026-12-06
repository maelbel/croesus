<script setup lang="ts">
import { useCashAccounts } from '../../../composables/useCashAccounts'
import CashflowInbox from '../CashflowInbox.vue'

const accounts = useCashAccounts()
</script>

<template>
  <CashflowInbox :accounts="accounts" />
</template>
