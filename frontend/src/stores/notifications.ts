import { defineStore } from 'pinia'
import { ref } from 'vue'
import { api } from '../api/client'
import type { EmailSaved, NotificationSettings } from '../api/types'
import { type Editable, editable } from '../lib/notifications'

/** Your notification choices (#178). A change is shown at once and undone if the server refuses it. */
export const useNotificationsStore = defineStore('notifications', () => {
  const settings = ref<NotificationSettings | null>(null)

  async function fetch() {
    settings.value = await api.get<NotificationSettings>('/notifications/settings')
  }

  async function save(change: Partial<Editable>) {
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

  // The address (#178, e-mail): each call is followed by a reload, so the channels and whether the
  // address is confirmed always come from the server. A failure leaves the settings as they were.

  /** Saves the address and the e-mails' language; returns whether a code was sent to confirm it. */
  async function saveEmail(email: string, language: 'en' | 'fr'): Promise<boolean> {
    const saved = await api.put<EmailSaved>('/notifications/email', { email, language })
    await fetch()
    return saved.code_sent
  }

  async function confirmEmail(code: string) {
    await api.post('/notifications/email/confirm', { code })
    await fetch()
  }

  async function removeEmail() {
    await api.delete('/notifications/email')
    await fetch()
  }

  return { settings, fetch, save, saveEmail, confirmEmail, removeEmail }
})
