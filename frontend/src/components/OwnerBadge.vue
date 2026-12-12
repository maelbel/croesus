<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import type { Owner } from '../api/types'

// Whose an account or loan is in a household (#206): "Owned by Bea" on another member's shared
// item, "Shared" on one of yours the household sees. Nothing on a private one.
defineProps<{ item: { owner?: Owner | null; shared?: boolean } }>()

const { t } = useI18n()
</script>

<template>
  <span
    v-if="item.owner"
    class="inline-flex items-center gap-1 rounded-full bg-accented px-2 py-0.5 text-xs font-bold text-toned"
    data-owner
  >
    <UIcon name="i-lucide-user" class="size-3" aria-hidden="true" />
    {{ t('sharing.ownedBy', { name: item.owner.name }) }}
  </span>
  <span
    v-else-if="item.shared"
    class="inline-flex items-center gap-1 rounded-full bg-accented px-2 py-0.5 text-xs font-bold text-toned"
    data-shared
  >
    <UIcon name="i-lucide-users" class="size-3" aria-hidden="true" />
    {{ t('sharing.shared') }}
  </span>
</template>
