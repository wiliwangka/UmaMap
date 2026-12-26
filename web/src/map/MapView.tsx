import {
  AttributionControl, Map as MapLibreMap, setWorkerUrl, type ErrorEvent, type GeoJSONSource, type LngLatBoundsLike, type PaddingOptions, type StyleSpecification,
} from 'maplibre-gl'
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url'
import { useEffect, useRef, useState } from 'react'
import { goToAreaList } from '../components/Area'
import { MAP_STYLES, TOKYO_CENTER } from '../config'
import { circleRing, openingPlaces } from '../lib/geo'
import { useT } from '../store/prefs'
import { originPoint, useApp } from '../store/app'
import type { Branch } from '../types'
import { addOverlays, blankStyle, calmStyle, HIT_LAYERS, syncArea, syncLabels, syncMarks, syncPlaces, type AreaOverlay, type Spot } from './overlays'

setWorkerUrl(workerUrl)

const DESKTOP = '(min-width: 900px)'

/** Space hidden behind the sheet, the search bar or the detail column. */
function visiblePadding(el: HTMLElement, detailOpen: boolean): Required<PaddingOptions> {
  if (window.matchMedia(DESKTOP).matches) {
    const detail = detailOpen && window.innerWidth >= 1200 ? 400 : 0
    return { top: 72, bottom: 48, left: detail + 48, right: 64 }
  }
  const sheet = parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--sheet')) || 0
  const top = 132
  return { top, bottom: Math.max(24, Math.min(sheet + 28, el.clientHeight - top - 120)), left: 28, right: 28 }
}

/** An offset, unlike easeTo's own padding, does not stay on the map afterwards. */
const offsetFor = (p: Required<PaddingOptions>): [number, number] => [(p.left - p.right) / 2, (p.top - p.bottom) / 2]

export interface MapViewProps { branches: Branch[]; area: AreaOverlay | null; dark: boolean; onFailed: () => void; onTiles: (failed: boolean) => void }

export default function MapView({ branches, area, dark, onFailed, onTiles }: MapViewProps) {
  const { t, lang } = useT()
  const el = useRef<HTMLDivElement>(null)
  const [map, setMap] = useState<MapLibreMap | null>(null)
  /** Increases every time overlays exist on a fresh style, which re-runs the sync effects. */
  const [epoch, setEpoch] = useState(0)
  const ix = useApp((s) => s.ix)
  const areaIx = useApp((s) => s.area)
  const selected = useApp((s) => s.selected)
  const hovered = useApp((s) => s.hovered)
  const heatmap = useApp((s) => s.heatmap)
  const radius = useApp((s) => s.filters.radius)
  const user = useApp((s) => s.user)
  const origin = useApp(originPoint)
  const camera = useApp((s) => s.camera)
  const tiles = useRef(onTiles)
  const failed = useRef(onFailed)
  useEffect(() => {
    tiles.current = onTiles
    failed.current = onFailed
  })

  useEffect(() => {
    if (!el.current) return
    let m: MapLibreMap
    try {
      m = new MapLibreMap({
        container: el.current,
        style: blankStyle(false),
        center: TOKYO_CENTER,
        zoom: 10.6,
        minZoom: 4, // all of Japan
        maxZoom: 19,
        attributionControl: false,
        dragRotate: false,
        pitchWithRotate: false,
        touchPitch: false,
        fadeDuration: 150,
      })
    } catch {
      failed.current()
      return
    }
    m.touchZoomRotate.disableRotation()
    m.addControl(new AttributionControl({ compact: false }), 'bottom-right')

    m.on('click', (e) => {
      const r = 14
      const offset = offsetFor(visiblePadding(m.getContainer(), useApp.getState().selected !== null))
      const layers = HIT_LAYERS.filter((id) => m.getLayer(id))
      const hits = m.queryRenderedFeatures([[e.point.x - r, e.point.y - r], [e.point.x + r, e.point.y + r]], { layers })
      const point = (f: (typeof hits)[number]) => (f.geometry.type === 'Point' ? f.geometry.coordinates : [0, 0]) as [number, number]
      const at = (f: (typeof hits)[number]) => {
        const p = m.project(point(f))
        return Math.hypot(p.x - e.point.x, p.y - e.point.y)
      }
      const near = hits.map((f) => ({ f, away: at(f) })).sort((a, b) => a.away - b.away)
      const hit = near.find(({ f }) => f.layer.id !== 'area')?.f
      if (!hit) {
        const [first, second] = near
        if (!first) return
        // Dots stand a few metres apart, so come closer first, then list the ones a finger cannot tell apart.
        if (m.getZoom() < 16.5) m.easeTo({ center: point(first.f), zoom: 17.5, offset })
        else if (second && second.away - first.away < 8) {
          const nw = m.unproject([e.point.x - r, e.point.y - r])
          const se = m.unproject([e.point.x + r, e.point.y + r])
          useApp.getState().listWithin({ north: nw.lat, west: nw.lng, south: se.lat, east: se.lng })
          requestAnimationFrame(goToAreaList)
        } else useApp.getState().select((first.f.properties as { id: string }).id)
        return
      }
      const props = hit.properties as { id?: string; cluster_id?: number }
      if (props.id) useApp.getState().select(props.id)
      else if (props.cluster_id !== undefined) {
        const center = point(hit)
        const source = m.getSource<GeoJSONSource>('places')
        void source?.getClusterExpansionZoom(props.cluster_id).then((zoom) => m.easeTo({ center, zoom: zoom + 0.3, offset }))
      }
    })
    m.on('mousemove', (e) => {
      const layers = HIT_LAYERS.filter((id) => m.getLayer(id))
      const over = layers.length > 0 && m.queryRenderedFeatures(e.point, { layers }).length > 0
      m.getCanvas().style.cursor = over ? 'pointer' : ''
    })
    m.on('moveend', (e) => {
      if (!e.originalEvent || m.getZoom() < 10.5 || !el.current) return
      const p = visiblePadding(el.current, useApp.getState().selected !== null)
      const { clientWidth: w, clientHeight: h } = el.current
      const nw = m.unproject([p.left - 28, p.top - 40])
      const se = m.unproject([w - 8, h - p.bottom])
      useApp.getState().set({ pendingBounds: { north: nw.lat, west: nw.lng, south: se.lat, east: se.lng } })
    })
    setMap(m)
    return () => {
      setMap(null)
      m.remove()
    }
  }, [])

  // Base style, with a blank one standing in when the tile host cannot be reached.
  useEffect(() => {
    if (!map) return
    let live = true
    let fellBack = false
    let ready = false
    let tileErrors = 0
    let latest = 0
    /** Styles can be replaced before they have loaded, so whatever belongs to an older one must give up. */
    const show = (style: StyleSpecification, hasGlyphs: boolean, loaded?: () => void) => {
      const mine = ++latest
      const current = () => live && mine === latest
      map.once('style.load', () => {
        if (!current()) return
        loaded?.()
        void addOverlays(map, dark, hasGlyphs, current).then((ok) => {
          if (ok) setEpoch((n) => n + 1)
        })
      })
      map.setStyle(style, { diff: false })
    }
    const fallBack = () => {
      if (!live || fellBack) return
      fellBack = true
      tiles.current(true)
      show(blankStyle(dark), false)
    }
    const onError = (e: ErrorEvent) => {
      if (!ready) return
      if ('sourceId' in e && e.sourceId === 'openmaptiles' && ++tileErrors === 4) tiles.current(true)
    }
    map.on('error', onError)

    const start = () => fetch(dark ? MAP_STYLES.dark : MAP_STYLES.light)
      .then((r) => {
        if (!r.ok) throw new Error(String(r.status))
        return r.json() as Promise<StyleSpecification>
      })
      .then((style) => {
        if (!live) return
        show(calmStyle(style, dark), true, () => {
          ready = true
          tiles.current(false)
        })
      })
      .catch(fallBack)
    void start()
    // MapLibre does not ask again for what it missed, so rebuild when the connection returns.
    const reconnect = () => {
      if (!fellBack && tileErrors === 0) return
      fellBack = ready = false
      tileErrors = 0
      void start()
    }
    window.addEventListener('online', reconnect)
    return () => {
      live = false
      window.removeEventListener('online', reconnect)
      map.off('error', onError)
    }
  }, [map, dark])

  useEffect(() => {
    if (map && epoch) syncPlaces(map, branches, ix?.pins)
  }, [map, epoch, branches, ix])

  useEffect(() => {
    if (map && epoch) syncArea(map, area, lang)
  }, [map, epoch, area, lang])

  useEffect(() => {
    if (!map || !epoch) return
    const find = (id: string | null): Spot | null => {
      const branch = id ? ix?.branches.get(id) : undefined
      if (branch) return { ...(ix?.pins.get(branch.id) ?? { lat: branch.lat, lng: branch.lng }), id: branch.id, icon: `sel-${branch.category}` }
      const place = id ? areaIx?.places.get(id) : undefined
      return place ? { id: place.id, lat: place.lat, lng: place.lng, icon: 'sel-area' } : null
    }
    syncMarks(map, { selected: find(selected), hovered: find(hovered), origin, radius, user, heatmap })
  }, [map, epoch, ix, areaIx, selected, hovered, origin, radius, user, heatmap])

  useEffect(() => {
    if (!map) return
    map.getCanvas().setAttribute('aria-label', t('mapLabel'))
    if (epoch) syncLabels(map, { stations: ix?.data.stations ?? [], lang, t })
  }, [map, epoch, ix, lang, t])

  useEffect(() => {
    if (!map || !camera || !el.current || !ix) return
    const { to } = camera
    const padding = visiblePadding(el.current, useApp.getState().selected !== null)
    const offset = offsetFor(padding)
    if (to.kind === 'zoom') map.easeTo({ zoom: map.getZoom() + to.by, duration: 250 })
    else if (to.kind === 'point') map.easeTo({ center: to.at, zoom: to.zoom, offset, duration: 700 })
    else if (to.kind === 'radius') {
      const ring = circleRing(to.at, to.metres, 4)
      const [e, n, w, s] = ring
      if (e && n && w && s) map.fitBounds([[w[0], s[1]], [e[0], n[1]]], { padding, duration: 700 })
    } else if (to.kind === 'spot') {
      map.easeTo({ center: to.at, zoom: Math.max(map.getZoom(), to.minZoom), offset, duration: 700 })
    } else if (ix.data.branches.length > 0) {
      const shown = openingPlaces(ix.data.branches)
      const lats = shown.map((b) => b.lat)
      const lngs = shown.map((b) => b.lng)
      const box: LngLatBoundsLike = [[Math.min(...lngs), Math.min(...lats)], [Math.max(...lngs), Math.max(...lats)]]
      map.fitBounds(box, { padding, maxZoom: 14, duration: 0 })
    }
  }, [map, camera, ix])

  return <div ref={el} className="absolute! inset-0" data-testid="map" data-ready={epoch > 0} />
}
