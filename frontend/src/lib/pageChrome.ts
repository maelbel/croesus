import type { RouteLocationNormalized, Router } from 'vue-router'
import { usePageActionStore } from '../stores/pageActions'
import { usePageTitleStore } from '../stores/pageTitle'

/** Whether a navigation keeps the page that is on screen: every matched level renders the same
 * component, so Vue reuses the mounted instance (e.g. /accounts → /accounts/:id, or a query-only
 * change) and its setup — where `usePageAction`/`usePageTitle` run — doesn't run again. */
export function keepsPage(to: RouteLocationNormalized, from: RouteLocationNormalized): boolean {
  return (
    to.matched.length === from.matched.length &&
    to.matched.every((record, index) => record.components?.default === from.matched[index]?.components?.default)
  )
}

/** Clears the shell header's actions and title when the page changes, before the incoming page's
 * setup sets its own — not from the outgoing page's unmount (see usePageAction.ts for why that
 * races the next page's own call and can wipe its button).
 *
 * In `beforeResolve` rather than `beforeEach`: by then lazy route components are loaded, so two
 * routes showing the same page (each with its own loader) compare equal in `keepsPage`. When the
 * page is kept, nothing is cleared, since nothing would set it again. */
export function resetPageChromeOnPageChange(router: Router) {
  router.beforeResolve((to, from) => {
    if (keepsPage(to, from)) return
    usePageActionStore().clearPrimaryAction()
    usePageActionStore().clearSecondaryAction()
    usePageTitleStore().clearTitle()
  })
}
