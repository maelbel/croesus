import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { invoke, isTauri } from '@tauri-apps/api/core'
import { ApiError } from '../src/api/client'
import { download, fileDate } from '../src/lib/download'
import { dataName, initialReportOptions, reportName, reportPath, reportScope } from '../src/lib/exportData'
import { useAuthStore } from '../src/stores/auth'

vi.mock('@tauri-apps/api/core', () => ({ isTauri: vi.fn(() => false), invoke: vi.fn() }))

const fetchMock = vi.fn()

beforeEach(() => {
  setActivePinia(createPinia())
  vi.clearAllMocks()
  vi.mocked(isTauri).mockReturnValue(false)
  fetchMock.mockResolvedValue(new Response('%PDF-1.4', { status: 200 }))
  vi.stubGlobal('fetch', fetchMock)
})

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('report options', () => {
  it("start from the app's language and view, with charts", () => {
    expect(initialReportOptions('fr', 'household')).toEqual({ scope: 'household', lang: 'fr', charts: true })
    expect(initialReportOptions('en', 'mine')).toEqual({ scope: 'mine', lang: 'en', charts: true })
    expect(initialReportOptions('de', 'mine').lang).toBe('en')
  })

  it('only ask for Household in a household', () => {
    expect(reportScope('household', true)).toBe('household')
    expect(reportScope('household', false)).toBe('mine')
    expect(reportScope('mine', true)).toBe('mine')
  })

  it('go in the query', () => {
    expect(reportPath({ scope: 'household', lang: 'fr', charts: false })).toBe(
      '/export/report.pdf?scope=household&lang=fr&charts=false',
    )
  })
})

describe('file names', () => {
  it('carry the date, and say Household', () => {
    expect(fileDate(new Date(2026, 0, 5))).toBe('2026-01-05')
    expect(dataName('2026-01-05')).toBe('croesus-export-2026-01-05.zip')
    expect(reportName('mine', '2026-01-05')).toBe('croesus-net-worth-2026-01-05.pdf')
    expect(reportName('household', '2026-01-05')).toBe('croesus-net-worth-household-2026-01-05.pdf')
  })
})

describe('download', () => {
  it('sends the login token, then saves through a link in a browser', async () => {
    useAuthStore().token = 'token'
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
    URL.createObjectURL = vi.fn(() => 'blob:report')
    URL.revokeObjectURL = vi.fn()

    expect(await download('/export/data.zip', 'croesus-export-2026-01-05.zip')).toBe(true)

    const [url, options] = fetchMock.mock.calls[0]
    expect(url).toMatch(/\/export\/data\.zip$/)
    expect(options.headers).toEqual({ Authorization: 'Bearer token' })
    const link = click.mock.contexts[0] as HTMLAnchorElement
    expect(link.href).toBe('blob:report')
    expect(link.download).toBe('croesus-export-2026-01-05.zip')
    expect(invoke).not.toHaveBeenCalled()
  })

  it('opens the Save dialog in the desktop app, with the bytes and the name', async () => {
    vi.mocked(isTauri).mockReturnValue(true)
    vi.mocked(invoke).mockResolvedValue(false)

    expect(await download('/export/report.pdf', 'croesus-net-worth-2026-01-05.pdf')).toBe(false)

    const [command, bytes, options] = vi.mocked(invoke).mock.calls[0]
    expect(command).toBe('save_file')
    expect(String.fromCharCode(...(bytes as Uint8Array))).toBe('%PDF-1.4')
    expect(options).toEqual({ headers: { 'x-file-name': 'croesus-net-worth-2026-01-05.pdf' } })
  })

  it("throws the API's error", async () => {
    fetchMock.mockResolvedValue(
      new Response(JSON.stringify({ detail: 'Rate limit exceeded' }), {
        status: 429,
        headers: { 'Content-Type': 'application/json' },
      }),
    )
    await expect(download('/export/data.zip', 'x.zip')).rejects.toEqual(new ApiError(429, 'Rate limit exceeded'))
  })
})
