import type { Audience, Branch, Dish, Lang, Payment, ReelPlatform, Reservation, Station } from '../types'
import { en } from './en'
import { ja } from './ja'
import { zhHant, type Key, type Messages } from './zh-Hant'

export type { Key, Messages }
export const MESSAGES: Record<Lang, Messages> = { 'zh-Hant': zhHant, en, ja }
export const LANG_NAMES: Record<Lang, string> = { 'zh-Hant': '繁體中文', en: 'English', ja: '日本語' }

export type Params = Record<string, string | number>
export type T = (key: Key, params?: Params) => string

export function format(template: string, params: Params = {}): string {
  return template.replace(/\{(\w+)(?:\|([^|}]*)\|([^}]*))?\}/g, (whole, name: string, one?: string, many?: string) => {
    const v = params[name]
    if (v === undefined) return whole
    if (one !== undefined && many !== undefined) return v === 1 ? one : many
    return String(v)
  })
}

export const translator = (lang: Lang): T => (key, params) => format(MESSAGES[lang][key], params)

export const AUDIENCE_KEY: Record<Audience, Key> = {
  taiwan: 'audienceTaiwan', hongkong: 'audienceHongkong', japan: 'audienceJapan', international: 'audienceInternational',
}
export const PAYMENT_KEY: Record<Payment, Key> = {
  cash_only: 'payCashOnly', cash: 'payCash', card: 'payCard', ic: 'payIc', qr: 'payQr',
}
export const RESERVATION_KEY: Record<Reservation, Key> = {
  required: 'resRequired', recommended: 'resRecommended', accepted: 'resAccepted', not_accepted: 'resNot',
}

/** YouTube is a search site too, so only its reels carry the longer name. */
export const reelPlatform = (p: ReelPlatform, t: T): string => t(p === 'youtube' ? 'plat_shorts' : `plat_${p}`)

/** `branch` follows the Japanese name, wherever that stands. */
export interface PlaceName { main: string; mainLang: Lang; branch: string | null; other: string | null; otherLang: Lang }

/**
 * How a place is named, with the language of each part. English readers get the English name first.
 * The Japanese one is what the sign says, so it is always there, and it stays first for everybody else.
 */
export function placeName(p: Pick<Branch, 'nameJa' | 'nameZh' | 'nameEn' | 'branchJa'>, lang: Lang): PlaceName {
  if (lang === 'en' && p.nameEn && p.nameEn !== p.nameJa) {
    return { main: p.nameEn, mainLang: 'en', branch: null, other: p.branchJa ? `${p.nameJa} ${p.branchJa}` : p.nameJa, otherLang: 'ja' }
  }
  const zh = lang === 'zh-Hant' && p.nameZh !== null
  const other = zh ? p.nameZh : p.nameEn
  return { main: p.nameJa, mainLang: 'ja', branch: p.branchJa, other: other === p.nameJa ? null : other, otherLang: zh ? 'zh-Hant' : 'en' }
}

/**
 * Chinese readers get the Japanese kanji too: it is what the signs say, and the dataset's
 * `nameZh` comes from an OpenStreetMap tag that mixes Simplified and Traditional.
 */
export const stationName = (s: Station, lang: Lang): string => (lang === 'en' ? (s.nameEn ?? s.nameJa) : s.nameJa)

/** Station names sometimes already carry the word for station. */
export function stationLabel(s: Station, lang: Lang, t: T): string {
  return t('stationSuffix', { name: stationName(s, lang).replace(/(駅|站|\s+Station)$/i, '') })
}

export function dishName(d: Dish, lang: Lang): { main: string; mainLang: Lang; ja: string | null } {
  const names: Record<Lang, string | null> = { ja: d.nameJa, 'zh-Hant': d.nameZh, en: d.nameEn }
  const order: Lang[] = [lang, 'ja', 'zh-Hant', 'en']
  const mainLang = order.find((l) => names[l]) ?? lang
  const main = names[mainLang] ?? ''
  return { main, mainLang, ja: d.nameJa === main ? null : d.nameJa }
}

export function formatDistance(m: number): string {
  if (m < 995) return `${Math.max(10, Math.round(m / 10) * 10)} m`
  return `${(m / 1000).toFixed(m < 9950 ? 1 : 0)} km`
}

export const intlLocale = (lang: Lang) => (lang === 'zh-Hant' ? 'zh-TW' : lang)

export function formatDate(iso: string, lang: Lang): string {
  return new Intl.DateTimeFormat(intlLocale(lang), {
    year: 'numeric', month: 'short', day: 'numeric', timeZone: 'Asia/Tokyo',
  }).format(new Date(iso))
}

/** Whole days in Tokyo since a date, so 0 means the day that `formatDate` shows for now. */
export function daysSince(iso: string, now: Date): number {
  const day = (ms: number) => Math.floor((ms + 9 * 3_600_000) / 86_400_000)
  return Math.max(0, day(now.getTime()) - day(Date.parse(iso)))
}

export const formatYen = (n: number) => n.toLocaleString('en-US')

export const joinList = (items: string[], lang: Lang) => items.join(lang === 'en' ? ', ' : '、')

const SHORT: Partial<Record<string, Key>> = { ja: 'langJa', en: 'langEn', zh: 'langZh', ko: 'langKo' }
/** The few letters on a reel's label, for a language without its script, such as `zh`. */
export function shortLanguage(code: string, lang: Lang): string {
  const key = SHORT[code]
  return key ? MESSAGES[lang][key] : code.toUpperCase()
}

/** Name of a language such as `ja` or `ko`. Null when the code means nothing. */
export function languageName(code: string, lang: Lang): string | null {
  try {
    return new Intl.DisplayNames([intlLocale(lang)], { type: 'language', fallback: 'none' }).of(code) ?? null
  } catch {
    return null
  }
}
