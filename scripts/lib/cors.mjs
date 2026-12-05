// Origins the backend must allow (CORS_ORIGINS) for a self-hosted instance.
// Kept free of prompts and file access so it can be tested on its own.

export const DEFAULT_FRONTEND_PORT = '8080'

// Origins a packaged desktop app is served from (macOS/Linux, then Windows).
export const TAURI_ORIGINS = ['tauri://localhost', 'http://tauri.localhost']

// The web frontend docker compose serves, on this machine.
export function localWebOrigin(frontendPort) {
  return `http://localhost:${frontendPort || DEFAULT_FRONTEND_PORT}`
}

// Docker compose always serves the web frontend, so its origin is always
// allowed: the public one when given, localhost on FRONTEND_PORT otherwise.
export function remoteModeOrigins({ webOrigin, frontendPort }) {
  const web = (webOrigin ?? '').trim().replace(/\/+$/, '') || localWebOrigin(frontendPort)
  return [web, ...TAURI_ORIGINS]
}
