import { openDB, type DBSchema, type IDBPDatabase, type IDBPTransaction } from 'idb'
import { create } from 'zustand'
import { mergeSaved, parseImport, type SavedData, type SavedList, type SavedPlace } from '../lib/saved'

interface Schema extends DBSchema {
  places: { key: string; value: SavedPlace }
  lists: { key: string; value: SavedList }
}
type Tx = IDBPTransaction<Schema, ['places', 'lists'], 'readwrite'>

export interface ImportResult { count: number; shortened: number }

interface SavedState {
  places: Record<string, SavedPlace>
  lists: SavedList[]
  /** False after any storage error; from then on the session continues in memory only. */
  persistent: boolean
  init: () => Promise<void>
  /** Resolves when every write so far has finished. */
  settled: () => Promise<void>
  save: (branchId: string, name: string) => void
  remove: (branchId: string) => SavedPlace | null
  restore: (place: SavedPlace) => void
  update: (branchId: string, patch: Partial<Pick<SavedPlace, 'visited' | 'note'>>) => void
  setInList: (branchId: string, listId: string, on: boolean) => void
  addList: (name: string) => SavedList | null
  deleteList: (id: string) => void
  importText: (text: string) => Promise<ImportResult>
}

const inList = (p: SavedPlace, id: string, on: boolean): SavedPlace =>
  ({ ...p, lists: on ? [...new Set([...p.lists, id])] : p.lists.filter((x) => x !== id) })
const byId = (places: SavedPlace[]) => Object.fromEntries(places.map((p) => [p.branchId, p]))

/**
 * State changes at once; storage follows in one queue. Each write re-reads the stored record in
 * the same transaction and changes only what was edited, so another tab's work is never undone.
 */
export const useSaved = create<SavedState>((set, get) => {
  let db: IDBPDatabase<Schema> | null = null
  let opening: Promise<void> | null = null
  let queue: Promise<unknown> = Promise.resolve()
  let pending = 0
  const removed = new Map<string, SavedPlace>()

  const channel = typeof BroadcastChannel === 'undefined' ? null : new BroadcastChannel('umamap-saved')
  channel?.addEventListener('message', () => void refresh())

  /** Adopts what is stored, unless local changes are still on their way there. */
  async function refresh() {
    if (!db || !get().persistent || pending > 0) return
    try {
      const [places, lists] = await Promise.all([db.getAll('places'), db.getAll('lists')])
      if (pending > 0 || !get().persistent) return
      set({ places: byId(places), lists: lists.sort((a, b) => a.createdAt.localeCompare(b.createdAt)) })
    } catch {
      set({ persistent: false })
    }
  }

  const open = () => {
    opening ??= (async () => {
      try {
        db = await openDB<Schema>('umamap', 1, {
          upgrade(d) {
            d.createObjectStore('places', { keyPath: 'branchId' })
            d.createObjectStore('lists', { keyPath: 'id' })
          },
        })
      } catch {
        set({ persistent: false })
      }
    })()
    return opening
  }

  /** Returns undefined when storage is not available. */
  const write = <R>(work: (tx: Tx) => Promise<R>): Promise<R | undefined> => {
    pending++
    const job = queue.then(async () => {
      await open()
      let result: R | undefined
      if (db && get().persistent) {
        try {
          const tx = db.transaction(['places', 'lists'], 'readwrite')
          tx.done.catch(() => undefined)
          try {
            result = await work(tx)
          } catch (e) {
            tx.abort()
            throw e
          }
          await tx.done
          channel?.postMessage('changed')
        } catch {
          result = undefined
          set({ persistent: false })
        }
      }
      pending--
      await refresh()
      return result
    })
    queue = job
    return job
  }

  const show = (place: SavedPlace) => set((s) => ({ places: { ...s.places, [place.branchId]: place } }))
  const edit = (branchId: string, change: (p: SavedPlace) => SavedPlace, listId?: string) => {
    const local = get().places[branchId]
    if (!local) return
    show(change(local))
    void write(async (tx) => {
      if (listId && !(await tx.objectStore('lists').get(listId))) return
      const places = tx.objectStore('places')
      // If another tab removed the place meanwhile, an edit here still counts as wanting it.
      await places.put(change((await places.get(branchId)) ?? local))
    })
  }

  return {
    places: {},
    lists: [],
    persistent: true,
    init: async () => {
      await open()
      await queue
      await refresh()
    },
    settled: async () => {
      await queue
    },
    save: (branchId, name) => {
      const place = { branchId, name, savedAt: new Date().toISOString(), lists: [], visited: false, note: '' }
      if (!get().places[branchId]) show(place)
      void write(async (tx) => {
        const places = tx.objectStore('places')
        if (!(await places.get(branchId))) await places.put(place)
      })
    },
    remove: (branchId) => {
      const { [branchId]: gone, ...places } = get().places
      if (!gone) return null
      set({ places })
      removed.set(branchId, gone)
      void write(async (tx) => {
        const store = tx.objectStore('places')
        removed.set(branchId, (await store.get(branchId)) ?? gone)
        await store.delete(branchId)
      })
      return gone
    },
    restore: (place) => {
      show(place)
      void write(async (tx) => {
        const places = tx.objectStore('places')
        if (!(await places.get(place.branchId))) await places.put(removed.get(place.branchId) ?? place)
      })
    },
    update: (branchId, patch) => edit(branchId, (p) => ({ ...p, ...patch })),
    setInList: (branchId, listId, on) => edit(branchId, (p) => inList(p, listId, on), on ? listId : undefined),
    addList: (raw) => {
      const name = raw.trim()
      if (!name || get().lists.some((l) => l.name === name)) return null
      const list = { id: crypto.randomUUID(), name, createdAt: new Date().toISOString() }
      set((s) => ({ lists: [...s.lists, list] }))
      void write((tx) => tx.objectStore('lists').put(list))
      return list
    },
    deleteList: (id) => {
      set((s) => ({
        lists: s.lists.filter((l) => l.id !== id),
        places: byId(Object.values(s.places).map((p) => (p.lists.includes(id) ? inList(p, id, false) : p))),
      }))
      void write(async (tx) => {
        await tx.objectStore('lists').delete(id)
        const places = tx.objectStore('places')
        for (const p of await places.getAll()) if (p.lists.includes(id)) await places.put(inList(p, id, false))
      })
    },
    importText: async (text) => {
      const incoming = parseImport(text)
      const count = incoming.places.length
      const wanted = new Set(incoming.places.map((p) => p.branchId))
      const stored = await write(async (tx) => {
        const places = tx.objectStore('places')
        const lists = tx.objectStore('lists')
        const current: SavedData = { places: await places.getAll(), lists: await lists.getAll() }
        const had = new Set(current.lists.map((l) => l.id))
        const { merged, shortened } = mergeSaved(current, incoming)
        for (const l of merged.lists) if (!had.has(l.id)) await lists.put(l)
        for (const p of merged.places) if (wanted.has(p.branchId)) await places.put(p)
        return { count, shortened }
      })
      if (stored) return stored
      const { merged, shortened } = mergeSaved({ places: Object.values(get().places), lists: get().lists }, incoming)
      set({ places: byId(merged.places), lists: merged.lists })
      return { count, shortened }
    },
  }
})
