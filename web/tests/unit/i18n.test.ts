import { describe, expect, it } from 'vitest'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { daysSince, dishName, format, formatDistance, languageName, MESSAGES, placeName, shortLanguage, type Key } from '../../src/i18n'
import { parsePrefs, pickLang } from '../../src/store/prefs'

const names = (s: string) => [...new Set([...s.matchAll(/\{(\w+)/g)].map((m) => m[1]))].sort()

describe('translations', () => {
  const keys = Object.keys(MESSAGES['zh-Hant']) as Key[]
  it.each(['en', 'ja'] as const)('%s is complete and uses the same placeholders', (lang) => {
    for (const k of keys) {
      expect(MESSAGES[lang][k], k).not.toBe('')
      expect(names(MESSAGES[lang][k]), k).toEqual(names(MESSAGES['zh-Hant'][k]))
    }
  })
  it('has no Chinese or Japanese in English', () => {
    expect(keys.filter((k) => /[\u3040-\u30ff\u3400-\u9fff]/.test(MESSAGES.en[k]))).toEqual([])
  })
  it('has no Chinese left in Japanese', () => {
    // Characters that Japanese writes differently or not at all.
    expect(keys.filter((k) => /[這們沒還個從對說點關顯圍訊營來與區單圖觀覽讀寫數儲選擇擴滿]/.test(MESSAGES.ja[k]))).toEqual([])
    // Short words such as 和牛 and 設定 are written the same.
    const same = keys.filter((k) => MESSAGES.ja[k] === MESSAGES['zh-Hant'][k] && /[\u3400-\u9fff]/.test(MESSAGES.ja[k]))
    expect(same.filter((k) => MESSAGES.ja[k].replace(/\s*\{\w+\}/g, '').length > 4)).toEqual([])
  })
  it('speaks of reels, not of posts, videos or articles', () => {
    expect(keys.filter((k) => /影片|貼文|文章|部落格/.test(MESSAGES['zh-Hant'][k]))).toEqual([])
    expect(keys.filter((k) => /\b(posts?|videos?|articles?|clips?)\b/i.test(MESSAGES.en[k]))).toEqual([])
    expect(keys.filter((k) => /(?<!ショート)動画(?!サービス)|記事|元の投稿|ブログ/.test(MESSAGES.ja[k]))).toEqual([])
  })
  it.each(['zh-Hant', 'en', 'ja'] as const)('claim no more about a location than the pipeline checks, in %s', (lang) => {
    const metres = /^MATCH_RADIUS_M = (\d+)$/m.exec(readFileSync(join(import.meta.dirname, '../../../pipeline/src/umamap/resolve.py'), 'utf8'))?.[1]
    const m = MESSAGES[lang]
    const near = { 'zh-Hant': `地址 ${metres} 公尺內，OpenStreetMap 上有名稱相近的店家`, en: `with a similar name is on OpenStreetMap within ${metres} m of `, ja: `住所から${metres} m以内に` }[lang]
    const absent = { 'zh-Hant': '我們沒有到現場確認', en: 'We have not visited', ja: '現地では確認していません' }[lang]
    for (const text of [m.verifiedTwo, m.aboutVerifyText]) {
      expect(text).toContain(near)
      expect(text).toContain(absent)
    }
    // Nobody went there, and the address on OpenStreetMap can be missing or another one.
    for (const text of [m.verifiedTwo, m.verifiedHuman, m.reasonVerified, m.aboutVerifyText, m.aboutHowText]) expect(text).not.toMatch(/相符|已查證|人工確認|match|confirm|(?<!not )checked|一致|確認済|人が確認|人の目/i)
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
  it('counts days by the date in Tokyo', () => {
    const now = new Date('2026-12-22T01:00:00Z')
    expect(['2026-12-22', '2026-12-21T15:30:00Z', '2026-12-21', '2026-12-21T14:30:00Z', '2026-12-01', '2026-12-30'].map((d) => daysSince(d, now))).toEqual([0, 0, 1, 1, 21, 0])
  })
  it('names the language of a reel, or nothing when the code means nothing', () => {
    expect([languageName('ja', 'en'), languageName('zh-Hant', 'en'), languageName('ko', 'ja'), languageName('en', 'zh-Hant')]).toEqual(['Japanese', 'Traditional Chinese', '韓国語', '英文'])
    expect([shortLanguage('zh', 'en'), shortLanguage('en', 'zh-Hant'), shortLanguage('ja', 'ja'), shortLanguage('th', 'en')]).toEqual(['ZH', '英文', '日本語', 'TH'])
    expect([languageName('not a code', 'en'), languageName('qqq', 'en')]).toEqual([null, null])
  })
})

describe('names', () => {
  const place = { nameJa: '試験食堂', nameZh: '測試食堂', nameEn: 'Fixture Diner', branchJa: '上野店' }
  it('put English first for English readers, with the words on the sign below', () => {
    expect(placeName(place, 'en')).toEqual({ main: 'Fixture Diner', mainLang: 'en', branch: null, other: '試験食堂 上野店', otherLang: 'ja' })
    expect(placeName({ ...place, branchJa: null }, 'en').other).toBe('試験食堂')
    expect(placeName({ ...place, nameEn: null }, 'en')).toEqual({ main: '試験食堂', mainLang: 'ja', branch: '上野店', other: null, otherLang: 'en' })
  })
  it('keep the Japanese name first for everybody else', () => {
    expect(placeName(place, 'zh-Hant')).toEqual({ main: '試験食堂', mainLang: 'ja', branch: '上野店', other: '測試食堂', otherLang: 'zh-Hant' })
    expect(placeName({ ...place, nameZh: null }, 'zh-Hant')).toMatchObject({ main: '試験食堂', other: 'Fixture Diner', otherLang: 'en' })
    expect(placeName(place, 'ja')).toMatchObject({ main: '試験食堂', other: 'Fixture Diner', otherLang: 'en' })
  })
  it('are not repeated', () => {
    const cafe = { nameJa: 'CAFE', nameZh: null, nameEn: 'CAFE', branchJa: null }
    for (const lang of ['zh-Hant', 'en', 'ja'] as const) expect(placeName(cafe, lang)).toMatchObject({ main: 'CAFE', other: null })
  })
  it('of dishes say which language they are in when the wanted one is missing', () => {
    const dish = { nameJa: '試験丼', nameZh: '測試丼', nameEn: 'Fixture bowl' }
    expect(dishName(dish, 'en')).toEqual({ main: 'Fixture bowl', mainLang: 'en', ja: '試験丼' })
    expect(dishName({ ...dish, nameEn: null }, 'en')).toEqual({ main: '試験丼', mainLang: 'ja', ja: null })
    expect(dishName({ nameJa: null, nameZh: '測試丼', nameEn: null }, 'ja')).toEqual({ main: '測試丼', mainLang: 'zh-Hant', ja: null })
  })
})

describe('preferences', () => {
  it('start with no chosen language and no exchange rate', () => {
    expect(parsePrefs(null)).toEqual({ lang: null, theme: 'system', rates: {}, agreed: null })
    expect(parsePrefs('{broken')).toEqual({ lang: null, theme: 'system', rates: {}, agreed: null })
    expect(parsePrefs('{"lang":"ja"}').lang).toBe('ja')
  })
  it.each([
    [['zh-TW'], 'zh-Hant'], [['zh-CN', 'en'], 'zh-Hant'], [['zh'], 'zh-Hant'], [['zh-Hans-SG'], 'zh-Hant'], [['ja'], 'ja'], [['ja-JP', 'en-US'], 'ja'], [['JA-jp'], 'ja'],
    [['en-GB'], 'en'], [['fr'], 'en'], [[], 'en'], [['fr-CA', 'ja', 'en'], 'ja'], [['de', 'en-US', 'zh-TW'], 'en'], [['jam', 'enm'], 'en'],
  ] as const)('a browser set to %j gets %s', (wanted, lang) => {
    expect(pickLang(wanted)).toBe(lang)
  })
  it('ignores values that make no sense', () => {
    expect(parsePrefs('{"lang":"fr","theme":"dark","rates":{"TWD":-1,"CAD":0.95,"USD":3}}')).toEqual({ lang: null, theme: 'dark', rates: { CAD: 0.95 }, agreed: null })
  })
})
