import { defineStore } from 'pinia'
import { ref } from 'vue'

/** Lets a page override the header's kicker/title beyond the route's static
 * `meta.kicker`/`meta.title` — used by pages whose title is data-driven
 * (e.g. an account's own name) rather than a fixed translated string — and
 * add a muted line under the title (Pulse's "6 things across your apps…"). */
export const usePageTitleStore = defineStore('pageTitle', () => {
  const kicker = ref<string | null>(null)
  const title = ref<string | null>(null)
  const subtitle = ref<string | null>(null)

  function setTitle(newKicker: string, newTitle: string, newSubtitle: string | null = null) {
    kicker.value = newKicker
    title.value = newTitle
    subtitle.value = newSubtitle
  }

  function clearTitle() {
    kicker.value = null
    title.value = null
    subtitle.value = null
  }

  return { kicker, title, subtitle, setTitle, clearTitle }
})
