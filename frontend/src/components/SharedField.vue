<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useAuthStore } from '../stores/auth'
import { useScopeStore } from '../stores/scope'

// "Shared with household" on the account and loan forms (#206): the other members see it, read
// only, in their Household view. Offered once you're in a household; an item still shared after
// you left can be unshared. Hidden when auth is off, as there's no one to share with.
const shared = defineModel<boolean>({ required: true })

const { t } = useI18n()
const authStore = useAuthStore()
const scopeStore = useScopeStore()

const disabled = computed(() => !scopeStore.available && !shared.value)
</script>

<template>
  <UFormField v-if="authStore.authEnabled" class="sm:col-span-2" :help="disabled ? t('sharing.noHousehold') : t('sharing.sharedHelp')">
    <USwitch v-model="shared" :disabled="disabled" :label="t('sharing.sharedLabel')" />
  </UFormField>
</template>
