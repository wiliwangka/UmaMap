import { describe, expect, it } from 'vitest'
import { format, formatDistance, formatSeconds, MESSAGES, secondaryName, type Key } from '../../src/i18n'
import { parsePrefs } from '../../src/store/prefs'

const names = (s: string) => [...new Set([...s.matchAll(/\{(\w+)/g)].map((m) => m[1]))].sort()

describe('translations', () => {
  const keys = Object.keys(MESSAGES['zh-Hant']) as Key[]
  it.each(['en', 'ja'] as const)('%s is complete and uses the same placeholders', (lang) => {
    for (const k of keys) {
      expect(MESSAGES[lang][k], k).not.toBe('')
      expect(names(MESSAGES[lang][k]), k).toEqual(names(MESSAGES['zh-Hant'][k]))
    }
  })
  it('fills placeholders and plurals', () => {
    expect(format('{n} {n|place|places}', { n: 1 })).toBe('1 place')
    expect(format('{n} {n|place|places}', { n: 0 })).toBe('0 places')
  })
})

describe('formatting', () => {
  it('rounds distance honestly', () => {
    expect(formatDistance(3)).toBe('10 m')
    expect(formatDistance(447)).toBe('450 m')
    expect(formatDistance(1240)).toBe('1.2 km')
    expect(formatDistance(999)).toBe('1.0 km')
  })
  it('formats timestamps', () => {
    expect(formatSeconds(95)).toBe('1:35')
    expect(formatSeconds(3725)).toBe('1:02:05')
  })
  it('does not repeat the Japanese name', () => {
    expect(secondaryName({ nameJa: 'CAFE', nameZh: null, nameEn: 'CAFE' }, 'zh-Hant')).toBeNull()
  })
})

describe('preferences', () => {
  it('defaults to Traditional Chinese with no exchange rate', () => {
    expect(parsePrefs(null)).toEqual({ lang: 'zh-Hant', theme: 'system', rates: {} })
    expect(parsePrefs('{broken')).toEqual({ lang: 'zh-Hant', theme: 'system', rates: {} })
  })
  it('ignores values that make no sense', () => {
    expect(parsePrefs('{"lang":"fr","theme":"dark","rates":{"TWD":-1,"CAD":0.95,"USD":3}}')).toEqual({ lang: 'zh-Hant', theme: 'dark', rates: { CAD: 0.95 } })
  })
})
