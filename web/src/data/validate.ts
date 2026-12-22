import { safeUrl } from '../lib/url'
import {
  AUDIENCES, CATEGORIES, PAYMENTS, PLATFORMS, REASONS, RESERVATIONS,
  type Area, type Branch, type Creator, type Dataset, type Dish, type Payment, type Post, type Station,
} from '../types'

type Obj = Record<string, unknown>

export class DatasetError extends Error {}

/** Thrown inside an entry; the entry is skipped and the rest of the dataset still loads. */
class Bad extends Error {}

const isObj = (v: unknown): v is Obj => typeof v === 'object' && v !== null && !Array.isArray(v)

function str(v: unknown): string {
  if (typeof v !== 'string' || v.trim() === '') throw new Bad('expected text')
  return v
}
const strOrNull = (v: unknown) => (typeof v === 'string' && v.trim() !== '' ? v : null)
const boolOrNull = (v: unknown) => (typeof v === 'boolean' ? v : null)
function num(v: unknown, min = -Infinity, max = Infinity): number {
  if (typeof v !== 'number' || !Number.isFinite(v) || v < min || v > max) throw new Bad('expected number')
  return v
}
const numOrNull = (v: unknown, min = 0) => (typeof v === 'number' && Number.isFinite(v) && v >= min ? v : null)
function oneOf<T extends string>(v: unknown, allowed: readonly T[]): T {
  if (!allowed.includes(v as T)) throw new Bad('unexpected value')
  return v as T
}
const oneOfOrNull = <T extends string>(v: unknown, allowed: readonly T[]): T | null =>
  allowed.includes(v as T) ? (v as T) : null
function obj(v: unknown): Obj {
  if (!isObj(v)) throw new Bad('expected object')
  return v
}
const arr = (v: unknown): unknown[] => (Array.isArray(v) ? v : [])
function date(v: unknown): string {
  const s = str(v)
  if (Number.isNaN(Date.parse(s))) throw new Bad('expected date')
  return s
}
const dateOrNull = (v: unknown) => (typeof v === 'string' && !Number.isNaN(Date.parse(v)) ? v : null)
const lat = (v: unknown) => num(v, -90, 90)
const lng = (v: unknown) => num(v, -180, 180)

const parseArea = (v: unknown): Area => {
  const a = obj(v)
  const n = obj(a.names)
  return {
    id: str(a.id),
    names: { 'zh-Hant': str(n['zh-Hant']), en: str(n.en), ja: str(n.ja) },
    lat: lat(a.lat), lng: lng(a.lng), zoom: num(a.zoom, 0, 22),
  }
}
const parseStation = (v: unknown): Station => {
  const s = obj(v)
  return {
    id: str(s.id), nameJa: str(s.nameJa), nameEn: strOrNull(s.nameEn), nameZh: strOrNull(s.nameZh),
    lat: lat(s.lat), lng: lng(s.lng),
  }
}
const parseCreator = (v: unknown): Creator => {
  const c = obj(v)
  return {
    id: str(c.id), name: strOrNull(c.name) ?? '', platform: oneOf(c.platform, PLATFORMS), url: safeUrl(c.url),
    audience: oneOfOrNull(c.audience, AUDIENCES),
  }
}
const parsePost = (v: unknown): Post => {
  const p = obj(v)
  const url = safeUrl(p.url)
  if (!url) throw new Bad('post url')
  return {
    id: str(p.id), platform: oneOf(p.platform, PLATFORMS), url, title: strOrNull(p.title), creatorId: str(p.creatorId),
    language: strOrNull(p.language), publishedAt: dateOrNull(p.publishedAt), checkedAt: date(p.checkedAt),
    embeddable: p.embeddable === true,
  }
}
const parseDish = (v: unknown): Dish | null => {
  if (!isObj(v)) return null
  const d = { nameJa: strOrNull(v.nameJa), nameZh: strOrNull(v.nameZh), nameEn: strOrNull(v.nameEn) }
  return d.nameJa || d.nameZh || d.nameEn ? d : null
}

function parseBranch(v: unknown, posts: Set<string>, stations: Set<string>, areas: Set<string>): Branch {
  const b = obj(v)
  const mentions = arr(b.mentions)
    .filter(isObj)
    .filter((m) => typeof m.postId === 'string' && posts.has(m.postId))
    .map((m) => ({ postId: m.postId as string, timestampSeconds: numOrNull(m.timestampSeconds) }))
  if (mentions.length === 0) throw new Bad('no source')

  let price: Branch['price'] = null
  if (isObj(b.price)) {
    const min = numOrNull(b.price.minJpy)
    const max = numOrNull(b.price.maxJpy)
    if (min !== null && typeof b.price.postId === 'string') {
      price = { minJpy: min, maxJpy: max !== null && max >= min ? max : null, note: strOrNull(b.price.note), postId: b.price.postId }
    }
  }
  let openingHours: Branch['openingHours'] = null
  if (isObj(b.openingHours)) {
    const osm = strOrNull(b.openingHours.osm)
    const source = oneOfOrNull(b.openingHours.source, ['osm', 'post', 'official'] as const)
    const checkedAt = dateOrNull(b.openingHours.checkedAt)
    if (osm && source && checkedAt) openingHours = { osm, source, checkedAt }
  }
  let nearestStation: Branch['nearestStation'] = null
  if (isObj(b.nearestStation) && typeof b.nearestStation.stationId === 'string' && stations.has(b.nearestStation.stationId)) {
    const distanceM = numOrNull(b.nearestStation.distanceM)
    if (distanceM !== null) nearestStation = { stationId: b.nearestStation.stationId, distanceM }
  }
  const payment = Array.isArray(b.payment)
    ? b.payment.filter((p): p is Payment => PAYMENTS.includes(p as Payment))
    : null
  const ver = obj(b.verification)
  const rank = obj(b.ranking)

  return {
    id: str(b.id),
    restaurantId: str(b.restaurantId),
    nameJa: str(b.nameJa), nameZh: strOrNull(b.nameZh), nameEn: strOrNull(b.nameEn), branchJa: strOrNull(b.branchJa),
    // A category added after this build still shows, just without its own icon.
    category: oneOfOrNull(str(b.category), CATEGORIES) ?? 'other',
    secondaryCategories: arr(b.secondaryCategories).flatMap((c) => oneOfOrNull(c, CATEGORIES) ?? []),
    address: str(b.address), lat: lat(b.lat), lng: lng(b.lng),
    areaId: typeof b.areaId === 'string' && areas.has(b.areaId) ? b.areaId : null,
    nearestStation,
    dishes: arr(b.dishes).flatMap((d) => parseDish(d) ?? []),
    price, openingHours,
    lastOrder: strOrNull(b.lastOrder),
    walkIn: boolOrNull(b.walkIn),
    reservation: oneOfOrNull(b.reservation, RESERVATIONS),
    payment: payment && payment.length > 0 ? payment : null,
    soloFriendly: boolOrNull(b.soloFriendly), ticketMachine: boolOrNull(b.ticketMachine),
    website: safeUrl(b.website), reservationUrl: safeUrl(b.reservationUrl),
    mentions,
    verification: {
      status: oneOf(ver.status, ['two_sources', 'human_reviewed'] as const),
      checkedAt: date(ver.checkedAt), osmUrl: safeUrl(ver.osmUrl),
    },
    addedAt: date(b.addedAt),
    ranking: {
      score: num(rank.score, 0, 1),
      reasons: arr(rank.reasons).flatMap((r) => {
        if (!isObj(r)) return []
        const code = oneOfOrNull(r.code, REASONS)
        return code ? [{ code, value: numOrNull(r.value) }] : []
      }),
    },
  }
}

export interface ValidationOptions {
  /** Synthetic test entries are refused unless a test opts in. */
  allowFixtures?: boolean
}

export function validateDataset(input: unknown, opts: ValidationOptions = {}): { dataset: Dataset; skipped: number } {
  if (!isObj(input)) throw new DatasetError('not an object')
  if (input.schemaVersion !== 1) throw new DatasetError('unsupported schema version')
  if (!Array.isArray(input.branches)) throw new DatasetError('branches missing')

  let skipped = 0
  const collect = <T extends { id: string }>(list: unknown, parse: (v: unknown) => T): T[] => {
    const seen = new Set<string>()
    return arr(list).flatMap((v) => {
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
  }

  const areas = collect(input.areas, parseArea)
  const stations = collect(input.stations, parseStation)
  const creators = collect(input.creators, parseCreator)
  const creatorIds = new Set(creators.map((c) => c.id))
  const posts = collect(input.posts, (v) => {
    const p = parsePost(v)
    if (!creatorIds.has(p.creatorId)) throw new Bad('creator')
    return p
  })
  const postIds = new Set(posts.map((p) => p.id))
  const stationIds = new Set(stations.map((s) => s.id))
  const areaIds = new Set(areas.map((a) => a.id))
  const branches = collect(input.branches, (v) => parseBranch(v, postIds, stationIds, areaIds))

  return {
    dataset: {
      schemaVersion: 1,
      generatedAt: dateOrNull(input.generatedAt) ?? '',
      attributions: arr(input.attributions).filter(isObj).flatMap((a) => {
        const url = safeUrl(a.url)
        const name = strOrNull(a.name)
        return url && name ? [{ name, url, license: strOrNull(a.license) ?? '' }] : []
      }),
      areas, stations, creators, posts, branches,
    },
    skipped,
  }
}
