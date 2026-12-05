import { useI18n } from 'vue-i18n'
import type { AppInfo } from '../api/types'

/** An app's translated name, falling back to the server's English name for an app this build has
 * no translation for (e.g. a newer server). */
export function useAppLabel() {
  const { t, te } = useI18n()
  return (app: AppInfo) => {
    const key = `router.${app.id}.title`
    return te(key) ? t(key) : app.name
  }
}
