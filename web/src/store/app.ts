import { create } from 'zustand'
import { AREA, AREA_PAGE } from '../config'
import { indexDataset, type Indexed } from '../data'
import { indexArea, loadArea, type AreaIndex } from '../data/area'
import { loadDataset } from '../data/load'
import type { Key, Params } from '../i18n'
import { EMPTY_FILTERS, type Filters } from '../lib/filters'
import { isCovered, type Bounds } from '../lib/geo'
import type { Category, LatLng } from '../types'

export type Snap = 'peek' | 'half' | 'full'
export type Tab = 'discover' | 'saved'
export type GeoStatus = 'idle' | 'locating' | 'ok' | 'denied' | 'unavailable' | 'outside'
/** Where distances are measured from. */
export type Origin = { kind: 'user' } | { kind: 'area' | 'station'; id: string }
export interface Toast { id: number; key: Key; params?: Params; undo?: () => void }
export type Camera =
  | { kind: 'spot'; at: LatLng; minZoom: number } | { kind: 'point'; at: LatLng; zoom: number } | { kind: 'all' } | { kind: 'zoom'; by: number }
  | { kind: 'radius'; at: LatLng; metres: number }

interface AppState {
  status: 'loading' | 'ready' | 'error'
  ix: Indexed | null
  skipped: number
  online: boolean

  /** Every food place in one area, shown beside the recommended ones when the visitor asks for it. */
  areaOn: boolean
  areaStatus: 'idle' | 'loading' | 'ready' | 'error'
  area: AreaIndex | null
  /** Rows of the area list on screen. Kept here so that coming back from a place finds the same list. */
  areaRows: number

  filters: Filters
  tab: Tab
  savedOnMap: boolean
  selected: string | null
  hovered: string | null
  snap: Snap
  dialog: 'filters' | 'menu' | 'about' | 'legal' | null
  heatmap: boolean
  toast: Toast | null
  /** State of a shared link whose place is not in the data on screen. */
  link: 'checking' | 'missing' | 'unchecked' | null

  user: LatLng | null
  geo: GeoStatus
  origin: Origin | null
  /** Set after the visitor pans, until they search the new area. */
  pendingBounds: Bounds | null
  /** Camera request for the map; the counter makes repeats count. */
  camera: { n: number; to: Camera } | null

  load: () => Promise<void>
  set: (patch: Partial<Pick<AppState,
    'tab' | 'savedOnMap' | 'hovered' | 'snap' | 'dialog' | 'heatmap' | 'online' | 'pendingBounds' | 'link' | 'areaRows'>>) => void
  setFilters: (patch: Partial<Filters>) => void
  clearFilters: () => void
  clearOrigin: () => void
  showArea: (on: boolean) => Promise<void>
  /** Opens the place named in the address, or closes the open one. */
  followAddress: () => void
  /** Looks again for the place named in the address, if it is still not known. */
  checkAddress: () => void
  select: (id: string | null, opts?: { fly?: boolean; history?: boolean }) => void
  goTo: (origin: Origin, at: LatLng, zoom: number) => void
  move: (to: Camera) => void
  searchHere: () => void
  /** Lists only what lies in these bounds, for a tap that could mean several places. */
  listWithin: (bounds: Bounds) => void
  locate: () => void
  notify: (key: Key, params?: Params, undo?: () => void) => void
  dismissToast: () => void
}

/** `r` names a recommended place. `p` names one from the list of `area`. */
function address() {
  const q = new URLSearchParams(location.search)
  return { r: q.get('r'), p: q.get('area') === AREA.id ? q.get('p') : null }
}
const clearAddress = () => window.history.replaceState(null, '', '/')

let areaLoad = 0
let linkCheck = 0
let toastTimer: ReturnType<typeof setTimeout> | undefined

export const useApp = create<AppState>((set, get) => {
  /** The data on screen may be an old cached copy, so ask the network before calling a link bad. */
  const checkLink = async (id: string) => {
    const mine = ++linkCheck
    // Opening or searching for anything else changes the address, which ends the wait.
    const waiting = () => mine === linkCheck && get().selected === null && address().r === id
    set({ link: 'checking' })
    try {
      const { dataset, skipped } = await loadDataset(true)
      if (!waiting()) return
      const ix = indexDataset(dataset)
      if (ix.branches.has(id)) {
        set((s) => ({ ix, skipped, area: s.area && indexArea(s.area, ix.branches) }))
        get().select(id, { history: false })
      } else {
        set({ link: 'missing' })
        clearAddress()
      }
    } catch {
      // Not knowing is not the same as missing: keep the address so it can be tried again.
      if (waiting()) set({ link: 'unchecked' })
    }
  }

  return {
  status: 'loading', ix: null, skipped: 0, online: typeof navigator === 'undefined' || navigator.onLine,
  areaOn: false, areaStatus: 'idle', area: null, areaRows: AREA_PAGE,
  filters: EMPTY_FILTERS, tab: 'discover', savedOnMap: true, selected: null, hovered: null, snap: 'half', dialog: null,
  heatmap: false, toast: null, link: null, user: null, geo: 'idle', origin: null, pendingBounds: null, camera: null,

  load: async () => {
    set({ status: 'loading' })
    try {
      const { dataset, skipped } = await loadDataset()
      const ix = indexDataset(dataset)
      set({ status: 'ready', ix, skipped })
      const { r } = address()
      if (!r || !ix.branches.has(r)) get().move({ kind: 'all' })
      get().followAddress()
    } catch {
      set({ status: 'error' })
    }
  },
  set: (patch) => set(patch),
  setFilters: (patch) => set((s) => ({ filters: { ...s.filters, ...patch } })),
  clearFilters: () => set((s) => ({ filters: { ...EMPTY_FILTERS, sort: s.filters.sort }, pendingBounds: null })),

  showArea: async (on) => {
    const mine = ++areaLoad
    if (!on) {
      const { selected, area } = get()
      if (selected && area?.places.has(selected)) get().select(null)
      // Categories that only the other places have lose their chip, so a filter on one could not be seen or cleared there.
      const has = (c: Category) => get().ix?.data.branches.some((b) => b.category === c || b.secondaryCategories.includes(c)) ?? false
      // The limits set by a tap on close dots would hide the recommended places too.
      set((s) => ({ areaOn: false, pendingBounds: null, filters: { ...s.filters, bounds: null, categories: s.filters.categories.filter(has) } }))
      return
    }
    // The map moves to the area, so limits set for another place no longer make sense.
    set((s) => ({ areaOn: true, areaRows: AREA_PAGE, pendingBounds: null, filters: { ...s.filters, bounds: null, radius: null } }))
    if (!get().area) {
      set({ areaStatus: 'loading' })
      try {
        const loaded = await loadArea(AREA.id)
        if (mine !== areaLoad) return
        set((s) => ({ area: indexArea(loaded, s.ix?.branches ?? new Map()), areaStatus: 'ready' }))
      } catch {
        if (mine === areaLoad) set({ areaStatus: 'error' })
        return
      }
    }
    const { area, selected } = get()
    if (address().p) get().followAddress()
    else if (area && !selected) get().move({ kind: 'radius', at: area.data.center, metres: area.data.radiusM })
  },
  followAddress: () => {
    const { r, p } = address()
    const { ix, area, areaOn, select } = get()
    if (p) {
      if (!areaOn || !area) {
        select(null, { history: false })
        // Once the list has arrived, `showArea` comes back here. If it failed, the visitor can retry.
        if (!areaOn) void get().showArea(true)
        return
      }
      const twin = area.twins.get(p)
      if (twin) {
        window.history.replaceState(null, '', `/?r=${encodeURIComponent(twin)}`)
        select(twin, { history: false })
      } else if (area.places.has(p)) select(p, { history: false })
      else {
        select(null, { history: false })
        set({ link: 'missing' })
        clearAddress()
      }
      return
    }
    select(r && ix?.branches.has(r) ? r : null, { history: false })
    get().checkAddress()
  },
  checkAddress: () => {
    const id = address().r
    if (id && get().ix && !get().ix?.branches.has(id)) void checkLink(id)
  },
  clearOrigin: () => set((s) => ({ origin: null, filters: { ...s.filters, radius: null, sort: 'recommended' } })),

  select: (id, { fly = true, history = true } = {}) => {
    const before = get().selected
    set((s) => ({ selected: id, ...(id && { link: null }), hovered: null, snap: id ? 'half' : s.snap === 'full' ? 'half' : s.snap }))
    if (history && before !== id) {
      const isPlace = id !== null && !get().ix?.branches.has(id)
      const url = !id ? '/' : isPlace ? `/?area=${AREA.id}&p=${encodeURIComponent(id)}` : `/?r=${encodeURIComponent(id)}`
      if (id && !before) window.history.pushState(null, '', url)
      else window.history.replaceState(null, '', url)
    }
    if (!id || !fly) return
    const branch = get().ix?.branches.get(id)
    const at = branch ?? get().area?.places.get(id)
    // Places from the area list stand much closer together.
    if (at) get().move({ kind: 'spot', at, minZoom: branch ? 15 : 17.5 })
  },
  move: (to) => set((s) => ({ camera: { n: (s.camera?.n ?? 0) + 1, to } })),
  goTo: (origin, at, zoom) => {
    set((s) => ({
      origin, selected: null, link: null, tab: 'discover', pendingBounds: null,
      filters: { ...s.filters, text: '', bounds: null, sort: 'distance' },
    }))
    if (address().r || address().p) clearAddress()
    get().move({ kind: 'point', at, zoom })
  },
  searchHere: () =>
    set((s) => ({ filters: { ...s.filters, bounds: s.pendingBounds, radius: null, text: '' }, pendingBounds: null, tab: 'discover' })),
  listWithin: (bounds) => {
    // An open place would cover the list.
    if (get().selected) get().select(null)
    set((s) => ({ filters: { ...s.filters, bounds, radius: null, text: '' }, pendingBounds: null, tab: 'discover', snap: 'half' }))
  },

  locate: () => {
    if (!('geolocation' in navigator)) {
      set({ geo: 'unavailable' })
      return
    }
    set({ geo: 'locating' })
    navigator.geolocation.getCurrentPosition(
      ({ coords }) => {
        const user = { lat: coords.latitude, lng: coords.longitude }
        const places = get().ix?.data.branches
        if (!places || isCovered(user, places)) {
          set({ user, geo: 'ok' })
          get().goTo({ kind: 'user' }, user, 14.5)
        } else {
          if (get().origin?.kind === 'user') get().clearOrigin()
          set({ user: null, geo: 'outside' })
        }
      },
      (err) => set({ geo: err.code === err.PERMISSION_DENIED ? 'denied' : 'unavailable' }),
      { enableHighAccuracy: true, timeout: 12_000, maximumAge: 60_000 },
    )
  },
  notify: (key, params, undo) => {
    clearTimeout(toastTimer)
    set({ toast: { id: Date.now(), key, ...(params && { params }), ...(undo && { undo }) } })
    toastTimer = setTimeout(() => set({ toast: null }), undo ? 7000 : 3500)
  },
  dismissToast: () => set({ toast: null }),
  }
})

export function originPoint(s: Pick<AppState, 'origin' | 'user' | 'ix'>): LatLng | null {
  if (!s.origin) return null
  if (s.origin.kind === 'user') return s.user
  return (s.origin.kind === 'area' ? s.ix?.areas.get(s.origin.id) : s.ix?.stations.get(s.origin.id)) ?? null
}
