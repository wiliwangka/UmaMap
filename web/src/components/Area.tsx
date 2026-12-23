import { memo, useRef } from 'react'
import { flushSync } from 'react-dom'
import { AREA, AREA_PAGE } from '../config'
import { formatDate, formatDistance, placeName } from '../i18n'
import type { AreaOutcome, PlaceResult } from '../lib/filters'
import type { OpenState } from '../lib/hours'
import { originPoint, useApp } from '../store/app'
import { useT } from '../store/prefs'
import { Icon } from './Icon'
import { placeType } from './PlaceDetail'

const LIST_ID = 'area-places'

/** Moves the panel, not the page, to the area list, and keyboard focus with it. */
export function goToAreaList() {
  const title = document.getElementById(LIST_ID)
  const panel = title?.closest('[data-scroller]')
  if (!title || !panel) return
  panel.scrollTop += title.getBoundingClientRect().top - panel.getBoundingClientRect().top
  title.focus({ preventScroll: true })
}

/** Off by default: the recommended places stay the main view, and the file is not even fetched. */
export function AreaSwitch({ found }: { found: number }) {
  const { t, lang } = useT()
  const on = useApp((s) => s.areaOn)
  const status = useApp((s) => s.areaStatus)
  const { showArea } = useApp.getState()
  const name = AREA.names[lang]
  return (
    <div className="mx-4 mb-1 border-y border-line py-1 desk:mx-5">
      <label className="flex min-h-11 items-center justify-between gap-3">
        <span className="py-1"><span className="block text-[14px] leading-snug font-semibold">{t('areaSwitch', { name })}</span>
          <span className="block text-[12px] text-ink2">{t('areaSwitchHint')}</span></span>
        <input type="checkbox" role="switch" className="size-5 shrink-0 accent-(--c-accent)" checked={on} onChange={(e) => {
            // Safari does not focus what is clicked.
            e.target.focus()
            void showArea(e.target.checked)
          }} />
      </label>
      <div role="status">
        {on && status === 'loading' && <p className="pb-2 text-[13px] text-ink2">{t('areaLoading', { name })}</p>}
        {on && status === 'ready' && found > 0 && (
          <button type="button" className="link min-h-11 text-[14px] font-semibold" onClick={goToAreaList}>{t('areaJump', { n: found })}</button>
        )}
      </div>
      {on && status === 'error' && (
        <p role="alert" className="pb-1 text-[14px]">{t('areaFailed', { name })} <button type="button" className="link min-h-11 font-semibold" onClick={() => void showArea(true)}>{t('retry')}</button></p>
      )}
    </div>
  )
}

const Row = memo(function Row({ result: { place: p, distance }, state, selected }: { result: PlaceResult; state: OpenState | undefined; selected: boolean }) {
  const { t, lang } = useT()
  const { select, set } = useApp.getState()
  const names = placeName(p, lang)
  return (
    <li className={`border-b border-line/60 last:border-0 ${selected ? 'bg-sunk' : 'hover:bg-raised'}`} onMouseEnter={() => set({ hovered: p.id })} onMouseLeave={() => set({ hovered: null })}>
      <button type="button" data-place={p.id} className="flex w-full gap-3 px-4 py-2.5 text-left -outline-offset-2! desk:px-5" aria-current={selected || undefined}
        onClick={() => select(p.id)} onFocus={(e) => { if (e.target.matches(':focus-visible')) set({ hovered: p.id }) }} onBlur={() => set({ hovered: null })}>
        <i aria-hidden="true" className="mt-2 size-2 shrink-0 rounded-full bg-ink2" />
        <span className="min-w-0 flex-1">
          <span lang={names.mainLang} className="block text-[15px] leading-snug font-semibold">{names.main}{names.branch && <span className="ml-1.5 text-[13px] font-medium text-ink2">{names.branch}</span>}</span>
          {names.other && <span lang={names.otherLang} className="block truncate text-[13px] leading-snug text-ink2">{names.other}</span>}
          <span className="tnum mt-0.5 flex flex-wrap gap-x-2.5 text-[13px] text-ink2">
            <span>{t(placeType(p))}</span>
            <span>{t('straightShort', { d: formatDistance(distance) })}</span>
            {state && state !== 'unknown' && <span className={state === 'open' ? 'font-semibold text-open' : ''}>{t(state)}</span>}
            {p.videos.length > 0 && <span className="flex items-center gap-1 font-semibold text-ink"><Icon name="play" size={10} fill />{t('placeVideoCount', { n: p.videos.length })}</span>}
          </span>
        </span>
      </button>
    </li>
  )
})

export function AreaPlaces({ outcome, states }: { outcome: AreaOutcome; states: ReadonlyMap<string, OpenState> | null }) {
  const { t, lang } = useT()
  const area = useApp((s) => s.area)
  const selected = useApp((s) => s.selected)
  const rows = useApp((s) => s.areaRows)
  const measured = useApp((s) => originPoint(s) !== null)
  const list = useRef<HTMLUListElement>(null)
  if (!area) return null
  const name = AREA.names[lang]
  const rest = outcome.results.length - rows
  const more = () => {
    flushSync(() => useApp.getState().set({ areaRows: rows + AREA_PAGE }))
    // Reading goes on at the first new row. The button has moved down, or is gone.
    list.current?.children[rows]?.querySelector('button')?.focus()
  }
  return (
    <section aria-labelledby={LIST_ID} className="border-t-4 border-line pb-4">
      <h2 id={LIST_ID} tabIndex={-1} className="px-4 pt-3 text-[15px] font-bold outline-none desk:px-5">{t('areaOthers', { name })} <span className="tnum font-medium text-ink2">{outcome.results.length}</span></h2>
      <div className="space-y-1 px-4 pt-1 pb-2 text-[13px] text-ink2 desk:px-5">
        <p>{t('areaOthersNote', { d: formatDate(area.data.sourceDate, lang) })}{!measured && `${lang === 'en' ? ' ' : ''}${t('areaOrder', { name })}`}</p>
        {outcome.unknownHours > 0 && <p>{t('unknownHours', { n: outcome.unknownHours })}</p>}
        {outcome.unknownCategory > 0 && <p>{t('unknownCategory', { n: outcome.unknownCategory })}</p>}
        {outcome.unjudged > 0 && <p>{t('areaUnjudged', { n: outcome.unjudged })}</p>}
      </div>
      {outcome.results.length === 0 ? <p className="px-4 pb-2 font-semibold desk:px-5">{t('areaNoResults')}</p> : (
        <ul ref={list}>{outcome.results.slice(0, rows).map((r) => <Row key={r.place.id} result={r} state={states?.get(r.place.id)} selected={selected === r.place.id} />)}</ul>
      )}
      {rest > 0 && (
        <div className="px-4 pt-3 desk:px-5">
          <button type="button" className="btn w-full" onClick={more}>{t('areaMore', { n: Math.min(rest, AREA_PAGE), rest })}</button>
        </div>
      )}
      {area.skipped > 0 && <p className="px-4 pt-3 text-[13px] text-ink2 desk:px-5">{t('skipped', { n: area.skipped })}</p>}
    </section>
  )
}
