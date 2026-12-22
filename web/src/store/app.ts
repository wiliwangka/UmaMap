import { create } from 'zustand'
import { indexDataset, type Indexed } from '../data'
import { loadDataset } from '../data/load'
import type { Key, Params } from '../i18n'
import { EMPTY_FILTERS, type Filters } from '../lib/filters'
import { inTokyo, type Bounds } from '../lib/geo'
import type { LatLng } from '../types'

export type Snap = 'peek' | 'half' | 'full'
export type Tab = 'discover' | 'saved'
export type GeoStatus = 'idle' | 'locating' | 'ok' | 'denied' | 'unavailable' | 'outside'
/** Where distances are measured from. */
export type Origin = { kind: 'user' } | { kind: 'area' | 'station'; id: string }
export interface Toast { id: number; key: Key; params?: Params; undo?: () => void }
export type Camera =
  | { kind: 'branch'; id: string } | { kind: 'point'; at: LatLng; zoom: number } | { kind: 'all' } | { kind: 'zoom'; by: number }
  | { kind: 'radius'; at: LatLng; metres: number }

interface AppState {
  status: 'loading' | 'ready' | 'error'
  ix: Indexed | null
  skipped: number
  online: boolean

  filters: Filters
  tab: Tab
  savedOnMap: boolean
  selected: string | null
  hovered: string | null
  snap: Snap
  dialog: 'filters' | 'menu' | 'about' | null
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
    'tab' | 'savedOnMap' | 'hovered' | 'snap' | 'dialog' | 'heatmap' | 'online' | 'pendingBounds' | 'link'>>) => void
  setFilters: (patch: Partial<Filters>) => void
  clearFilters: () => void
  clearOrigin: () => void
  /** Looks again for the place named in the address, if it is still not known. */
  checkAddress: () => void
  select: (id: string | null, opts?: { fly?: boolean; history?: boolean }) => void
  goTo: (origin: Origin, at: LatLng, zoom: number) => void
  move: (to: Camera) => void
  searchHere: () => void
  locate: () => void
  notify: (key: Key, params?: Params, undo?: () => void) => void
  dismissToast: () => void
}

let linkCheck = 0
let toastTimer: ReturnType<typeof setTimeout> | undefined

export const useApp = create<AppState>((set, get) => {
  /** The data on screen may be an old cached copy, so ask the network before calling a link bad. */
  const checkLink = async (id: string) => {
    const mine = ++linkCheck
    // Opening or searching for anything else changes the address, which ends the wait.
    const waiting = () => mine === linkCheck && get().selected === null && new URLSearchParams(location.search).get('r') === id
    set({ link: 'checking' })
    try {
      const { dataset, skipped } = await loadDataset(true)
      if (!waiting()) return
      const ix = indexDataset(dataset)
      if (ix.branches.has(id)) {
        set({ ix, skipped })
        get().select(id, { history: false })
      } else {
        set({ link: 'missing' })
        window.history.replaceState(null, '', '/')
      }
    } catch {
      // Not knowing is not the same as missing: keep the address so it can be tried again.
      if (waiting()) set({ link: 'unchecked' })
    }
  }

  return {
  status: 'loading', ix: null, skipped: 0, online: typeof navigator === 'undefined' || navigator.onLine,
  filters: EMPTY_FILTERS, tab: 'discover', savedOnMap: true, selected: null, hovered: null, snap: 'half', dialog: null,
  heatmap: false, toast: null, link: null, user: null, geo: 'idle', origin: null, pendingBounds: null, camera: null,

  load: async () => {
    set({ status: 'loading' })
    try {
      const { dataset, skipped } = await loadDataset()
      const ix = indexDataset(dataset)
      const asked = new URLSearchParams(location.search).get('r')
      set({ status: 'ready', ix, skipped })
      if (asked && ix.branches.has(asked)) get().select(asked, { history: false })
      else {
        get().move({ kind: 'all' })
        get().checkAddress()
      }
    } catch {
      set({ status: 'error' })
    }
  },
  set: (patch) => set(patch),
  setFilters: (patch) => set((s) => ({ filters: { ...s.filters, ...patch } })),
  clearFilters: () => set((s) => ({ filters: { ...EMPTY_FILTERS, sort: s.filters.sort }, pendingBounds: null })),

  checkAddress: () => {
    const id = new URLSearchParams(location.search).get('r')
    if (id && get().ix && !get().ix?.branches.has(id)) void checkLink(id)
  },
  clearOrigin: () => set((s) => ({ origin: null, filters: { ...s.filters, radius: null, sort: 'recommended' } })),

  select: (id, { fly = true, history = true } = {}) => {
    const before = get().selected
    set((s) => ({ selected: id, ...(id && { link: null }), hovered: null, snap: id ? 'half' : s.snap === 'full' ? 'half' : s.snap }))
    if (history && before !== id) {
      const url = id ? `/?r=${encodeURIComponent(id)}` : '/'
      if (id && !before) window.history.pushState(null, '', url)
      else window.history.replaceState(null, '', url)
    }
    if (id && fly) get().move({ kind: 'branch', id })
  },
  move: (to) => set((s) => ({ camera: { n: (s.camera?.n ?? 0) + 1, to } })),
  goTo: (origin, at, zoom) => {
    set((s) => ({
      origin, selected: null, link: null, tab: 'discover', pendingBounds: null,
      filters: { ...s.filters, text: '', bounds: null, sort: 'distance' },
    }))
    if (new URLSearchParams(location.search).has('r')) window.history.replaceState(null, '', '/')
    get().move({ kind: 'point', at, zoom })
  },
  searchHere: () =>
    set((s) => ({ filters: { ...s.filters, bounds: s.pendingBounds, radius: null, text: '' }, pendingBounds: null, tab: 'discover' })),

  locate: () => {
    if (!('geolocation' in navigator)) {
      set({ geo: 'unavailable' })
      return
    }
    set({ geo: 'locating' })
    navigator.geolocation.getCurrentPosition(
      ({ coords }) => {
        const user = { lat: coords.latitude, lng: coords.longitude }
        if (inTokyo(user)) {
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
