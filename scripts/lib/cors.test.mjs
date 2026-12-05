import assert from 'node:assert/strict'
import { test } from 'node:test'
import { localWebOrigin, remoteModeOrigins } from './cors.mjs'

const TAURI = ['tauri://localhost', 'http://tauri.localhost']

test('a blank web origin keeps the local web frontend', () => {
  assert.deepEqual(remoteModeOrigins({ webOrigin: '', frontendPort: '' }), ['http://localhost:8080', ...TAURI])
  assert.deepEqual(remoteModeOrigins({ webOrigin: undefined, frontendPort: undefined }), [
    'http://localhost:8080',
    ...TAURI,
  ])
})

test('the local web origin follows FRONTEND_PORT', () => {
  assert.equal(localWebOrigin('9988'), 'http://localhost:9988')
  assert.deepEqual(remoteModeOrigins({ webOrigin: '  ', frontendPort: '9988' }), ['http://localhost:9988', ...TAURI])
})

test('a public origin replaces the localhost default', () => {
  assert.deepEqual(remoteModeOrigins({ webOrigin: 'https://croesus.example.com', frontendPort: '9988' }), [
    'https://croesus.example.com',
    ...TAURI,
  ])
})

test('trailing slashes and spaces are trimmed (browsers send origins without them)', () => {
  assert.deepEqual(remoteModeOrigins({ webOrigin: ' https://croesus.example.com/ ', frontendPort: '' }), [
    'https://croesus.example.com',
    ...TAURI,
  ])
})
