/** Which screen the app shell shows while it starts, and once it has. */
export type BootScreen = 'onboarding' | 'unreachable' | 'starting' | 'standalone' | 'login' | 'app'

export interface BootState {
  /** The desktop app's first launch, asking local or remote. */
  onboarding: boolean
  unreachable: boolean
  /** /health answered. */
  backendReady: boolean
  /** /auth/status answered, so authEnabled can be trusted (#214). */
  authKnown: boolean
  authEnabled: boolean
  signedIn: boolean
  /** The route shows on its own, like an invite link's page (#204). */
  standaloneRoute: boolean
}

/** The app is shown only once it's known whether sign-in is required: until then authEnabled reads
 * false, and showing the app would mount its pages and send requests that get a 401 (#214). */
export function bootScreen(state: BootState): BootScreen {
  if (state.onboarding) return 'onboarding'
  if (state.unreachable) return 'unreachable'
  if (!state.backendReady || !state.authKnown) return 'starting'
  if (state.standaloneRoute && state.authEnabled) return 'standalone'
  if (state.authEnabled && !state.signedIn) return 'login'
  return 'app'
}
