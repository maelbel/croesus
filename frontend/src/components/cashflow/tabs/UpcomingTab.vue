<script setup lang="ts">
import { useCashAccounts } from '../../../composables/useCashAccounts'
import UpcomingPanel from '../UpcomingPanel.vue'

const accounts = useCashAccounts()
</script>

<template>
  <UpcomingPanel :accounts="accounts" />
</template>
