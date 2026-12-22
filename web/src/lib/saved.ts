/** Saved places: record shapes plus export and import. Pure functions, no storage here. */
export interface SavedPlace {
  branchId: string
  /** Kept so an entry stays readable if the place later leaves the dataset. */
  name: string
  savedAt: string
  lists: string[]
  visited: boolean
  note: string
}
export interface SavedList { id: string; name: string; createdAt: string }
export interface SavedData { places: SavedPlace[]; lists: SavedList[] }

export const MAX_IMPORT_BYTES = 2 * 1024 * 1024
export const MAX_NOTE = 2000
export const MAX_LIST_NAME = 40
const MAX_ENTRIES = 5000

export type ImportProblem =
  | { code: 'json' } | { code: 'format' } | { code: 'version' } | { code: 'size' } | { code: 'entry'; index: number }

export class ImportError extends Error {
  constructor(readonly problem: ImportProblem) {
    super(problem.code)
  }
}

export function exportSaved(data: SavedData, now = new Date()): string {
  return JSON.stringify({ app: 'umamap', version: 1, exportedAt: now.toISOString(), lists: data.lists, places: data.places }, null, 2)
}

const isObj = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null && !Array.isArray(v)
const isText = (v: unknown, max: number): v is string => typeof v === 'string' && v.trim() !== '' && v.length <= max
const isDate = (v: unknown): v is string => typeof v === 'string' && !Number.isNaN(Date.parse(v))

export function parseImport(text: string): SavedData {
  if (new Blob([text]).size > MAX_IMPORT_BYTES) throw new ImportError({ code: 'size' })
  let raw: unknown
  try {
    raw = JSON.parse(text)
  } catch {
    throw new ImportError({ code: 'json' })
  }
  if (!isObj(raw) || raw.app !== 'umamap' || !Array.isArray(raw.places) || !Array.isArray(raw.lists)) {
    throw new ImportError({ code: 'format' })
  }
  if (raw.version !== 1) throw new ImportError({ code: 'version' })
  if (raw.places.length > MAX_ENTRIES || raw.lists.length > MAX_ENTRIES) throw new ImportError({ code: 'size' })

  const lists = raw.lists.map((l: unknown): SavedList => {
    if (!isObj(l) || !isText(l.id, 100) || !isText(l.name, MAX_LIST_NAME) || !isDate(l.createdAt)) throw new ImportError({ code: 'format' })
    return { id: l.id, name: l.name, createdAt: l.createdAt }
  })
  const known = new Set(lists.map((l) => l.id))
  const places = raw.places.map((p: unknown, i: number): SavedPlace => {
    if (
      !isObj(p) || !isText(p.branchId, 200) || !isText(p.name, 200) || !isDate(p.savedAt) || typeof p.visited !== 'boolean'
      || typeof p.note !== 'string' || p.note.length > MAX_NOTE || !Array.isArray(p.lists) || !p.lists.every((x) => typeof x === 'string')
    ) throw new ImportError({ code: 'entry', index: i + 1 })
    return {
      branchId: p.branchId, name: p.name, savedAt: p.savedAt, visited: p.visited, note: p.note,
      lists: [...new Set(p.lists as string[])].filter((id) => known.has(id)),
    }
  })
  return { places, lists }
}

/** Import adds to what is here. `shortened` counts notes that no longer fit once joined. */
export function mergeSaved(current: SavedData, incoming: SavedData): { merged: SavedData; shortened: number } {
  let shortened = 0
  const lists = [...current.lists]
  const remap = new Map<string, string>()
  for (const l of incoming.lists) {
    const same = lists.find((x) => x.name === l.name)
    if (same) remap.set(l.id, same.id)
    else {
      const id = lists.some((x) => x.id === l.id) ? crypto.randomUUID() : l.id
      remap.set(l.id, id)
      lists.push({ ...l, id })
    }
  }
  const places = new Map(current.places.map((p) => [p.branchId, p]))
  for (const p of incoming.places) {
    const inLists = p.lists.flatMap((id) => remap.get(id) ?? [])
    const mine = places.get(p.branchId)
    if (!mine) {
      places.set(p.branchId, { ...p, lists: inLists })
      continue
    }
    const extra = p.note.trim() !== '' && !mine.note.includes(p.note) ? p.note : ''
    const joined = extra ? [mine.note, extra].filter(Boolean).join('\n') : mine.note
    // Only what the file adds may be cut, never what was already here.
    const note = joined.slice(0, Math.max(MAX_NOTE, mine.note.length))
    if (note !== joined) shortened++
    places.set(p.branchId, {
      ...mine,
      visited: mine.visited || p.visited,
      lists: [...new Set([...mine.lists, ...inLists])],
      note,
    })
  }
  return { merged: { places: [...places.values()], lists }, shortened }
}
