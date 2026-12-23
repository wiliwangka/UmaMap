import { distanceM } from '../lib/geo'
import { platformUrl, postKey, safeUrl, siteUrl } from '../lib/url'
import { CATEGORIES, KINDS, PLATFORMS, type AreaData, type AreaPlace, type AreaVideo, type Branch, type Category, type LatLng, type Post } from '../types'
import {
  arr, Bad, collect, DatasetError, date, dateOrNull, isObj, lat, lng, num, numOrNull, obj, oneOf, oneOfOrNull, str, strOrNull, type ValidationOptions,
} from './parse'

function parseVideo(v: unknown): AreaVideo {
  const o = obj(v)
  const platform = oneOf(o.platform, PLATFORMS)
  // The button names the platform, so it has to lead there.
  const url = platformUrl(platform, o.url)
  if (!url) throw new Bad('video url')
  return {
    platform, url, title: strOrNull(o.title), creator: strOrNull(o.creator), creatorUrl: platformUrl(platform, o.creatorUrl), checkedAt: date(o.checkedAt),
  }
}
function videoOrNothing(v: unknown): AreaVideo[] {
  try {
    return [parseVideo(v)]
  } catch (e) {
    if (e instanceof Bad) return []
    throw e
  }
}

/** Each video once, however its address is written, and none that has been seen before. */
const distinct = (videos: AreaVideo[], seen = new Set<string>()) => videos.filter((v) => {
  const key = postKey(v.url)
  return !seen.has(key) && seen.add(key)
})

function parsePlace(v: unknown, center: LatLng, sourceDate: string): AreaPlace {
  const p = obj(v)
  const at = { lat: lat(p.lat), lng: lng(p.lng) }
  const osm = strOrNull(p.openingHours)
  return {
    id: str(p.id), ...at,
    nameJa: str(p.nameJa), nameZh: strOrNull(p.nameZh), nameEn: strOrNull(p.nameEn), branchJa: strOrNull(p.branchJa),
    kind: oneOfOrNull(p.kind, KINDS), category: oneOfOrNull(p.category, CATEGORIES),
    distanceM: numOrNull(p.distanceM) ?? distanceM(center, at),
    address: strOrNull(p.address),
    openingHours: osm ? { osm, source: 'osm', checkedAt: sourceDate } : null,
    // Anyone can edit these in OpenStreetMap, and the page labels them with the site's name.
    website: safeUrl(p.website), instagram: siteUrl(p.instagram, ['instagram.com']), facebook: siteUrl(p.facebook, ['facebook.com', 'fb.com']),
    branchId: strOrNull(p.branchId),
    videos: distinct(arr(p.videos).flatMap(videoOrNothing)),
  }
}

export function validateArea(input: unknown, id: string, opts: ValidationOptions = {}): { data: AreaData; skipped: number } {
  if (!isObj(input)) throw new DatasetError('not an object')
  if (input.schemaVersion !== 1) throw new DatasetError('unsupported schema version')
  if (input.id !== id) throw new DatasetError('another area')
  try {
    const c = obj(input.center)
    const center = { lat: lat(c.lat), lng: lng(c.lng) }
    const radiusM = num(input.radiusM, 1, 50_000)
    const sourceDate = dateOrNull(input.sourceDate) ?? date(input.generatedAt)
    const { items, skipped } = collect(input.places, (v) => parsePlace(v, center, sourceDate), opts)
    if (items.length === 0) throw new DatasetError('no usable places')
    return { data: { id, center, radiusM, sourceDate, places: items }, skipped }
  } catch (e) {
    throw e instanceof Bad ? new DatasetError(e.message) : e
  }
}

export interface AreaIndex {
  data: AreaData
  skipped: number
  /** Nearest first, without the places that are already among the recommended ones. */
  places: ReadonlyMap<string, AreaPlace>
  /** Place id to the recommended branch that stands in for it. */
  twins: ReadonlyMap<string, string>
  categories: ReadonlySet<Category>
}

export function indexArea({ data, skipped }: { data: AreaData; skipped: number }, branches: ReadonlyMap<string, Branch>): AreaIndex {
  const places = new Map<string, AreaPlace>()
  const twins = new Map<string, string>()
  const near = [...data.places].sort((a, b) => a.distanceM - b.distanceM || a.nameJa.localeCompare(b.nameJa, 'ja'))
  for (const p of near) {
    if (p.branchId && branches.has(p.branchId)) twins.set(p.id, p.branchId)
    else places.set(p.id, p)
  }
  return { data, skipped, places, twins, categories: new Set([...places.values()].flatMap((p) => placeCategory(p) ?? [])) }
}

/** Videos from every area entry for this recommended place, each once and without those that are already its sources. */
export function extraVideos({ data }: AreaIndex, branch: Branch, posts: ReadonlyMap<string, Post>): AreaVideo[] {
  const seen = new Set(branch.mentions.flatMap((m) => posts.get(m.postId)?.url ?? []).map(postKey))
  return distinct(data.places.filter((p) => p.branchId === branch.id).flatMap((p) => p.videos), seen)
}

/** What a place counts as in the category filter. Two OpenStreetMap kinds mean the same as a category. */
export function placeCategory(p: Pick<AreaPlace, 'kind' | 'category'>): Category | null {
  return p.category ?? (p.kind === 'cafe' ? 'cafe' : p.kind === 'ice_cream' ? 'dessert' : null)
}

export async function loadArea(id: string) {
  const res = await fetch(`/data/areas/${id}.json`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return validateArea(await res.json(), id, { allowFixtures: import.meta.env.MODE === 'e2e' })
}
