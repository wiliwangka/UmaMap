/** Public dataset contract, copied from ARCHITECTURE.md. */
export const LANGS = ['zh-Hant', 'en', 'ja'] as const
export type Lang = (typeof LANGS)[number]

export const CATEGORIES = [
  'ramen', 'sushi', 'yakiniku', 'wagyu', 'tonkatsu', 'gyukatsu', 'hamburg_steak', 'curry', 'udon', 'soba', 'tempura', 'unagi',
  'yakitori', 'izakaya', 'kaisendon', 'gyoza', 'chinese', 'italian', 'western', 'matcha', 'dessert', 'cafe', 'bakery',
  'street_food', 'other',
] as const
export type Category = (typeof CATEGORIES)[number]

export const PLATFORMS = [
  'youtube', 'instagram', 'tiktok', 'xiaohongshu', 'facebook', 'threads', 'blog', 'official', 'user',
] as const
export type Platform = (typeof PLATFORMS)[number]
/** Where a reel can be. The platform of a post is read from its link, never from what the data says. */
export type ReelPlatform = Extract<Platform, 'tiktok' | 'instagram' | 'youtube' | 'facebook'>

export const AUDIENCES = ['taiwan', 'hongkong', 'japan', 'international'] as const
export type Audience = (typeof AUDIENCES)[number]

export const RESERVATIONS = ['required', 'recommended', 'accepted', 'not_accepted'] as const
export type Reservation = (typeof RESERVATIONS)[number]

export const PAYMENTS = ['cash_only', 'cash', 'card', 'ic', 'qr'] as const
export type Payment = (typeof PAYMENTS)[number]

export const REASONS = ['creators', 'platforms', 'recent', 'verified', 'single_source'] as const
export type ReasonCode = (typeof REASONS)[number]

export interface Area { id: string; names: Record<Lang, string>; lat: number; lng: number; zoom: number }
export interface Station {
  id: string; nameJa: string; nameEn: string | null; nameZh: string | null; lat: number; lng: number
}
export interface Creator {
  /** Empty when the platform's metadata could not be refreshed. */
  id: string; name: string; platform: Platform; url: string | null; audience: Audience | null
}
export interface Post {
  id: string; platform: ReelPlatform; url: string; title: string | null; creatorId: string
  language: string | null; publishedAt: string | null; checkedAt: string; embeddable: boolean
}
export interface Dish { nameJa: string | null; nameZh: string | null; nameEn: string | null }

export interface Branch {
  id: string
  restaurantId: string
  nameJa: string; nameZh: string | null; nameEn: string | null
  branchJa: string | null
  category: Category; secondaryCategories: Category[]
  address: string; lat: number; lng: number
  areaId: string | null
  nearestStation: { stationId: string; distanceM: number } | null
  dishes: Dish[]
  price: { minJpy: number; maxJpy: number | null; note: string | null; postId: string } | null
  openingHours: { osm: string; source: 'osm' | 'post' | 'official'; checkedAt: string } | null
  lastOrder: string | null
  walkIn: boolean | null
  reservation: Reservation | null
  payment: Payment[] | null
  soloFriendly: boolean | null
  ticketMachine: boolean | null
  website: string | null
  reservationUrl: string | null
  mentions: { postId: string; timestampSeconds: number | null }[]
  verification: { status: 'two_sources' | 'human_reviewed'; checkedAt: string; osmUrl: string | null }
  addedAt: string
  ranking: { score: number; reasons: { code: ReasonCode; value: number | null }[] }
}

export interface Dataset {
  schemaVersion: 1
  generatedAt: string
  /** Set while the reels of a place are in order of popularity. Without it, the newest come first. */
  popularityCheckedAt: string | null
  attributions: { name: string; url: string; license: string }[]
  areas: Area[]
  stations: Station[]
  creators: Creator[]
  posts: Post[]
  branches: Branch[]
}

/** `areas/{id}.json`: every food place in an area, from OpenStreetMap, whether or not a creator recommended it. */
export const KINDS = ['restaurant', 'cafe', 'fast_food', 'pub', 'bar', 'ice_cream', 'food_court'] as const
export type Kind = (typeof KINDS)[number]

export interface AreaVideo {
  platform: ReelPlatform; url: string; title: string | null; creator: string | null; creatorUrl: string | null; checkedAt: string
}
export interface AreaPlace {
  id: string
  nameJa: string; nameZh: string | null; nameEn: string | null
  branchJa: string | null
  kind: Kind | null; category: Category | null
  lat: number; lng: number
  /** From the middle of the area. */
  distanceM: number
  address: string | null
  openingHours: Branch['openingHours']
  website: string | null; instagram: string | null; facebook: string | null
  /** The same place in `umamap.json`, when a creator recommended it. */
  branchId: string | null
  videos: AreaVideo[]
}
export interface AreaData {
  id: string
  center: LatLng; radiusM: number
  /** Date of the OpenStreetMap data. */
  sourceDate: string
  places: AreaPlace[]
}

export interface LatLng { lat: number; lng: number }
