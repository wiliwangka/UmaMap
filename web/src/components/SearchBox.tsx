import { useId, useMemo, useRef, useState, type KeyboardEvent } from 'react'
import { AREA } from '../config'
import { dishName, secondaryName, stationLabel, type Key } from '../i18n'
import { suggest, type Suggestion } from '../lib/search'
import { useApp } from '../store/app'
import { useT } from '../store/prefs'
import { CategoryRing, Icon } from './Icon'
import { placeType } from './PlaceDetail'

const GROUPS: { key: Key; kinds: Suggestion['kind'][] }[] = [
  { key: 'searchPlaces', kinds: ['area', 'station'] },
  { key: 'searchRestaurants', kinds: ['branch'] },
  { key: 'searchDishes', kinds: ['dish'] },
  { key: 'areaOthers', kinds: ['place'] },
]

export function SearchBox({ trailing }: { trailing?: React.ReactNode }) {
  const { t, lang } = useT()
  const id = useId()
  const input = useRef<HTMLInputElement>(null)
  const ix = useApp((s) => s.ix)
  const area = useApp((s) => (s.areaOn ? s.area : null))
  const applied = useApp((s) => s.filters.text)
  const [draft, setDraft] = useState<string | null>(null)
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(-1)

  // While not being edited, the box mirrors the text filter that is in force.
  const value = draft ?? applied
  const options = useMemo(() => (ix && open ? suggest(ix, value, area?.places.values()) : []), [ix, area, open, value])
  const showing = open && value.trim() !== ''

  const finish = () => {
    setOpen(false)
    setActive(-1)
    setDraft(null)
    input.current?.blur()
  }
  const choose = (s: Suggestion) => {
    const app = useApp.getState()
    if (s.kind === 'branch') app.select(s.branch.id)
    else if (s.kind === 'place') app.select(s.place.id)
    else if (s.kind === 'dish') {
      app.select(null)
      app.setFilters({ text: s.label, bounds: null })
      app.set({ tab: 'discover', snap: 'half' })
    } else if (s.kind === 'area') app.goTo({ kind: 'area', id: s.area.id }, s.area, s.area.zoom)
    else app.goTo({ kind: 'station', id: s.station.id }, s.station, 15)
    finish()
  }
  const submit = () => {
    const pick = options[active] ?? options[0]
    if (pick) choose(pick)
  }
  const onKey = (e: KeyboardEvent) => {
    if (e.nativeEvent.isComposing) return
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault()
      setOpen(true)
      if (options.length > 0) setActive((a) => (a + (e.key === 'ArrowDown' ? 1 : a < 0 ? 0 : -1) + options.length) % options.length)
    } else if (e.key === 'Enter') {
      e.preventDefault()
      submit()
    } else if (e.key === 'Escape') {
      if (showing) setOpen(false)
      else finish()
    }
  }

  const row = (s: Suggestion) => {
    switch (s.kind) {
      case 'branch': return {
        icon: <CategoryRing category={s.branch.category} size={28} />,
        main: <span lang="ja">{s.branch.nameJa}{s.branch.branchJa && ` ${s.branch.branchJa}`}</span>, sub: secondaryName(s.branch, lang),
      }
      case 'dish': {
        const n = dishName(s.dish, lang)
        return { icon: <Icon name="dish" size={22} />, main: n.main, sub: [n.ja, t('searchDishCount', { n: s.count })].filter(Boolean).join(' · ') }
      }
      case 'area': return { icon: <Icon name="locate" size={22} />, main: s.area.names[lang], sub: s.area.names.ja === s.area.names[lang] ? null : s.area.names.ja }
      case 'place': return {
        icon: <i className="size-2 rounded-full bg-ink2" />, main: <span lang="ja">{s.place.nameJa}{s.place.branchJa && ` ${s.place.branchJa}`}</span>, sub: secondaryName(s.place, lang) ?? t(placeType(s.place)),
      }
      case 'station': return {
        icon: <Icon name="station" size={22} />, main: stationLabel(s.station, lang, t), sub: lang === 'en' ? s.station.nameJa : s.station.nameEn,
      }
    }
  }

  return (
    <div className="relative" role="search">
      <div className="flex h-12 items-center rounded-lg border border-line bg-raised pl-3.5 max-desk:shadow-float focus-within:border-ink">
        <span className="text-ink2"><Icon name="search" /></span>
        <input ref={input} type="text" inputMode="search" enterKeyHint="search" autoComplete="off" spellCheck={false}
          className="h-full min-w-0 flex-1 bg-transparent px-2.5 placeholder:text-ink2 focus:outline-none"
          role="combobox" aria-label={t('searchLabel')} aria-expanded={showing} aria-controls={`${id}-list`} aria-autocomplete="list"
          aria-activedescendant={showing && options[active] ? `${id}-${options[active].id}` : undefined}
          placeholder={t('searchPlaceholder')} value={value}
          onFocus={() => setOpen(true)}
          onBlur={() => { setOpen(false); setActive(-1); setDraft(null) }}
          onChange={(e) => { setDraft(e.target.value); setOpen(true); setActive(-1) }} onKeyDown={onKey} />
        {value !== '' && (
          <button type="button" className="icon-btn" aria-label={t('searchClear')} onMouseDown={(e) => e.preventDefault()}
            onClick={() => { setDraft(null); useApp.getState().setFilters({ text: '' }) }}>
            <Icon name="close" size={18} />
          </button>
        )}
        {trailing}
      </div>

      {showing && (
        // Keeping mousedown from blurring the field lets the click reach the option.
        <div className="absolute inset-x-0 top-[calc(100%+6px)] z-50 max-h-[min(60dvh,460px)] overflow-y-auto overscroll-contain rounded-lg border border-line bg-raised shadow-float"
          onMouseDown={(e) => e.preventDefault()}>
          {options.length === 0 ? (
            <div className="px-4 py-4" role="status">
              <p className="font-bold">{t('searchNone', { q: value.trim() })}</p>
              <p className="mt-1 text-[14px] text-ink2">{t('searchCoverage')}</p>
            </div>
          ) : null}
          <ul id={`${id}-list`} role="listbox" aria-label={t('searchResults')}>
            {GROUPS.map((g) => {
              const items = options.filter((o) => g.kinds.includes(o.kind))
              return items.length > 0 && (
                <li key={g.key} role="group" aria-label={t(g.key, { name: AREA.names[lang] })} className="border-b border-line py-1.5 last:border-0">
                  <div className="px-4 pt-1 pb-0.5 text-[12px] font-bold text-ink2" aria-hidden="true">{t(g.key, { name: AREA.names[lang] })}</div>
                  {items.map((o) => {
                    const r = row(o)
                    const on = options[active]?.id === o.id
                    return (
                      <div key={o.id} id={`${id}-${o.id}`} role="option" aria-selected={on} onClick={() => choose(o)}
                        className={`flex min-h-11 cursor-pointer items-center gap-3 px-4 py-1 hover:bg-sunk ${on ? 'bg-sunk' : ''}`}>
                        <span className="flex w-7 shrink-0 justify-center text-ink2">{r.icon}</span>
                        <span className="min-w-0 truncate font-semibold">{r.main}</span>
                        {r.sub && <span className="min-w-0 shrink truncate text-[13px] text-ink2">{r.sub}</span>}
                      </div>
                    )
                  })}
                </li>
              )
            })}
          </ul>
        </div>
      )}
    </div>
  )
}
