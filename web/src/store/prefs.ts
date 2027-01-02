import { create } from 'zustand'
import { translator, type T } from '../i18n'
import { LANGS, type Lang } from '../types'

export const THEMES = ['system', 'light', 'dark'] as const
export type Theme = (typeof THEMES)[number]
export type Currency = 'TWD' | 'CAD'
export const CURRENCIES: readonly Currency[] = ['TWD', 'CAD']
/** What 100 yen buys. Only the visitor sets these; there is no built-in rate. */
export type Rates = Partial<Record<Currency, number>>

/** `lang` is null until the visitor chooses one. Until then their browser decides. */
/** `agreed` is the date of the terms that the visitor has accepted. */
interface Prefs { lang: Lang | null; theme: Theme; rates: Rates; agreed: string | null }
const KEY = 'umamap.prefs'
const defaults: Prefs = { lang: null, theme: 'system', rates: {}, agreed: null }

/** The first of the visitor's languages that we have, in their order. */
export function pickLang(wanted: readonly string[]): Lang {
  for (const tag of wanted) {
    const base = tag.toLowerCase().split('-')[0]
    if (base === 'zh') return 'zh-Hant'
    if (base === 'ja' || base === 'en') return base
  }
  return 'en'
}
const browserLang = pickLang(navigator.languages)

export function parsePrefs(raw: string | null): Prefs {
  try {
    const v = JSON.parse(raw ?? '{}') as Partial<Record<keyof Prefs, unknown>> | null
    const rates: Rates = {}
    const given = (v?.rates ?? {}) as Record<string, unknown>
    for (const c of CURRENCIES) {
      const r = given[c]
      if (typeof r === 'number' && Number.isFinite(r) && r > 0) rates[c] = r
    }
    return {
      lang: LANGS.includes(v?.lang as Lang) ? (v?.lang as Lang) : defaults.lang,
      theme: THEMES.includes(v?.theme as Theme) ? (v?.theme as Theme) : defaults.theme,
      rates,
      agreed: typeof v?.agreed === 'string' ? v.agreed : defaults.agreed,
    }
  } catch {
    return defaults
  }
}

function read(): Prefs {
  try {
    return parsePrefs(localStorage.getItem(KEY))
  } catch {
    return defaults
  }
}

interface PrefsState extends Prefs {
  set: (patch: Partial<Prefs>) => void
}

export const usePrefs = create<PrefsState>((set, get) => ({
  ...read(),
  set: (patch) => {
    set(patch)
    const { lang, theme, rates, agreed } = get()
    try {
      localStorage.setItem(KEY, JSON.stringify({ lang, theme, rates, agreed }))
    } catch {
      // Private browsing can refuse storage. The choice still applies to this visit.
    }
  },
}))

const translators: Record<Lang, T> = { 'zh-Hant': translator('zh-Hant'), en: translator('en'), ja: translator('ja') }
export function useT(): { t: T; lang: Lang } {
  const lang = usePrefs((s) => s.lang) ?? browserLang
  return { t: translators[lang], lang }
}
