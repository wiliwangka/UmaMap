import { creatorUrl, safeUrl } from '../lib/url'
import {
  AUDIENCES, CATEGORIES, PAYMENTS, PLATFORMS, REASONS, RESERVATIONS,
  type Area, type Branch, type Creator, type Dataset, type Dish, type Payment, type Post, type Station,
} from '../types'
import {
  arr, Bad, boolOrNull, collect, DatasetError, date, dateOrNull, isCurrent, isObj, lat, lng, num, numOrNull, obj, oneOf, oneOfOrNull, reel, str, strOrNull,
  type ValidationOptions,
} from './parse'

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
  const platform = oneOf(c.platform, PLATFORMS)
  return {
    id: str(c.id), name: strOrNull(c.name) ?? '', platform, url: creatorUrl(platform, c.url),
    audience: oneOfOrNull(c.audience, AUDIENCES),
  }
}
const parsePost = (v: unknown): Post => {
  const p = obj(v)
  const link = reel(p)
  return {
    id: str(p.id), ...link, title: link.platform !== 'youtube' || isCurrent(date(p.checkedAt)) ? strOrNull(p.title) : null, creatorId: str(p.creatorId),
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

export function validateDataset(input: unknown, opts: ValidationOptions = {}): { dataset: Dataset; skipped: number } {
  if (!isObj(input)) throw new DatasetError('not an object')
  if (input.schemaVersion !== 1) throw new DatasetError('unsupported schema version')
  if (!Array.isArray(input.branches)) throw new DatasetError('branches missing')

  let skipped = 0
  const take = <T extends { id: string }>(list: unknown, parse: (v: unknown) => T): T[] => {
    const found = collect(list, parse, opts)
    skipped += found.skipped
    return found.items
  }

  const areas = take(input.areas, parseArea)
  const stations = take(input.stations, parseStation)
  const creators = take(input.creators, parseCreator)
  const creatorIds = new Set(creators.map((c) => c.id))
  const posts = take(input.posts, (v) => {
    const p = parsePost(v)
    if (!creatorIds.has(p.creatorId)) throw new Bad('creator')
    return p
  })
  const named = new Set(posts.filter((p) => isCurrent(p.checkedAt)).map((p) => p.creatorId))
  const postIds = new Set(posts.map((p) => p.id))
  const stationIds = new Set(stations.map((s) => s.id))
  const areaIds = new Set(areas.map((a) => a.id))
  const branches = take(input.branches, (v) => parseBranch(v, postIds, stationIds, areaIds))

  const popularity = dateOrNull(input.popularityCheckedAt)
  if (popularity && !isCurrent(popularity)) {
    // The numbers behind the order are too old to be used, so the newest come first.
    const day = new Map(posts.map((p) => [p.id, Date.parse(p.publishedAt ?? '1970-01-01')]))
    for (const b of branches) b.mentions.sort((x, y) => (day.get(y.postId) ?? 0) - (day.get(x.postId) ?? 0))
  }

  return {
    dataset: {
      schemaVersion: 1,
      generatedAt: dateOrNull(input.generatedAt) ?? '',
      popularityCheckedAt: popularity && isCurrent(popularity) ? popularity : null,
      attributions: arr(input.attributions).filter(isObj).flatMap((a) => {
        const url = safeUrl(a.url)
        const name = strOrNull(a.name)
        return url && name ? [{ name, url, license: strOrNull(a.license) ?? '' }] : []
      }),
      areas, stations, posts, branches,
      creators: creators.map((c) => (c.platform !== 'youtube' || named.has(c.id) ? c : { ...c, name: '' })),
    },
    skipped,
  }
}
