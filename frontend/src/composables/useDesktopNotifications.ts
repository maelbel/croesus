// The desktop app's side of desktop notifications (#178): it reads the outbox when it starts and
// every few minutes, shows each item as a system notification, and marks it shown. Only the desktop
// app in local mode does this: its sidecar is the one with the desktop channel.
import { ref } from 'vue'
import { isPermissionGranted, requestPermission, sendNotification } from '@tauri-apps/plugin-notification'
import { api } from '../api/client'
import type { OutboxItem } from '../api/types'
import { i18n } from '../i18n'
import { desktopText } from '../lib/desktopNotifications'

export const OUTBOX_CHECK_MS = 5 * 60 * 1000

/** Whether the system lets the app show notifications: null until asked. */
const permission = ref<'granted' | 'denied' | null>(null)
let timer: ReturnType<typeof setInterval> | null = null
let checking: Promise<number> | null = null

async function readPermission(): Promise<boolean> {
  const granted = await isPermissionGranted()
  permission.value = granted ? 'granted' : 'denied'
  return granted
}

/** Asks the system once, when a notification is switched on: never at launch. */
async function askPermission(): Promise<boolean> {
  if (await isPermissionGranted()) {
    permission.value = 'granted'
    return true
  }
  permission.value = (await requestPermission()) === 'granted' ? 'granted' : 'denied'
  return permission.value === 'granted'
}

async function showPending(): Promise<number> {
  // Not allowed: the items wait in the outbox, rather than being marked shown unseen.
  if (!(await readPermission())) return 0
  const items = await api.get<OutboxItem[]>('/notifications/outbox')
  if (items.length === 0) return 0
  const { t, locale } = i18n.global
  let shown = 0
  for (const item of items) {
    const text = desktopText(item, (key, params) => t(key, params ?? {}), locale.value)
    if (text === null) continue
    sendNotification(text)
    shown++
  }
  await api.post('/notifications/outbox/shown', { ids: items.map((item) => item.id) })
  return shown
}

/** Shows what's waiting now; a check already running is shared rather than doubled. */
function checkNow(): Promise<number> {
  checking ??= showPending().finally(() => {
    checking = null
  })
  return checking
}

function start() {
  if (timer !== null) return
  checkNow().catch(() => undefined)
  timer = setInterval(() => checkNow().catch(() => undefined), OUTBOX_CHECK_MS)
}

function stop() {
  if (timer !== null) clearInterval(timer)
  timer = null
}

export function useDesktopNotifications() {
  return { permission, start, stop, checkNow, askPermission, readPermission }
}
