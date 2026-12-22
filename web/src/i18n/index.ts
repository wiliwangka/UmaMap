import type { Audience, Branch, Dish, Lang, Payment, Reservation, Station } from '../types'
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

/** Translated name shown under the Japanese one, or null when it would only repeat it. */
export function secondaryName(b: Pick<Branch, 'nameJa' | 'nameZh' | 'nameEn'>, lang: Lang): string | null {
  const name = lang === 'zh-Hant' ? (b.nameZh ?? b.nameEn) : b.nameEn
  return name && name !== b.nameJa ? name : null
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

export function dishName(d: Dish, lang: Lang): { main: string; ja: string | null } {
  const local = lang === 'ja' ? d.nameJa : lang === 'en' ? d.nameEn : d.nameZh
  const main = local ?? d.nameJa ?? d.nameZh ?? d.nameEn ?? ''
  return { main, ja: d.nameJa && d.nameJa !== main ? d.nameJa : null }
}

export function formatDistance(m: number): string {
  if (m < 995) return `${Math.max(10, Math.round(m / 10) * 10)} m`
  return `${(m / 1000).toFixed(m < 9950 ? 1 : 0)} km`
}

export function formatDate(iso: string, lang: Lang): string {
  return new Intl.DateTimeFormat(lang === 'zh-Hant' ? 'zh-TW' : lang, {
    year: 'numeric', month: 'short', day: 'numeric', timeZone: 'Asia/Tokyo',
  }).format(new Date(iso))
}

export const formatYen = (n: number) => n.toLocaleString('en-US')

export function formatSeconds(s: number): string {
  const h = Math.floor(s / 3600)
  const m = Math.floor((s % 3600) / 60)
  const sec = String(Math.floor(s % 60)).padStart(2, '0')
  return h > 0 ? `${h}:${String(m).padStart(2, '0')}:${sec}` : `${m}:${sec}`
}
