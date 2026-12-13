import { describe, expect, it } from 'vitest'
import { bootScreen, type BootState } from '../src/lib/boot'

// The screen the app shell shows while it starts (#214).

/** The backend up, sign-in on and its status known, not signed in. */
const READY: BootState = {
  onboarding: false,
  unreachable: false,
  backendReady: true,
  authKnown: true,
  authEnabled: true,
  signedIn: false,
  standaloneRoute: false,
}

const screen = (state: Partial<BootState>) => bootScreen({ ...READY, ...state })

describe('bootScreen', () => {
  it("waits for /auth/status before showing the app, so no page mounts and sends a request that gets a 401", () => {
    // Until the status answers, authEnabled reads false: that alone must not let the app show.
    expect(screen({ authKnown: false, authEnabled: false })).toBe('starting')
    expect(screen({ authKnown: false, authEnabled: false, standaloneRoute: true })).toBe('starting')
    expect(screen({ backendReady: false, authKnown: false, authEnabled: false })).toBe('starting')
  })

  it('asks for a login with sign-in on, and shows the app once signed in', () => {
    expect(screen({})).toBe('login')
    expect(screen({ signedIn: true })).toBe('app')
  })

  it('shows the app with sign-in off, as before', () => {
    expect(screen({ authEnabled: false })).toBe('app')
  })

  it("shows an invite link's page on its own with sign-in on, signed in or not", () => {
    expect(screen({ standaloneRoute: true })).toBe('standalone')
    expect(screen({ standaloneRoute: true, signedIn: true })).toBe('standalone')
    expect(screen({ standaloneRoute: true, authEnabled: false })).toBe('app')
  })

  it('puts the first-launch question, then an unreachable backend, before anything else', () => {
    expect(screen({ onboarding: true, unreachable: true, authKnown: false })).toBe('onboarding')
    expect(screen({ unreachable: true, authKnown: false })).toBe('unreachable')
  })
})
