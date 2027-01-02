import { useId, useState } from 'react'
import { formatDate, type Key } from '../i18n'
import { AREA, CONTACT_EMAIL, DATA_URL, LEGAL_DATE } from '../config'
import { useApp } from '../store/app'
import { CURRENCIES, THEMES, usePrefs, useT, type Currency, type Theme } from '../store/prefs'
import { Dialog } from './Dialog'
import { Icon } from './Icon'

const THEME_KEY: Record<Theme, Key> = { system: 'themeSystem', light: 'themeLight', dark: 'themeDark' }

function RateField({ currency }: { currency: Currency }) {
  const { t } = useT()
  const id = useId()
  const rate = usePrefs((s) => s.rates[currency])
  const [text, setText] = useState(rate ? String(rate) : '')
  const value = Number(text.replace(',', '.'))
  const bad = text.trim() !== '' && !(Number.isFinite(value) && value > 0)
  return (
    <div>
      <label htmlFor={id} className="text-[14px]">{t('currencyRate', { c: currency })}</label>
      <input id={id} className="field tnum mt-1" inputMode="decimal" autoComplete="off" value={text} aria-invalid={bad} aria-describedby={bad ? `${id}-e` : undefined}
        onChange={(e) => {
          setText(e.target.value)
          const n = Number(e.target.value.replace(',', '.'))
          const { rates, set } = usePrefs.getState()
          const { [currency]: _old, ...others } = rates
          set({ rates: Number.isFinite(n) && n > 0 ? { ...others, [currency]: n } : others })
        }} />
      {bad && <p id={`${id}-e`} role="alert" className="mt-1 text-[13px] text-accent">{t('currencyInvalid')}</p>}
    </div>
  )
}

export function MenuDialog() {
  const { t } = useT()
  const theme = usePrefs((s) => s.theme)
  const save = usePrefs((s) => s.set)
  const { set } = useApp.getState()
  return (
    <Dialog title={t('settings')} onClose={() => set({ dialog: null })}>
      <h3 className="h-sec">{t('theme')}</h3>
      <div className="flex flex-wrap gap-x-1.5" role="radiogroup" aria-label={t('theme')}>
        {THEMES.map((v) => (
          <button key={v} type="button" role="radio" aria-checked={theme === v} className="chip" onClick={() => save({ theme: v })}><span>{t(THEME_KEY[v])}</span></button>
        ))}
      </div>
      <h3 className="h-sec mt-4">{t('currency')}</h3>
      <p className="mt-1 mb-2 text-[13px] text-ink2">{t('currencyHint')}</p>
      <div className="grid grid-cols-2 gap-3">{CURRENCIES.map((c) => <RateField key={c} currency={c} />)}</div>
      <button type="button" className="btn mt-6 w-full justify-between!" onClick={() => set({ dialog: 'about' })}>
        {t('about')}<span className="-rotate-90"><Icon name="down" size={18} /></span>
      </button>
      <LegalButton />
    </Dialog>
  )
}

function LegalButton() {
  const { t } = useT()
  return (
    <button type="button" className="btn mt-3 w-full justify-between!" onClick={() => useApp.getState().set({ dialog: 'legal' })}>
      {t('legal')}<span className="-rotate-90"><Icon name="down" size={18} /></span>
    </button>
  )
}

/** YouTube's developer policies ask for its terms, Google's privacy policy and a privacy policy of our own. */
export function LegalDialog() {
  const { t, lang } = useT()
  const link = (href: string, name: string) => <p><a className="link inline-block py-2.5" href={href} target="_blank" rel="noopener noreferrer">{name}</a></p>
  return (
    <Dialog title={t('legal')} onClose={() => useApp.getState().set({ dialog: null })}>
      <p className="text-[13px] text-ink2">{t('legalUpdated', { d: formatDate(LEGAL_DATE, lang) })}</p>
      <section className="mt-3 space-y-2">
        <h3 className="h-sec">{t('termsTitle')}</h3>
        <p>{t('termsText')}</p>
        <p>{t('termsYoutube')}</p>
        {link('https://www.youtube.com/t/terms', 'YouTube Terms of Service')}
      </section>
      <section className="mt-4 space-y-2">
        <h3 className="h-sec">{t('privacyTitle')}</h3>
        <p>{t('privacyText')}</p>
        <p>{t('privacyOthers')}</p>
        <p>{t('privacyYoutube')}</p>
        {link('https://www.google.com/policies/privacy', 'Google Privacy Policy')}
        <p>{t('privacyInstagram')}</p>
      </section>
      {CONTACT_EMAIL && (
        <section className="mt-4">
          <h3 className="h-sec">{t('removalTitle')}</h3>
          <p className="mt-1">{t('removalText')}</p>
          <p><a className="link inline-block py-2.5 break-all" href={`mailto:${CONTACT_EMAIL}`}>{CONTACT_EMAIL}</a></p>
        </section>
      )}
      <section className="mt-4 space-y-2">
        <h3 className="h-sec">{t('licenceTitle')}</h3>
        <p>{t('licenceText')}</p>
        {link('https://opendatacommons.org/licenses/odbl/1-0/', 'Open Database License (ODbL) 1.0')}
        <p><a className="link inline-block py-2.5" href={DATA_URL} download="umamap.json">{t('licenceDownload')}</a></p>
      </section>
    </Dialog>
  )
}

const SOFTWARE = [
  { name: 'MapLibre GL JS', url: 'https://maplibre.org/', license: 'BSD-3-Clause' },
  { name: 'opening_hours.js', url: 'https://github.com/opening-hours/opening_hours.js', license: 'LGPL-3.0-only' },
  { name: 'React', url: 'https://react.dev/', license: 'MIT' },
]
const MAP_DATA = [
  { name: 'OpenFreeMap', url: 'https://openfreemap.org/', license: 'MIT' },
  { name: 'OpenMapTiles', url: 'https://openmaptiles.org/', license: 'CC BY 4.0' },
  { name: 'OpenStreetMap contributors', url: 'https://www.openstreetmap.org/copyright', license: 'ODbL 1.0' },
]

export function AboutDialog() {
  const { t, lang } = useT()
  const ix = useApp((s) => s.ix)
  const data = ix?.data
  const given = data?.attributions ?? []
  const credits = [...given, ...MAP_DATA.filter((m) => !given.some((g) => g.name.includes(m.name.split(' ')[0] ?? m.name))), ...SOFTWARE]
  const sections: [Key, Key][] = [
    ['aboutHow', 'aboutHowText'], ['aboutVerify', 'aboutVerifyText'], ['aboutRank', 'aboutRankText'], ['aboutPrivacy', 'aboutPrivacyText'],
  ]
  return (
    <Dialog title={t('about')} onClose={() => useApp.getState().set({ dialog: null })}>
      <p className="text-[18px] leading-snug font-bold">{t('tagline')}</p>
      {data && (
        <div className="mt-4 border-y-2 border-ink py-3">
          <p className="h-sec">{t('aboutNumbers')}</p>
          <p className="tnum mt-0.5 flex flex-wrap gap-x-4 text-[17px] font-bold">
            <span>{t('countPlaces', { n: data.branches.length })}</span><span>{t('aboutCreators', { n: data.creators.length })}</span><span>{t('aboutPosts', { n: data.posts.length })}</span>
          </p>
          {data.generatedAt && <p className="text-[13px] text-ink2">{t('aboutUpdated', { d: formatDate(data.generatedAt, lang) })}</p>}
        </div>
      )}
      {sections.map(([h, p]) => <section key={h} className="mt-4"><h3 className="h-sec">{t(h)}</h3><p className="mt-1">{t(p, { name: AREA.names[lang] })}</p></section>)}
      <LegalButton />
      <section className="mt-4">
        <h3 className="h-sec">{t('aboutAttribution')}</h3>
        <ul className="mt-1">
          {credits.map((c) => (
            <li key={c.name} className="flex flex-wrap items-baseline justify-between gap-x-3 py-1.5 text-[14px]">
              <a className="link" href={c.url} target="_blank" rel="noopener noreferrer">{c.name}</a><span className="text-[13px] text-ink2">{c.license}</span>
            </li>
          ))}
        </ul>
      </section>
    </Dialog>
  )
}
