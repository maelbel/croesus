import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { api } from '../src/api/client'

const fetchMock = vi.fn()

beforeEach(() => {
  setActivePinia(createPinia())
  fetchMock.mockResolvedValue(new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } }))
  vi.stubGlobal('fetch', fetchMock)
})

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('api client', () => {
  it('sends JSON bodies as application/json', async () => {
    await api.post('/x', { a: 1 })
    const [, options] = fetchMock.mock.calls[0]
    expect(options.headers['Content-Type']).toBe('application/json')
    expect(options.body).toBe('{"a":1}')
  })

  it('lets the browser set the multipart Content-Type for file uploads', async () => {
    const form = new FormData()
    form.append('file', new File(['x'], 'a.ofx'))

    await api.postForm('/upload', form)

    const [, options] = fetchMock.mock.calls[0]
    expect(options.method).toBe('POST')
    expect(options.body).toBe(form)
    expect(options.headers['Content-Type']).toBeUndefined()
  })
})
