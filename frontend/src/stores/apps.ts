import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { api } from '../api/client'
import type { AppInfo } from '../api/types'
import { appForPath } from '../lib/apps'

// The apps the server knows about (GET /apps), in navigation order, with whether each is on for
// the current user. Hiding an app keeps its data — it only drops its page, nav entry and widgets.
export const useAppsStore = defineStore('apps', () => {
  const apps = ref<AppInfo[]>([])
  const loaded = ref(false)

  const enabledApps = computed(() => apps.value.filter((app) => app.enabled))
  const hiddenAppIds = computed(() => new Set(apps.value.filter((app) => !app.enabled).map((app) => app.id)))

  async function fetchAll() {
    apps.value = await api.get<AppInfo[]>('/apps')
    loaded.value = true
  }

  async function setEnabled(id: string, enabled: boolean) {
    const updated = await api.patch<AppInfo>(`/apps/${id}`, { enabled })
    apps.value = apps.value.map((app) => (app.id === id ? updated : app))
  }

  function isPathHidden(path: string): boolean {
    const app = appForPath(apps.value, path)
    return app !== null && !app.enabled
  }

  return { apps, loaded, enabledApps, hiddenAppIds, fetchAll, setEnabled, isPathHidden }
})
