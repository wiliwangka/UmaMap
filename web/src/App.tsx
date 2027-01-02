import { useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { AboutDialog, LegalDialog, MenuDialog } from './components/Menu'
import { Detail, DetailBar } from './components/Detail'
import { Discover } from './components/Discover'
import { FilterDialog } from './components/FilterDialog'
import { Icon, type IconName } from './components/Icon'
import { LanguageSelect } from './components/LanguageSelect'
import { MapBoundary, MapMessage } from './components/MapBoundary'
import { PlaceDetail } from './components/PlaceDetail'
import { QuickChips } from './components/Chips'
import { Saved } from './components/Saved'
import { SearchBox } from './components/SearchBox'
import { Sheet } from './components/Sheet'
import { LEGAL_DATE } from './config'
import { placeName, type Key } from './i18n'
import { applyFilters, filterPlaces, type Outcome } from './lib/filters'
import { useDark, useDesktop, useHours, useNow } from './lib/hooks'
import { openStates } from './lib/hours'
import { originPoint, useApp, type GeoStatus, type Tab } from './store/app'
import { usePrefs, useT } from './store/prefs'
import { useSaved } from './store/saved'

const NOTHING: Outcome = { results: [], unknownHours: 0, unknownPrice: 0, unknownAudience: 0 }

const GEO_NOTICE: Partial<Record<GeoStatus, Key>> = { denied: 'locateDenied', unavailable: 'locateUnavailable', outside: 'locateOutside' }

function Notice({ children, onClose }: { children: ReactNode; onClose?: () => void }) {
  const { t } = useT()
  return (
    <div role="status" className="pointer-events-auto flex items-center rounded-lg border border-line bg-raised pl-3.5 text-[14px] shadow-float">
      <p className="flex-1 py-2.5 pr-3">{children}</p>
      {onClose && <button type="button" className="icon-btn" aria-label={t('close')} onClick={onClose}><Icon name="close" size={16} /></button>}
    </div>
  )
}

function Tabs() {
  const { t } = useT()
  const tab = useApp((s) => s.tab)
  const mixed = useApp((s) => s.areaOn && s.area !== null)
  const n = useSaved((s) => Object.keys(s.places).length)
  const go = (next: Tab) => {
    const { set, snap } = useApp.getState()
    set({ tab: next, snap: snap === 'peek' ? 'half' : snap })
  }
  const item = (value: Tab, label: string) => (
    <button type="button" role="tab" aria-selected={tab === value} onClick={() => go(value)}
      className={`-mb-px min-h-11 border-b-[3px] px-1 text-[15px] ${tab === value ? 'border-accent font-bold' : 'border-transparent font-medium text-ink2'}`}>{label}</button>
  )
  return (
    <div role="tablist" className="flex gap-5 border-b border-line px-4 desk:px-5">
      {item('discover', t(mixed ? 'tabPlaces' : 'tabDiscover'))}
      {item('saved', n > 0 ? `${t('tabSaved')} ${n}` : t('tabSaved'))}
    </div>
  )
}

function MapButton({ icon, label, onClick, pressed, busy, disabled }: {
  icon: IconName; label: string; onClick: () => void; pressed?: boolean; busy?: boolean; disabled?: boolean
}) {
  return (
    <button type="button" aria-label={label} title={label} aria-pressed={pressed} aria-busy={busy} disabled={disabled} onClick={onClick}
      className={`flex size-11 items-center justify-center first:rounded-t-lg last:rounded-b-lg not-first:border-t not-first:border-line focus-visible:z-10 ${pressed ? 'bg-ink text-paper' : 'hover:bg-sunk'} ${busy ? 'animate-pulse text-accent' : ''}`}>
      <Icon name={icon} />
    </button>
  )
}

export function App() {
  const { t, lang } = useT()
  const desktop = useDesktop()
  const dark = useDark()
  const now = useNow()
  const app = useApp()
  const { ix, filters, tab, selected, geo, dialog, toast } = app
  const origin = useApp(originPoint)
  const places = useSaved((s) => s.places)
  const [mapFailed, setMapFailed] = useState(false)
  const [tilesFailed, setTilesFailed] = useState(false)
  const [geoSeen, setGeoSeen] = useState<GeoStatus | null>(null)
  const agreed = usePrefs((s) => s.agreed)
  const hours = useHours(filters.openNow)
  const main = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const { load, set, followAddress } = useApp.getState()
    void load()
    void useSaved.getState().init()
    const online = () => {
      set({ online: navigator.onLine })
      if (useApp.getState().link === 'unchecked') useApp.getState().checkAddress()
    }
    window.addEventListener('online', online)
    window.addEventListener('offline', online)
    window.addEventListener('popstate', followAddress)
    return () => {
      window.removeEventListener('online', online)
      window.removeEventListener('offline', online)
      window.removeEventListener('popstate', followAddress)
    }
  }, [])

  useEffect(() => {
    document.documentElement.dataset.theme = dark ? 'dark' : 'light'
    document.querySelector('meta[name="theme-color"]')?.setAttribute('content', dark ? '#191816' : '#F6F2E9')
  }, [dark])

  const area = app.areaOn ? app.area : null
  const branch = selected ? (ix?.branches.get(selected) ?? null) : null
  const place = selected && !branch ? (area?.places.get(selected) ?? null) : null
  const opened = branch ?? place
  const openedName = opened && placeName(opened, lang).main
  // Before the first paint, because the language also decides the fonts.
  useLayoutEffect(() => {
    document.documentElement.lang = lang
    document.title = openedName ? `${openedName} | UmaMap` : t('docTitle')
    document.querySelector('meta[name="description"]')?.setAttribute('content', t('docDescription'))
  }, [lang, t, openedName])

  // Details open at the top; going back returns the phone list to where it was.
  const listTop = useRef(0)
  useLayoutEffect(() => {
    const scroller = main.current?.closest('[data-scroller]')
    if (!scroller) return
    if (selected) {
      scroller.scrollTop = 0
      return
    }
    scroller.scrollTop = listTop.current
    const remember = () => { listTop.current = scroller.scrollTop }
    scroller.addEventListener('scroll', remember)
    return () => scroller.removeEventListener('scroll', remember)
  }, [selected, desktop])
  // Closing a place puts focus back on its row, or on the list if a filter has hidden it. Focus that is
  // on a control, such as on the switch that closed the place, stays there.
  const lastOpen = useRef<string | null>(null)
  useEffect(() => {
    const closed = lastOpen.current
    lastOpen.current = selected
    const list = document.getElementById('places')
    if (selected || !closed || ![null, document.body, list].includes(document.activeElement as HTMLElement | null)) return
    const row = document.querySelector<HTMLElement>(`#places :is([data-branch="${CSS.escape(closed)}"], [data-place="${CSS.escape(closed)}"])`)
    ;(row ?? list)?.focus({ preventScroll: true })
  }, [selected])
  useLayoutEffect(() => {
    listTop.current = 0
    document.getElementById('places')?.closest('[data-scroller]')?.scrollTo({ top: 0 })
  }, [tab])

  const states = useMemo(
    () => (filters.openNow && hours.mod && ix ? openStates(hours.mod, [...ix.data.branches, ...(area?.places.values() ?? [])], now) : null),
    [filters.openNow, hours.mod, ix, area, now],
  )
  // Until the hours parser is ready, show everything instead of an empty map.
  const inForce = useMemo(() => (filters.openNow && !states ? { ...filters, openNow: false } : filters), [filters, states])
  const outcome = useMemo(() => (ix ? applyFilters(ix, inForce, origin, states) : NOTHING), [ix, inForce, origin, states])
  const others = useMemo(() => (area ? filterPlaces(area.places.values(), inForce, origin, states) : null), [area, inForce, origin, states])

  const onMap = useMemo(() => {
    if (tab === 'saved' && app.savedOnMap) return ix?.data.branches.filter((b) => b.id in places) ?? []
    return outcome.results.map((r) => r.branch)
  }, [tab, app.savedOnMap, ix, places, outcome])

  const areaOnMap = useMemo(
    () => (area && others && !(tab === 'saved' && app.savedOnMap) ? { places: others.results.map((r) => r.place), center: area.data.center, radiusM: area.data.radiusM } : null),
    [area, others, tab, app.savedOnMap],
  )

  const list = tab === 'saved' ? <Saved /> : (
    <Discover outcome={outcome} area={others} states={states} hours={{ loading: !hours.mod && !hours.failed, failed: hours.failed, retry: hours.retry }} />
  )
  const details = branch ? <Detail key={branch.id} branch={branch} /> : place ? <PlaceDetail key={place.id} place={place} /> : null
  const menu = (
    <button type="button" className="icon-btn" aria-label={t('menu')} aria-haspopup="dialog" onClick={(e) => { e.currentTarget.focus(); app.set({ dialog: 'menu' }) }}><Icon name="menu" /></button>
  )
  const geoKey = GEO_NOTICE[geo]
  const notices = (
    <>
      {(!agreed || agreed < LEGAL_DATE) && (
        <Notice>
          {t('legalNotice')}{' '}
          <button type="button" className="link -my-2.5 min-h-11 font-semibold" onClick={(e) => { e.currentTarget.focus(); app.set({ dialog: 'legal' }) }}>{t('legalRead')}</button>{' '}
          <button type="button" className="-my-2.5 ml-3 min-h-11 min-w-11 font-bold underline underline-offset-4" onClick={() => usePrefs.getState().set({ agreed: LEGAL_DATE })}>{t('legalAgree')}</button>
        </Notice>
      )}
      {!app.online && <Notice>{t('offline')}</Notice>}
      {app.link === 'checking' && <Notice>{t('linkChecking')}</Notice>}
      {app.link === 'missing' && <Notice onClose={() => app.set({ link: null })}>{t('linkMissing')}</Notice>}
      {app.link === 'unchecked' && (
        <Notice onClose={() => app.set({ link: null })}>
          {t('linkUnchecked')} <button type="button" className="link -my-2.5 min-h-11 font-semibold" onClick={app.checkAddress}>{t('retry')}</button>
        </Notice>
      )}
      {geoKey && geoSeen !== geo && <Notice onClose={() => setGeoSeen(geo)}>{t(geoKey)}</Notice>}
      {tilesFailed && app.online && <Notice onClose={() => setTilesFailed(false)}>{t('mapTilesFailed')}</Notice>}
    </>
  )
  const searchHere = app.pendingBounds && !selected && tab === 'discover' && (
    <button type="button" onClick={app.searchHere}
      className="pointer-events-auto mx-auto flex min-h-11 items-center gap-2 rounded-lg bg-ink px-4 text-[14px] font-bold text-paper shadow-float">
      <Icon name="search" size={16} />{t('searchHere')}
    </button>
  )

  return (
    <div className="flex h-full">
      <a href="#places" className="sr-only z-50 bg-raised px-4 py-3 focus:not-sr-only focus:absolute focus:top-2 focus:left-2">{t('skipToList')}</a>

      {desktop && (
        <aside aria-label={t('placesPanel')} className="z-30 flex w-[400px] shrink-0 flex-col border-r border-line bg-paper">
          <header className="px-5 pt-4 pb-1">
            <div className="flex items-center">
              <h1 className="flex-1"><Wordmark /></h1>
              <LanguageSelect /><span className="-mr-2.5">{menu}</span>
            </div>
            <p className="mb-2.5 text-[12px] text-ink2">{t('tagline')}</p>
            <SearchBox />
            <div className="mt-1.5"><QuickChips /></div>
          </header>
          <Tabs />
          <div id="places" data-scroller tabIndex={-1} className="min-h-0 flex-1 overflow-y-auto overscroll-contain focus:outline-none">{list}</div>
        </aside>
      )}

      <main className="relative min-w-0 flex-1 overflow-hidden bg-sunk">
        {mapFailed ? (
          <MapMessage title={t('mapNoWebgl')} hint={t('mapNoWebglHint')} />
        ) : (
          <MapBoundary branches={onMap} area={areaOnMap} dark={dark} onFailed={() => setMapFailed(true)} onTiles={setTilesFailed} />
        )}

        {!desktop && (
          <div className="absolute inset-x-0 top-0 z-30 px-3 pt-[max(10px,env(safe-area-inset-top))]">
            <h1 className="sr-only">UmaMap, {t('tagline')}</h1>
            <SearchBox trailing={<><LanguageSelect />{menu}</>} />
          </div>
        )}
        {!desktop && (
          <div className="absolute inset-x-0 top-[calc(max(10px,env(safe-area-inset-top))+52px)] z-10 *:px-3"><QuickChips /></div>
        )}
        <div className={`pointer-events-none absolute z-10 flex flex-col gap-2 ${desktop ? `top-4 right-20 ${opened ? 'left-20 min-[1200px]:left-[420px]' : 'left-20'} mx-auto max-w-md` : 'inset-x-3 top-[calc(max(10px,env(safe-area-inset-top))+100px)]'}`}>
          {searchHere}{notices}
        </div>

        {!mapFailed && (
          <div role="group" aria-label={t('mapControls')}
            className="absolute right-3 bottom-[calc(var(--sheet)+30px)] z-10 rounded-lg border border-line bg-raised shadow-float desk:right-4 desk:bottom-9">
            {desktop && <MapButton icon="plus" label={t('zoomIn')} onClick={() => app.move({ kind: 'zoom', by: 1 })} />}
            {desktop && <MapButton icon="minus" label={t('zoomOut')} onClick={() => app.move({ kind: 'zoom', by: -1 })} />}
            <MapButton icon="heat" label={t('heatmap')} pressed={app.heatmap} onClick={() => app.set({ heatmap: !app.heatmap })} />
            <MapButton icon="locate" label={t(geo === 'locating' ? 'locating' : 'locate')} busy={geo === 'locating'} disabled={geo === 'locating'}
              onClick={() => { setGeoSeen(null); app.locate() }} />
          </div>
        )}

        {!desktop && (
          <Sheet label={t('placesPanel')} header={opened ? <DetailBar branch={branch} /> : <Tabs />}>
            <div id="places" ref={main} tabIndex={-1} className="focus:outline-none">
              {details}
              {/* Hidden, not taken out: building thousands of rows again made going back slow. */}
              <div hidden={!!details}>{list}</div>
            </div>
          </Sheet>
        )}
        {!desktop && !opened && app.snap === 'full' && !mapFailed && (
          <button type="button" onClick={() => app.set({ snap: 'peek' })}
            className="absolute bottom-[max(16px,env(safe-area-inset-bottom))] left-1/2 z-30 flex min-h-11 -translate-x-1/2 items-center gap-2 rounded-lg bg-ink px-4 text-[14px] font-bold text-paper shadow-float">
            <Icon name="locate" size={16} />{t('showMap')}
          </button>
        )}
      </main>

      {desktop && opened && (
        // On narrow desktops this covers the list, but not the row with the language and the menu.
        <aside aria-labelledby="detail-name" className="absolute top-[60px] bottom-0 left-0 z-40 flex w-[400px] flex-col border-t border-r border-line bg-paper min-[1200px]:top-0 min-[1200px]:left-[400px] min-[1200px]:z-20 min-[1200px]:border-t-0 min-[1200px]:shadow-float">
          <DetailBar branch={branch} />
          <div ref={main} data-scroller className="min-h-0 flex-1 overflow-y-auto overscroll-contain">{details}</div>
        </aside>
      )}

      {dialog === 'filters' && <FilterDialog outcome={outcome} others={others} />}
      {dialog === 'menu' && <MenuDialog />}
      {dialog === 'about' && <AboutDialog />}
      {dialog === 'legal' && <LegalDialog />}

      <div aria-live="polite" className="pointer-events-none absolute inset-x-3 bottom-[max(20px,env(safe-area-inset-bottom))] z-50 flex justify-center">
        {toast && (
          <div className="pointer-events-auto flex min-h-12 items-center gap-2 rounded-lg bg-ink pr-1.5 pl-4 text-[14px] text-paper shadow-float">
            <span className="py-2 pr-2.5">{t(toast.key, toast.params)}</span>
            {toast.undo && (
              <button type="button" className="min-h-11 px-3 font-bold underline underline-offset-4" onClick={() => { toast.undo?.(); app.dismissToast() }}>{t('undo')}</button>
            )}
          </div>
        )}
      </div>
    </div>
  )
}

function Wordmark() {
  return (
    <span className="flex items-center gap-1.5 text-[20px] leading-none font-extrabold tracking-tight">
      <svg width="18" height="18" viewBox="0 0 20 20" aria-hidden="true"><circle cx="10" cy="10" r="7.5" fill="none" stroke="var(--c-accent)" strokeWidth="4" /></svg>
      UmaMap
    </span>
  )
}
