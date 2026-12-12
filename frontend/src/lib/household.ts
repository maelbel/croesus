import { ApiError } from '../api/client'

/** The backend refuses a shorter password for a new member (#204). */
export const MIN_PASSWORD_LENGTH = 12

/** The link an invitee opens: this app's own /join page, carrying the invite token. */
export function inviteLink(origin: string, token: string): string {
  return `${origin.replace(/\/$/, '')}/join?${new URLSearchParams({ token })}`
}

/** Why joining failed, as a `join.errors.*` key. */
export type JoinError = 'invalid' | 'usernameTaken' | 'alreadyMember' | 'passwordTooShort' | 'failed'

export function joinError(e: unknown, withExistingLogin: boolean): JoinError {
  if (!(e instanceof ApiError)) return 'failed'
  if (e.status === 404) return 'invalid'
  if (e.status === 409) return withExistingLogin ? 'alreadyMember' : 'usernameTaken'
  if (e.status === 422) return 'passwordTooShort'
  return 'failed'
}

/** The OIDC callback's error codes this app explains, as `login.errors.*` keys; others show as sent. */
const OIDC_ERRORS: Record<string, string> = {
  not_invited: 'login.errors.notInvited',
  invite_invalid: 'login.errors.inviteInvalid',
}

export function oidcErrorKey(code: string): string | null {
  return OIDC_ERRORS[code] ?? null
}

/** What the household section offers you: the owner manages everyone, a member only leaves. */
export function canRemove(yourRole: 'owner' | 'member', memberIsYou: boolean): 'remove' | 'leave' | null {
  if (memberIsYou) return 'leave'
  return yourRole === 'owner' ? 'remove' : null
}
