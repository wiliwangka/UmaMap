import { reelLink } from '../lib/url'

export type Obj = Record<string, unknown>

export class DatasetError extends Error {}

/** Thrown inside an entry; the entry is skipped and the rest of the dataset still loads. */
export class Bad extends Error {}

export const isObj = (v: unknown): v is Obj => typeof v === 'object' && v !== null && !Array.isArray(v)

export function str(v: unknown): string {
  if (typeof v !== 'string' || v.trim() === '') throw new Bad('expected text')
  return v
}
export const strOrNull = (v: unknown) => (typeof v === 'string' && v.trim() !== '' ? v : null)
export const boolOrNull = (v: unknown) => (typeof v === 'boolean' ? v : null)
export function num(v: unknown, min = -Infinity, max = Infinity): number {
  if (typeof v !== 'number' || !Number.isFinite(v) || v < min || v > max) throw new Bad('expected number')
  return v
}
export const numOrNull = (v: unknown, min = 0) => (typeof v === 'number' && Number.isFinite(v) && v >= min ? v : null)
export function oneOf<T extends string>(v: unknown, allowed: readonly T[]): T {
  if (!allowed.includes(v as T)) throw new Bad('unexpected value')
  return v as T
}
export const oneOfOrNull = <T extends string>(v: unknown, allowed: readonly T[]): T | null =>
  allowed.includes(v as T) ? (v as T) : null
export function obj(v: unknown): Obj {
  if (!isObj(v)) throw new Bad('expected object')
  return v
}
export const arr = (v: unknown): unknown[] => (Array.isArray(v) ? v : [])
export function date(v: unknown): string {
  const s = str(v)
  if (Number.isNaN(Date.parse(s))) throw new Bad('expected date')
  return s
}
export const dateOrNull = (v: unknown) => (typeof v === 'string' && !Number.isNaN(Date.parse(v)) ? v : null)
export const lat = (v: unknown) => num(v, -90, 90)
export const lng = (v: unknown) => num(v, -180, 180)

const KEEP_MS = 30 * 86_400_000
/** YouTube lets us show its titles, names and numbers for 30 days. An old copy of the data can be opened later than that. */
export const isCurrent = (checkedAt: string) => Date.now() - Date.parse(checkedAt) < KEEP_MS

/** The reel an entry links to. Links sent in by visitors say "user"; every other entry has to name the platform of its link. */
export function reel(o: Obj) {
  const found = reelLink(o.url)
  if (!found || (o.platform !== found.platform && o.platform !== 'user')) throw new Bad('not a reel')
  return found
}

export interface ValidationOptions {
  /** Synthetic test entries are refused unless a test opts in. */
  allowFixtures?: boolean
}

/** Parses every entry on its own, so a bad one is dropped without failing the rest. */
export function collect<T extends { id: string }>(list: unknown, parse: (v: unknown) => T, opts: ValidationOptions): { items: T[]; skipped: number } {
  const seen = new Set<string>()
  let skipped = 0
  const items = arr(list).flatMap((v) => {
    try {
      const item = parse(v)
      if (seen.has(item.id) || (!opts.allowFixtures && item.id.startsWith('fixture-'))) throw new Bad('id')
      seen.add(item.id)
      return [item]
    } catch (e) {
      if (!(e instanceof Bad)) throw e
      skipped++
      return []
    }
  })
  return { items, skipped }
}
