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
  /** False while storage is failing. Changes stay in memory and are stored when it recovers. */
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
const byAge = (lists: SavedList[]) => [...lists].sort((a, b) => a.createdAt.localeCompare(b.createdAt))
const byId = (places: SavedPlace[]) => Object.fromEntries(places.map((p) => [p.branchId, p]))

/** One change to storage. It must be safe to repeat, because a commit can be reported as failed. */
interface Operation { run: (tx: Tx) => Promise<unknown>; result?: unknown }

/**
 * State changes at once; storage follows. Changes wait in `operations` and run strictly in order,
 * each re-reading the stored record in its own transaction and changing only what was edited.
 * One that fails stays at the front and is repeated later, so nothing is lost and nothing is
 * deleted that the visitor did not delete.
 */
export const useSaved = create<SavedState>((set, get) => {
  let db: IDBPDatabase<Schema> | null = null
  let queue: Promise<unknown> = Promise.resolve()
  let loaded = false
  const operations: Operation[] = []
  const removed = new Map<string, SavedPlace>()

  const channel = typeof BroadcastChannel === 'undefined' ? null : new BroadcastChannel('umamap-saved')
  channel?.addEventListener('message', () => void sync())
  if (typeof document !== 'undefined') {
    // Phones drop the connection in the background, and frozen tabs miss messages.
    document.addEventListener('visibilitychange', () => {
      if (document.visibilityState === 'visible') void sync()
    })
  }

  const disconnect = () => {
    try {
      db?.close()
    } catch {
      // Already closed.
    }
    db = null
  }
  const connect = async () => {
    db ??= await openDB<Schema>('umamap', 1, {
      upgrade(d) {
        d.createObjectStore('places', { keyPath: 'branchId' })
        d.createObjectStore('lists', { keyPath: 'id' })
      },
      terminated: () => { db = null },
    })
    return db
  }
  const readAll = async (tx: Tx): Promise<SavedData> => {
    const [places, lists] = await Promise.all([tx.objectStore('places').getAll(), tx.objectStore('lists').getAll()])
    return { places, lists }
  }

  const attempt = async <R>(work: (tx: Tx) => Promise<R>): Promise<R> => {
    const tx = (await connect()).transaction(['places', 'lists'], 'readwrite')
    tx.done.catch(() => undefined)
    try {
      const result = await work(tx)
      await tx.done
      return result
    } catch (e) {
      try {
        tx.abort()
      } catch {
        // The transaction had already ended.
      }
      throw e
    }
  }
  /** A connection can die unnoticed, so one failure gets a fresh connection and a second try. */
  const withRetry = async <R>(work: (tx: Tx) => Promise<R>): Promise<R> => {
    try {
      return await attempt(work)
    } catch {
      disconnect()
      return attempt(work)
    }
  }

  /** Shows what is stored, plus anything saved here before the first read finished. */
  const firstLoad = async () => {
    const stored = await withRetry(readAll)
    loaded = true
    set((s) => {
      const places = byId(stored.places)
      for (const p of Object.values(s.places)) {
        const old = places[p.branchId]
        places[p.branchId] = old
          ? { ...old, visited: old.visited || p.visited, note: p.note || old.note, lists: [...new Set([...old.lists, ...p.lists])] }
          : p
      }
      const known = new Set(stored.lists.map((l) => l.id))
      return { places, lists: byAge([...stored.lists, ...s.lists.filter((l) => !known.has(l.id))]) }
    })
  }

  /** Runs waiting operations. Stops at the first failure and leaves the rest for next time. */
  const drain = async () => {
    let changed = false
    try {
      if (!loaded) await firstLoad()
      for (let next = operations[0]; next; next = operations[0]) {
        next.result = await withRetry(next.run)
        operations.shift()
        changed = true
      }
      const stored = await withRetry(readAll)
      // A change made during that read is on screen but not in `stored`; its own turn follows.
      if (operations.length === 0) set({ persistent: true, places: byId(stored.places), lists: byAge(stored.lists) })
    } catch {
      disconnect()
      set({ persistent: false })
    }
    if (changed) channel?.postMessage('changed')
  }
  const sync = () => {
    const turn = queue.then(drain)
    queue = turn
    return turn
  }
  /** Resolves after one attempt; `result` stays undefined if the operation still waits. */
  const enqueue = async <R>(run: (tx: Tx) => Promise<R>): Promise<R | undefined> => {
    const operation: Operation = { run }
    operations.push(operation)
    await sync()
    return operation.result as R | undefined
  }
  const write = (run: (tx: Tx) => Promise<unknown>) => void enqueue(run)

  const show = (place: SavedPlace) => set((s) => ({ places: { ...s.places, [place.branchId]: place } }))
  const edit = (branchId: string, change: (p: SavedPlace) => SavedPlace, listId?: string) => {
    const local = get().places[branchId]
    if (!local) return
    show(change(local))
    write(async (tx) => {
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
    init: sync,
    settled: async () => {
      await queue
    },
    save: (branchId, name) => {
      const place = { branchId, name, savedAt: new Date().toISOString(), lists: [], visited: false, note: '' }
      if (!get().places[branchId]) show(place)
      write(async (tx) => {
        const places = tx.objectStore('places')
        if (!(await places.get(branchId))) await places.put(place)
      })
    },
    remove: (branchId) => {
      const { [branchId]: gone, ...places } = get().places
      if (!gone) return null
      set({ places })
      removed.set(branchId, gone)
      write(async (tx) => {
        const store = tx.objectStore('places')
        const last = await store.get(branchId)
        if (last) removed.set(branchId, last)
        await store.delete(branchId)
      })
      return gone
    },
    restore: (place) => {
      show(place)
      write(async (tx) => {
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
      write((tx) => tx.objectStore('lists').put(list))
      return list
    },
    deleteList: (id) => {
      set((s) => ({
        lists: s.lists.filter((l) => l.id !== id),
        places: byId(Object.values(s.places).map((p) => (p.lists.includes(id) ? inList(p, id, false) : p))),
      }))
      write(async (tx) => {
        await tx.objectStore('lists').delete(id)
        const places = tx.objectStore('places')
        for (const p of await places.getAll()) if (p.lists.includes(id)) await places.put(inList(p, id, false))
      })
    },
    importText: async (text) => {
      const incoming = parseImport(text)
      const count = incoming.places.length
      const wanted = new Set(incoming.places.map((p) => p.branchId))
      const before = { places: Object.values(get().places), lists: get().lists }
      const shown = mergeSaved(before, incoming)
      set({ places: byId(shown.merged.places), lists: shown.merged.lists })
      const shortened = await enqueue(async (tx) => {
        const places = tx.objectStore('places')
        const lists = tx.objectStore('lists')
        const current = await readAll(tx)
        const had = new Set(current.lists.map((l) => l.id))
        const { merged, shortened } = mergeSaved(current, incoming)
        for (const l of merged.lists) if (!had.has(l.id)) await lists.put(l)
        for (const p of merged.places) if (wanted.has(p.branchId)) await places.put(p)
        return shortened
      })
      return { count, shortened: shortened ?? shown.shortened }
    },
  }
})
