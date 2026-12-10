import { describe, expect, it } from 'vitest'
import { createI18n } from 'vue-i18n'
import en from '../src/locales/en'
import fr from '../src/locales/fr'

// Every message must compile: vue-i18n reads `|` as a plural separator and `{…}` as a placeholder,
// so a stray one ("Pipe |") breaks the component that shows it, at runtime only. Write a literal
// `|` as {'|'}.

type Messages = { [key: string]: string | Messages }

function keys(messages: Messages, prefix = ''): string[] {
  return Object.entries(messages).flatMap(([key, value]) =>
    typeof value === 'string' ? [`${prefix}${key}`] : keys(value, `${prefix}${key}.`),
  )
}

describe.each([
  ['en', en],
  ['fr', fr],
])('%s messages', (locale, messages) => {
  const i18n = createI18n({ legacy: false, locale, messages: { [locale]: messages }, missingWarn: false, fallbackWarn: false })

  it.each(keys(messages as Messages))('%s compiles', (key) => {
    expect(() => i18n.global.t(key, {})).not.toThrow()
  })
})
