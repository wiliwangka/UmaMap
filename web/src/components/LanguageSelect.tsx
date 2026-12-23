import { LANG_NAMES } from '../i18n'
import { usePrefs, useT } from '../store/prefs'
import { LANGS, type Lang } from '../types'
import { Icon } from './Icon'

/** The only language control. An invisible native select lies over the label, so it is as narrow as the current name. */
export function LanguageSelect() {
  const { t, lang } = useT()
  return (
    <span className="relative inline-flex h-11 shrink-0 items-center gap-1 rounded-md px-1.5 text-[13px] font-semibold whitespace-nowrap hover:bg-sunk has-focus-visible:outline-3 has-focus-visible:outline-accent">
      <Icon name="globe" size={16} /><span aria-hidden="true" lang={lang}>{LANG_NAMES[lang]}</span>
      <select aria-label={t('language')} value={lang} className="absolute inset-0 w-full opacity-0"
        onChange={(e) => usePrefs.getState().set({ lang: e.target.value as Lang })}>
        {LANGS.map((l) => <option key={l} value={l} lang={l}>{LANG_NAMES[l]}</option>)}
      </select>
    </span>
  )
}
