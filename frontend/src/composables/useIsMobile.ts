import { onMounted, onUnmounted, ref, type Ref } from 'vue'

/** Tracks whether a media query currently matches (false until mounted). */
export function useMediaQuery(query: string): Ref<boolean> {
  const matches = ref(false)
  let mql: MediaQueryList | null = null

  function onChange(e: MediaQueryListEvent | MediaQueryList) {
    matches.value = e.matches
  }

  onMounted(() => {
    mql = window.matchMedia(query)
    onChange(mql)
    mql.addEventListener('change', onChange)
  })

  onUnmounted(() => {
    mql?.removeEventListener('change', onChange)
  })

  return matches
}

/** Tracks whether the viewport is currently below the app's mobile breakpoint — Tailwind's
 * default `sm`, used throughout via the `sm:` prefix (see App.vue). Used by WidgetGrid.vue to fall
 * back to a stacked, view-only layout — a plain `@media` rule can't do this alone since each
 * widget's grid position is a computed inline style, not CSS. */
export function useIsMobile(): Ref<boolean> {
  return useMediaQuery('(max-width: 639.98px)')
}
