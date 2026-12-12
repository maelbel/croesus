import { useAuthStore } from '../stores/auth'
import { i18n } from '../i18n'
import { oidcErrorKey } from '../lib/household'

export function useOidcCallback() {
  function consume() {
    const hash = new URLSearchParams(window.location.hash.replace(/^#/, ''))
    const token = hash.get('token')
    const error = hash.get('error')
    if (!token && !error) return

    const authStore = useAuthStore()
    if (token) authStore.setToken(token)
    else if (error) {
      const key = oidcErrorKey(error)
      authStore.setError(key ? i18n.global.t(key) : error)
    }
    history.replaceState(null, '', window.location.pathname + window.location.search)
  }

  return { consume }
}
