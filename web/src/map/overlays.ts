import type { FeatureCollection, Point, Polygon } from 'geojson'
import type { ExpressionSpecification, GeoJSONSource, LayerSpecification, Map as MapLibreMap, StyleSpecification } from 'maplibre-gl'
import { stationLabel, type T } from '../i18n'
import { circleRing } from '../lib/geo'
import type { Branch, Lang, LatLng, Station } from '../types'
import { addPinImages, clusterImage } from './images'

export const HIT_LAYERS = ['selected', 'hovered', 'pins', 'clusters']
const ACCENT = '#C8371B'

/** Used when the remote style cannot be reached: pins still have a surface to sit on. */
export const blankStyle = (dark: boolean): StyleSpecification => ({
  version: 8,
  sources: {},
  layers: [{ id: 'background', type: 'background', paint: { 'background-color': dark ? '#22201C' : '#EDE8DC' } }],
})

/** The hosted dark style is near-black on near-black. First matching layer name wins. */
const DARK_FILL: [RegExp, string][] = [[/^water/, '#1B2F38'], [/park|wood/, '#2A2E22'], [/building/, '#2B2823'], [/./, '#22201C']]
const DARK_LINE: [RegExp, string][] = [
  [/^waterway/, '#1B2F38'], [/dashline/, '#22201C'], [/^rail/, '#4A453D'], [/casing/, '#1A1815'], [/motorway/, '#5E5649'],
  [/major/, '#4B453A'], [/^highway|^road|taxiway/, '#353129'], [/runway/, '#353129'], [/./, '#5A5347'],
]
const pick = (table: [RegExp, string][], id: string) => table.find(([re]) => re.test(id))?.[1] ?? '#22201C'

function darkLayer(l: LayerSpecification): LayerSpecification {
  switch (l.type) {
    case 'background': return { ...l, paint: { 'background-color': '#22201C' } }
    case 'fill': return { ...l, paint: { ...l.paint, 'fill-color': pick(DARK_FILL, l.id), ...(l.id === 'building' && { 'fill-outline-color': '#38342D' }) } }
    case 'line': return { ...l, paint: { ...l.paint, 'line-color': pick(DARK_LINE, l.id) } }
    case 'symbol': return {
      ...l, paint: { ...l.paint, 'text-color': l.id.startsWith('water') ? '#7FA0AE' : l.id.startsWith('place') ? '#C2B9A9' : '#A39A8B', 'text-halo-color': '#1A1815', 'text-halo-width': 1.2 },
    }
    default: return l
  }
}

/** Quieter base map: no highway shields, softer place names, no reference to a missing sprite. */
export function calmStyle(style: StyleSpecification, dark: boolean): StyleSpecification {
  const layers = style.layers.filter((l) => !/shield/.test(l.id)).map((l) => {
    if (l.type === 'fill' && l.paint?.['fill-pattern'] === 'wood-pattern') {
      const { 'fill-pattern': _missing, ...paint } = l.paint
      const plain = { ...l, paint }
      return dark ? darkLayer(plain) : plain
    }
    if (dark) return darkLayer(l)
    if (l.type === 'background') return { ...l, paint: { 'background-color': '#F1EEE6' } }
    if (l.type === 'symbol' && /^(label_|highway-name)/.test(l.id)) return { ...l, paint: { ...l.paint, 'text-color': '#756F64' } }
    return l
  })
  return { ...style, layers }
}

export interface OverlayData {
  branches: Branch[]
  stations: Station[]
  selected: Branch | null
  hovered: Branch | null
  origin: LatLng | null
  radius: number | null
  user: LatLng | null
  heatmap: boolean
  lang: Lang
  t: T
}

const points = <P extends object>(items: (LatLng & { properties: P })[]): FeatureCollection<Point, P> => ({
  type: 'FeatureCollection',
  features: items.map((i) => ({ type: 'Feature', properties: i.properties, geometry: { type: 'Point', coordinates: [i.lng, i.lat] } })),
})
const pin = (b: Branch) => ({ lat: b.lat, lng: b.lng, properties: { id: b.id, category: b.category, score: b.ranking.score } })
const EMPTY = points([])

/** Returns false if the style changed while images were being prepared. */
export async function addOverlays(map: MapLibreMap, dark: boolean, hasGlyphs: boolean, current: () => boolean): Promise<boolean> {
  map.setMissingStyleImageResolver((id) => {
    if (!id.startsWith('cluster-')) return
    const image = clusterImage(id.slice(8), dark)
    if (image && !map.hasImage(id)) map.addImage(id, image, { pixelRatio: 3 })
  })
  await addPinImages(map, dark)
  if (!current() || map.getSource('places')) return false

  map.addSource('radius', { type: 'geojson', data: EMPTY })
  map.addSource('stations', { type: 'geojson', data: EMPTY })
  map.addSource('heat', { type: 'geojson', data: EMPTY })
  map.addSource('places', { type: 'geojson', data: EMPTY, cluster: true, clusterRadius: 42, clusterMaxZoom: 15 })
  map.addSource('user', { type: 'geojson', data: EMPTY })
  map.addSource('hovered', { type: 'geojson', data: EMPTY })
  map.addSource('selected', { type: 'geojson', data: EMPTY })

  map.addLayer({ id: 'radius-fill', type: 'fill', source: 'radius', paint: { 'fill-color': ACCENT, 'fill-opacity': 0.05 } })
  map.addLayer({
    id: 'radius-line', type: 'line', source: 'radius',
    paint: { 'line-color': ACCENT, 'line-width': 1.5, 'line-dasharray': [3, 2], 'line-opacity': 0.8 },
  })
  map.addLayer({
    id: 'heat', type: 'heatmap', source: 'heat', layout: { visibility: 'none' },
    paint: {
      'heatmap-weight': ['interpolate', ['linear'], ['get', 'score'], 0, 0.25, 1, 1],
      'heatmap-radius': ['interpolate', ['exponential', 1.6], ['zoom'], 9, 16, 13, 46, 16, 110],
      'heatmap-intensity': ['interpolate', ['linear'], ['zoom'], 9, 0.7, 15, 1.4],
      'heatmap-opacity': 0.7,
      'heatmap-color': ['interpolate', ['linear'], ['heatmap-density'],
        0, 'rgba(200,55,27,0)', 0.2, 'rgba(226,150,120,.45)', 0.5, 'rgba(214,96,62,.7)', 1, 'rgba(168,36,12,.95)'],
    },
  })
  if (hasGlyphs) {
    map.addLayer({
      id: 'stations', type: 'symbol', source: 'stations', minzoom: 13,
      layout: {
        'text-field': ['get', 'name'], 'text-font': ['Noto Sans Bold'], 'text-size': ['interpolate', ['linear'], ['zoom'], 13, 11, 16, 13.5],
        'text-padding': 12, 'symbol-sort-key': 1,
      },
      paint: {
        'text-color': dark ? '#DDD5C6' : '#4A453D', 'text-halo-color': dark ? '#191816' : '#FFFFFF', 'text-halo-width': 2,
      },
    })
  }
  map.addLayer({
    id: 'user-ring', type: 'circle', source: 'user',
    paint: { 'circle-radius': 18, 'circle-color': '#2B6CB0', 'circle-opacity': 0.16 },
  })
  map.addLayer({
    id: 'user', type: 'circle', source: 'user',
    paint: { 'circle-radius': 7, 'circle-color': '#2B6CB0', 'circle-stroke-color': '#FFFFFF', 'circle-stroke-width': 3 },
  })
  map.addLayer({
    id: 'pins', type: 'symbol', source: 'places', filter: ['!', ['has', 'point_count']],
    layout: {
      'icon-image': ['concat', 'pin-', ['get', 'category']], 'icon-allow-overlap': true,
      'icon-size': ['interpolate', ['linear'], ['zoom'], 10, 0.96, 15, 1.12], 'symbol-sort-key': ['get', 'score'],
    },
    paint: { 'icon-opacity-transition': { duration: 200 } },
  })
  map.addLayer({
    id: 'clusters', type: 'symbol', source: 'places', filter: ['has', 'point_count'],
    layout: { 'icon-image': ['concat', 'cluster-', ['to-string', ['get', 'point_count']]], 'icon-allow-overlap': true },
  })
  map.addLayer({
    id: 'hovered', type: 'symbol', source: 'hovered',
    layout: {
      'icon-image': ['concat', 'sel-', ['get', 'category']], 'icon-allow-overlap': true, 'icon-ignore-placement': true,
      'icon-anchor': 'bottom', 'icon-size': 0.8,
    },
  })
  map.addLayer({
    id: 'selected', type: 'symbol', source: 'selected',
    layout: {
      'icon-image': ['concat', 'sel-', ['get', 'category']], 'icon-allow-overlap': true, 'icon-ignore-placement': true, 'icon-anchor': 'bottom',
    },
  })
  return true
}

const setData = (map: MapLibreMap, id: string, data: FeatureCollection) => map.getSource<GeoJSONSource>(id)?.setData(data)

export function syncPlaces(map: MapLibreMap, d: Pick<OverlayData, 'branches'>) {
  const fc = points(d.branches.map(pin))
  setData(map, 'places', fc)
  setData(map, 'heat', fc)
}

export function syncMarks(map: MapLibreMap, d: Omit<OverlayData, 'branches' | 'stations' | 'lang' | 't'>) {
  setData(map, 'selected', d.selected ? points([pin(d.selected)]) : EMPTY)
  setData(map, 'hovered', d.hovered && d.hovered !== d.selected ? points([pin(d.hovered)]) : EMPTY)
  setData(map, 'user', d.user ? points([{ ...d.user, properties: {} }]) : EMPTY)
  const area: FeatureCollection<Polygon> = {
    type: 'FeatureCollection',
    features: d.origin && d.radius
      ? [{ type: 'Feature', properties: {}, geometry: { type: 'Polygon', coordinates: [circleRing(d.origin, d.radius)] } }]
      : [],
  }
  setData(map, 'radius', area)
  if (map.getLayer('pins')) {
    // The enlarged marker replaces the ordinary one instead of sitting on top of it.
    const lifted = [d.selected?.id ?? '', d.hovered?.id ?? '']
    map.setFilter('pins', ['all', ['!', ['has', 'point_count']], ['!', ['in', ['get', 'id'], ['literal', lifted]]]])
  }
  if (map.getLayer('heat')) {
    map.setLayoutProperty('heat', 'visibility', d.heatmap ? 'visible' : 'none')
    // With the heatmap on, pins come back once the visitor is close enough to pick one.
    for (const id of ['pins', 'clusters']) map.setLayerZoomRange(id, d.heatmap ? 14 : 0, 24)
  }
}

export function syncLabels(map: MapLibreMap, d: Pick<OverlayData, 'stations' | 'lang' | 't'>) {
  setData(map, 'stations', points(d.stations.map((s) => ({ lat: s.lat, lng: s.lng, properties: { name: stationLabel(s, d.lang, d.t) } }))))
  const name: ExpressionSpecification = d.lang === 'en'
    ? ['coalesce', ['get', 'name:latin'], ['get', 'name_en'], ['get', 'name']]
    : ['coalesce', ['get', 'name:ja'], ['get', 'name']]
  for (const layer of map.getStyle().layers) {
    if (layer.type !== 'symbol' || !('source' in layer) || layer.source !== 'openmaptiles') continue
    const field = layer.layout?.['text-field']
    if (field && JSON.stringify(field).includes('name')) map.setLayoutProperty(layer.id, 'text-field', name)
  }
}
