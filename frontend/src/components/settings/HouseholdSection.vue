<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { isTauri } from '@tauri-apps/api/core'
import { useToast } from '@nuxt/ui/composables'
import { useHouseholdStore } from '../../stores/household'
import { useConfirm } from '../../composables/useConfirm'
import { canRemove, inviteLink } from '../../lib/household'
import { formatDate } from '../../lib/format'
import type { HouseholdMember } from '../../api/types'

const { t } = useI18n()
const toast = useToast()
const confirm = useConfirm()
const store = useHouseholdStore()

// An invite link opens this app's /join page in a browser: the desktop shell has no web address
// to put in it, so invites are made from the web app.
const canInvite = !isTauri()

const household = computed(() => store.household)
const isOwner = computed(() => household.value?.your_role === 'owner')
const name = ref('')
const savingName = ref(false)
const inviting = ref(false)
// The link of the invite just created: its token is never shown again.
const newLink = ref<string | null>(null)

onMounted(async () => {
  try {
    await store.fetch()
    name.value = store.household?.name ?? ''
  } catch {
    toast.add({ title: t('household.loadFailed'), color: 'rust' })
  }
})

async function invite() {
  inviting.value = true
  try {
    const created = await store.invite()
    newLink.value = inviteLink(window.location.origin, created.token)
  } catch {
    toast.add({ title: t('household.inviteFailed'), color: 'rust' })
  } finally {
    inviting.value = false
  }
}

async function copyLink() {
  if (!newLink.value) return
  try {
    await navigator.clipboard.writeText(newLink.value)
    toast.add({ title: t('household.linkCopied'), color: 'primary' })
  } catch {
    toast.add({ title: t('household.copyFailed'), color: 'rust' })
  }
}

async function revoke(inviteId: number) {
  try {
    await store.revoke(inviteId)
  } catch {
    toast.add({ title: t('household.actionFailed'), color: 'rust' })
  }
}

async function saveName() {
  savingName.value = true
  try {
    await store.rename(name.value)
    name.value = store.household?.name ?? ''
  } catch {
    toast.add({ title: t('household.actionFailed'), color: 'rust' })
  } finally {
    savingName.value = false
  }
}

async function removeMember(member: HouseholdMember) {
  const leaving = member.is_you
  const confirmed = await confirm(
    leaving ? t('household.leaveConfirm') : t('household.removeConfirm', { name: member.name }),
    { confirmLabel: leaving ? t('household.leave') : t('household.remove'), confirmColor: 'rust' },
  )
  if (!confirmed) return
  try {
    await store.remove(member.user_id)
    if (leaving) newLink.value = null
  } catch {
    toast.add({
      title: leaving && isOwner.value ? t('household.ownerLeavesLast') : t('household.actionFailed'),
      color: 'rust',
    })
  }
}
</script>

<template>
  <div class="flex flex-col gap-4">
    <span class="text-[12.5px] text-muted">{{ t('household.description') }}</span>

    <div v-if="household" class="neu-surface flex flex-col divide-y divide-default bg-default">
      <form v-if="isOwner" class="flex items-end gap-3 px-5 py-4" @submit.prevent="saveName">
        <UFormField :label="t('household.nameLabel')" class="flex-1">
          <UInput v-model="name" :placeholder="t('household.defaultName')" maxlength="100" class="w-full" />
        </UFormField>
        <UButton type="submit" :loading="savingName" variant="outline" color="neutral">{{ t('common.save') }}</UButton>
      </form>
      <div v-else class="px-5 py-4 text-[14.5px] font-semibold">{{ household.name || t('household.defaultName') }}</div>

      <div v-for="member in household.members" :key="member.user_id" class="flex items-center gap-3.5 px-5 py-3.5">
        <UIcon name="i-lucide-user" class="size-5 flex-none text-muted" />
        <span class="flex min-w-0 flex-1 flex-wrap items-center gap-2 text-[14px]">
          <span class="truncate font-semibold">{{ member.name }}</span>
          <UBadge v-if="member.is_you" color="neutral" variant="subtle" size="sm">{{ t('household.you') }}</UBadge>
          <UBadge v-if="member.role === 'owner'" color="primary" variant="subtle" size="sm">{{ t('household.owner') }}</UBadge>
        </span>
        <UButton
          v-if="canRemove(household.your_role, member.is_you)"
          size="sm"
          color="rust"
          variant="ghost"
          class="flex-none"
          @click="removeMember(member)"
        >
          {{ canRemove(household.your_role, member.is_you) === 'leave' ? t('household.leave') : t('household.remove') }}
        </UButton>
      </div>
    </div>

    <div class="neu-surface flex flex-col gap-4 bg-default p-5">
      <span class="flex flex-col gap-0.5">
        <span class="text-[14.5px] font-semibold">{{ t('household.inviteTitle') }}</span>
        <span class="text-[12.5px] text-muted">{{ canInvite ? t('household.inviteDescription') : t('household.inviteFromWeb') }}</span>
      </span>
      <div v-if="newLink" class="flex flex-col gap-2">
        <div class="flex gap-2">
          <UInput :model-value="newLink" readonly class="min-w-0 flex-1" :aria-label="t('household.inviteLink')" />
          <UButton icon="i-lucide-copy" color="primary" @click="copyLink">{{ t('household.copy') }}</UButton>
        </div>
        <span class="text-[12.5px] text-muted">{{ t('household.linkShownOnce') }}</span>
      </div>
      <div v-if="canInvite">
        <UButton :loading="inviting" icon="i-lucide-user-plus" @click="invite">{{ t('household.invite') }}</UButton>
      </div>

      <div v-if="household?.pending_invites.length" class="flex flex-col divide-y divide-default">
        <span class="pb-2 text-[12.5px] font-semibold text-muted">{{ t('household.pendingTitle') }}</span>
        <div v-for="pending in household.pending_invites" :key="pending.id" class="flex items-center gap-3 py-2.5">
          <span class="flex-1 text-[13.5px]">
            {{ t('household.pendingLine', { name: pending.created_by, date: formatDate(pending.expires_at) }) }}
          </span>
          <UButton size="sm" color="neutral" variant="ghost" @click="revoke(pending.id)">{{ t('household.revoke') }}</UButton>
        </div>
      </div>
    </div>
  </div>
</template>
