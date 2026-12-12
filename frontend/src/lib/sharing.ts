/** Shared accounts and loans in a household (#205, #206). */

interface Sharable {
  owner?: { name: string } | null
  read_only?: boolean
}

/** Yours, as opposed to another member's item shared with you. */
export function isMine(item: Sharable): boolean {
  return !item.owner
}

/** Whether you can edit or delete it: never another member's shared item. */
export function canChange(item: Sharable): boolean {
  return !item.read_only
}

/** Your own items in Mine, everything you can read in Household. */
export function inScope<T extends Sharable>(items: T[], household: boolean): T[] {
  return household ? items : items.filter(isMine)
}

/** The login a token was issued to (its `sub`), to keep per-login choices apart; null without a
 * readable token, as when auth is off. */
export function tokenSubject(token: string | null): string | null {
  const payload = token?.split('.')[1]
  if (!payload) return null
  try {
    const json = atob(payload.replace(/-/g, '+').replace(/_/g, '/').padEnd(Math.ceil(payload.length / 4) * 4, '='))
    const sub = JSON.parse(json).sub
    return typeof sub === 'string' ? sub : null
  } catch {
    return null
  }
}
