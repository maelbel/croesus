import { invoke, isTauri } from '@tauri-apps/api/core'
import { ApiError, resolveBaseUrl } from '../api/client'
import { useAuthStore } from '../stores/auth'

/** A file from the API, as a Blob: the request carries the login token, which a plain link can't. */
export async function fetchFile(path: string): Promise<Blob> {
  const auth = useAuthStore()
  const headers: Record<string, string> = auth.token ? { Authorization: `Bearer ${auth.token}` } : {}
  const response = await fetch(`${resolveBaseUrl()}${path}`, { headers })
  if (response.status === 401) auth.logout()
  if (!response.ok) {
    const body = await response.json().catch(() => ({}))
    throw new ApiError(response.status, body.detail ?? response.statusText)
  }
  return response.blob()
}

/** Saves the file where the user chooses. In the desktop app that's the system's Save dialog (false
 * when they cancel it), since its web view ignores a download link; in a browser, the usual download. */
export async function saveFile(name: string, file: Blob): Promise<boolean> {
  if (isTauri()) {
    const bytes = new Uint8Array(await file.arrayBuffer())
    return invoke<boolean>('save_file', bytes, { headers: { 'x-file-name': name } })
  }
  const url = URL.createObjectURL(file)
  try {
    const link = document.createElement('a')
    link.href = url
    link.download = name
    document.body.appendChild(link)
    link.click()
    link.remove()
  } finally {
    // After the click has started the download, not before.
    setTimeout(() => URL.revokeObjectURL(url), 0)
  }
  return true
}

/** Fetches the file and saves it. False when the user cancelled the desktop Save dialog. */
export async function download(path: string, name: string): Promise<boolean> {
  return saveFile(name, await fetchFile(path))
}

/** Today as YYYY-MM-DD, in the user's time zone, for a file name. */
export function fileDate(today: Date = new Date()): string {
  const pad = (value: number) => String(value).padStart(2, '0')
  return `${today.getFullYear()}-${pad(today.getMonth() + 1)}-${pad(today.getDate())}`
}
