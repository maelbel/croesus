import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { api, ApiError } from '../src/api/client'
import { i18n } from '../src/i18n'
import { canRemove, inviteLink, joinError, oidcErrorKey } from '../src/lib/household'
import { useAuthStore } from '../src/stores/auth'
import { useHouseholdStore } from '../src/stores/household'
import { useOidcCallback } from '../src/composables/useOidcCallback'
import { routes } from '../src/router'
import type { Household } from '../src/api/types'

vi.mock('../src/api/client', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../src/api/client')>()),
  api: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), put: vi.fn(), delete: vi.fn(), postForm: vi.fn() },
}))

beforeEach(() => {
  setActivePinia(createPinia())
  i18n.global.locale.value = 'en'
  localStorage.clear()
  vi.clearAllMocks()
})

const HOUSEHOLD: Household = {
  id: 1,
  name: null,
  your_role: 'owner',
  members: [{ user_id: 1, name: 'Alex', role: 'owner', is_you: true }],
  pending_invites: [],
}

describe('invite links', () => {
  it("open this app's join page with the token", () => {
    expect(inviteLink('https://croesus.example/', 'a+b/c=')).toBe('https://croesus.example/join?token=a%2Bb%2Fc%3D')
  })

  it('reach the join page outside the shell, without a login', () => {
    expect(routes.find((r) => r.path === '/join')?.meta).toEqual({ standalone: true })
  })
})

describe('joining', () => {
  it.each([
    [new ApiError(404, 'Invite not found'), false, 'invalid'],
    [new ApiError(409, 'Username already taken'), false, 'usernameTaken'],
    [new ApiError(409, 'Already in a household'), true, 'alreadyMember'],
    [new ApiError(422, 'too short'), false, 'passwordTooShort'],
    [new ApiError(500, 'boom'), false, 'failed'],
    [new Error('offline'), false, 'failed'],
  ])('explains %s', (error, withExistingLogin, expected) => {
    expect(joinError(error, withExistingLogin as boolean)).toBe(expected)
  })

  it('signs in as the new member', async () => {
    vi.mocked(api.post).mockResolvedValue({ access_token: 'member-token', token_type: 'bearer' })

    await useHouseholdStore().join({ token: 't', username: 'bea', password: 'long enough pass', display_name: null })

    expect(api.post).toHaveBeenCalledWith('/household/join', expect.objectContaining({ token: 't', username: 'bea' }))
    expect(useAuthStore().token).toBe('member-token')
  })

  it('joins with the current login', async () => {
    vi.mocked(api.post).mockResolvedValue(HOUSEHOLD)
    const store = useHouseholdStore()

    await store.joinWithThisLogin('t')

    expect(api.post).toHaveBeenCalledWith('/household/join/existing', { token: 't' })
    expect(store.household).toEqual(HOUSEHOLD)
  })

  it('previews the invite with the token in the query', async () => {
    vi.mocked(api.get).mockResolvedValue({ household_name: null, invited_by: 'Alex' })
    await useHouseholdStore().preview('a+b')
    expect(api.get).toHaveBeenCalledWith('/household/invites/preview?token=a%2Bb')
  })
})

describe('the household', () => {
  it('is null until the first invite, then reloaded with it', async () => {
    const store = useHouseholdStore()
    vi.mocked(api.get).mockResolvedValueOnce({ household: null })
    await store.fetch()
    expect(store.household).toBeNull()

    vi.mocked(api.post).mockResolvedValue({ id: 3, token: 'secret', expires_at: '2026-12-19T12:00:00' })
    vi.mocked(api.get).mockResolvedValueOnce({ household: HOUSEHOLD })
    const created = await store.invite()

    expect(created.token).toBe('secret')
    expect(store.household).toEqual(HOUSEHOLD)
  })

  it('is renamed, or unnamed when blank', async () => {
    vi.mocked(api.patch).mockResolvedValue(HOUSEHOLD)
    await useHouseholdStore().rename('  ')
    expect(api.patch).toHaveBeenCalledWith('/household', { name: null })
  })

  it('lets the owner remove others, and anyone leave', () => {
    expect(canRemove('owner', false)).toBe('remove')
    expect(canRemove('owner', true)).toBe('leave')
    expect(canRemove('member', true)).toBe('leave')
    expect(canRemove('member', false)).toBeNull()
  })
})

describe('SSO errors', () => {
  it('are explained for the ones about invites', () => {
    expect(oidcErrorKey('not_invited')).toBe('login.errors.notInvited')
    expect(oidcErrorKey('invite_invalid')).toBe('login.errors.inviteInvalid')
    expect(oidcErrorKey('nonce_mismatch')).toBeNull()
  })

  it('show on the login screen when the callback comes back with one', () => {
    history.replaceState(null, '', '/#error=not_invited')
    useOidcCallback().consume()
    expect(useAuthStore().error).toBe(i18n.global.t('login.errors.notInvited'))
    expect(window.location.hash).toBe('')
  })
})
