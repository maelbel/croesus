import type { WrapperInsight, WrapperKey } from '../api/types'

/** The lines "Wrappers you could open" lists: those not opened (missing, or opened and empty),
 * leaving out the ones marked "Not for me" unless they're being shown again. */
export function wrapperLines(items: WrapperInsight[], showHidden = false): WrapperInsight[] {
  return items.filter((w) => w.status !== 'opened' && (showHidden || !w.hidden))
}

/** The wrappers you have, in the catalogue's order. */
export function heldWrappers(items: WrapperInsight[]): WrapperKey[] {
  return items.filter((w) => w.status === 'opened').map((w) => w.key)
}

/** How many lines are hidden among those that would otherwise be listed. */
export function hiddenCount(items: WrapperInsight[]): number {
  return items.filter((w) => w.status !== 'opened' && w.hidden).length
}

/** The hidden list after hiding or showing again one wrapper. */
export function toggleHidden(items: WrapperInsight[], key: WrapperKey, hide: boolean): WrapperKey[] {
  const hidden = new Set(items.filter((w) => w.hidden).map((w) => w.key))
  if (hide) hidden.add(key)
  else hidden.delete(key)
  return items.map((w) => w.key).filter((k) => hidden.has(k))
}
