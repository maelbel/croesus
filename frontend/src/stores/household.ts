import { defineStore } from 'pinia'
import { ref } from 'vue'
import { api } from '../api/client'
import { useAuthStore } from './auth'
import type {
  Household,
  HouseholdStatus,
  InviteCreated,
  InvitePreview,
  JoinRequest,
  TokenResponse,
} from '../api/types'

/** Your household (#204): its members and pending invites, and joining one from an invite link. */
export const useHouseholdStore = defineStore('household', () => {
  const household = ref<Household | null>(null)
  // The login whose household was last asked for, answered or not: until it's the current one,
  // whether you're in a household isn't known (#215). undefined: never asked.
  const loadedFor = ref<string | null | undefined>(undefined)

  async function fetch() {
    const token = useAuthStore().token
    try {
      household.value = (await api.get<HouseholdStatus>('/household')).household
    } catch (error) {
      // A first answer that fails leaves no household rather than another login's.
      if (loadedFor.value !== token) household.value = null
      throw error
    } finally {
      loadedFor.value = token
    }
  }

  /** A new invite's token, shown once; the household appears with your first invite. */
  async function invite(): Promise<InviteCreated> {
    const created = await api.post<InviteCreated>('/household/invites', {})
    await fetch()
    return created
  }

  async function revoke(inviteId: number) {
    await api.delete(`/household/invites/${inviteId}`)
    await fetch()
  }

  async function rename(name: string) {
    household.value = await api.patch<Household>('/household', { name: name.trim() || null })
  }

  /** Removes a member, or leaves when it's your own id. */
  async function remove(userId: number) {
    await api.delete(`/household/members/${userId}`)
    await fetch()
  }

  function preview(token: string) {
    return api.get<InvitePreview>(`/household/invites/preview?${new URLSearchParams({ token })}`)
  }

  /** Creates your login and joins; you're signed in as the new member afterwards. */
  async function join(request: JoinRequest) {
    const result = await api.post<TokenResponse>('/household/join', request)
    useAuthStore().setToken(result.access_token)
  }

  async function joinWithThisLogin(token: string) {
    household.value = await api.post<Household>('/household/join/existing', { token })
    loadedFor.value = useAuthStore().token
  }

  return { household, loadedFor, fetch, invite, revoke, rename, remove, preview, join, joinWithThisLogin }
})
