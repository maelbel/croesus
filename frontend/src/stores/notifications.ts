import { defineStore } from 'pinia'
import { ref } from 'vue'
import { api } from '../api/client'
import type { NotificationSettings } from '../api/types'
import { editable } from '../lib/notifications'

/** Your notification choices (#178). A change is shown at once and undone if the server refuses it. */
export const useNotificationsStore = defineStore('notifications', () => {
  const settings = ref<NotificationSettings | null>(null)

  async function fetch() {
    settings.value = await api.get<NotificationSettings>('/notifications/settings')
  }

  async function save(change: Partial<Omit<NotificationSettings, 'channels'>>) {
    const saved = settings.value
    if (saved === null) return
    settings.value = { ...saved, ...change }
    try {
      settings.value = await api.put<NotificationSettings>('/notifications/settings', editable(settings.value))
    } catch (error) {
      settings.value = saved
      throw error
    }
  }

  return { settings, fetch, save }
})
