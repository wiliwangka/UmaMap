import { MODE_THRESHOLDS, TRENDING_DAYS } from '../config'
import type { Indexed } from '../data'
import { placeCategory } from '../data/area'
import type { AreaPlace, Audience, Branch, Category, LatLng } from '../types'
import { distanceM, inBounds, type Bounds } from './geo'
import type { OpenState } from './hours'
import { matchesText } from './search'

export type Sort = 'recommended' | 'distance'
export const MODES = ['trending', 'hidden', 'walkIn', 'solo', 'minimalJapanese'] as const
export type Mode = (typeof MODES)[number]

export interface Filters {
  text: string
  categories: Category[]
  openNow: boolean
  audiences: Audience[]
  /** Of the reels, without the script: zh stands for every kind of Chinese. */
  languages: string[]
  budget: number | null
  radius: number | null
  bounds: Bounds | null
  modes: Mode[]
  sort: Sort
}

export const EMPTY_FILTERS: Filters = {
  text: '', categories: [], openNow: false, audiences: [], languages: [], budget: null, radius: null, bounds: null, modes: [], sort: 'recommended',
}

export interface Result { branch: Branch; distance: number | null }

export interface Outcome {
  results: Result[]
  /** Places that pass every other filter but were left out because the fact is unknown. */
  unknownHours: number
  unknownPrice: number
  unknownAudience: number
}

/** Creator recommendations stay dominant; being near only breaks near-ties. */
export function mixedScore(score: number, distance: number | null): number {
  return distance === null ? score : 0.65 * score + 0.35 * Math.exp(-distance / 1500)
}

function modeMatches(mode: Mode, b: Branch, ix: Indexed, now: number): boolean {
  switch (mode) {
    case 'walkIn': return b.walkIn === true
    case 'solo': return b.soloFriendly === true
    case 'trending': {
      const recent = new Set<string>()
      for (const m of b.mentions) {
        const p = ix.posts.get(m.postId)
        if (p?.publishedAt && now - Date.parse(p.publishedAt) <= TRENDING_DAYS * 86_400_000) recent.add(p.creatorId)
      }
      return recent.size >= 2
    }
    // The dataset carries no verified field for these yet, so nothing can qualify.
    case 'hidden':
    case 'minimalJapanese': return false
  }
}

/** A mode works only when enough branches have the fact and enough of them match. */
export function availableModes(ix: Indexed, now = Date.now()): Set<Mode> {
  const known: Record<Mode, (b: Branch) => boolean> = {
    walkIn: (b) => b.walkIn !== null,
    solo: (b) => b.soloFriendly !== null,
    trending: (b) => (ix.recommenders.get(b.id)?.newest ?? null) !== null,
    hidden: () => false,
    minimalJapanese: () => false,
  }
  return new Set(MODES.filter((mode) => {
    const pool = ix.data.branches.filter(known[mode])
    return pool.length >= MODE_THRESHOLDS.known
      && pool.filter((b) => modeMatches(mode, b, ix, now)).length >= MODE_THRESHOLDS.matching
  }))
}

export function applyFilters(
  ix: Indexed, f: Filters, centre: LatLng | null, open: ReadonlyMap<string, OpenState> | null, now = Date.now(),
): Outcome {
  let unknownHours = 0
  let unknownPrice = 0
  let unknownAudience = 0
  const results: Result[] = []
  const modes = f.modes.length > 0 ? availableModes(ix, now) : null

  for (const b of ix.data.branches) {
    if (f.categories.length > 0 && !f.categories.some((c) => c === b.category || b.secondaryCategories.includes(c))) continue
    const by = ix.recommenders.get(b.id)
    if (f.languages.length > 0 && !f.languages.some((l) => by?.languages.has(l))) continue
    const otherAudience = f.audiences.length > 0 && !f.audiences.some((a) => by?.audiences.has(a))
    // One recommender with no known audience is enough to leave the question open.
    const noAudience = otherAudience && (by?.creators.some((c) => c.audience === null) ?? false)
    if (otherAudience && !noAudience) continue
    if (f.modes.some((m) => modes?.has(m) && !modeMatches(m, b, ix, now))) continue
    if (f.bounds && !inBounds(b, f.bounds)) continue
    if (f.text && !matchesText(b, f.text)) continue
    const distance = centre ? distanceM(centre, b) : null
    if (f.radius !== null && distance !== null && distance > f.radius) continue

    const state = f.openNow ? (open?.get(b.id) ?? 'unknown') : 'open'
    if (state === 'closed') continue
    const overBudget = f.budget !== null && b.price !== null && b.price.minJpy > f.budget
    if (overBudget) continue
    const noPrice = f.budget !== null && b.price === null
    if (state === 'unknown') unknownHours++
    if (noPrice) unknownPrice++
    if (noAudience) unknownAudience++
    if (state === 'unknown' || noPrice || noAudience) continue
    results.push({ branch: b, distance })
  }

  const byName = (a: Result, b: Result) => a.branch.nameJa.localeCompare(b.branch.nameJa, 'ja')
  if (f.sort === 'distance' && centre) {
    results.sort((a, b) => (a.distance ?? 0) - (b.distance ?? 0) || byName(a, b))
  } else {
    results.sort((a, b) =>
      mixedScore(b.branch.ranking.score, b.distance) - mixedScore(a.branch.ranking.score, a.distance) || byName(a, b))
  }
  return { results, unknownHours, unknownPrice, unknownAudience }
}

export interface PlaceResult { place: AreaPlace; distance: number }
export interface AreaOutcome {
  results: PlaceResult[]
  /** Left out only because the fact is unknown, as in `Outcome`. */
  unknownHours: number
  unknownCategory: number
  /** Left out because budget, audience, reel language and discovery mode need facts that only recommendations carry. */
  unjudged: number
}

/** The same filters for places nobody recommended. Order is distance only: there is nothing to rank them by. */
export function filterPlaces(places: Iterable<AreaPlace>, f: Filters, centre: LatLng | null, open: ReadonlyMap<string, OpenState> | null): AreaOutcome {
  const out: AreaOutcome = { results: [], unknownHours: 0, unknownCategory: 0, unjudged: 0 }
  const needsCreators = f.budget !== null || f.audiences.length > 0 || f.languages.length > 0 || f.modes.length > 0
  for (const p of places) {
    const category = placeCategory(p)
    const noCategory = f.categories.length > 0 && category === null
    if (f.categories.length > 0 && category !== null && !f.categories.includes(category)) continue
    if (f.bounds && !inBounds(p, f.bounds)) continue
    if (f.text && !matchesText(p, f.text)) continue
    const distance = centre ? distanceM(centre, p) : p.distanceM
    if (f.radius !== null && centre && distance > f.radius) continue
    const state = f.openNow ? (open?.get(p.id) ?? 'unknown') : 'open'
    if (state === 'closed') continue
    if (needsCreators) out.unjudged++
    else {
      if (noCategory) out.unknownCategory++
      if (state === 'unknown') out.unknownHours++
    }
    if (needsCreators || noCategory || state === 'unknown') continue
    out.results.push({ place: p, distance })
  }
  if (centre) out.results.sort((a, b) => a.distance - b.distance)
  return out
}

export function activeFilterCount(f: Filters): number {
  return f.categories.length + f.audiences.length + f.languages.length + f.modes.length
    + Number(f.openNow) + Number(f.budget !== null) + Number(f.radius !== null) + Number(f.bounds !== null) + Number(f.text !== '')
}
