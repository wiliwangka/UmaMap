import type { Platform, ReelPlatform } from '../types'

/** Dataset URLs are untrusted input: only http(s) survives. */
export function safeUrl(value: unknown): string | null {
  if (typeof value !== 'string') return null
  try {
    const url = new URL(value)
    return url.protocol === 'https:' || url.protocol === 'http:' ? url.href : null
  } catch {
    return null
  }
}

/** A link that is labelled with a site's name has to lead to that site. */
export function siteUrl(value: unknown, sites: string[]): string | null {
  const url = safeUrl(value)
  const host = url && new URL(url).hostname
  return host && sites.some((s) => host === s || host.endsWith(`.${s}`)) ? url : null
}

const CREATOR_SITES: Partial<Record<Platform, string[]>> = {
  youtube: ['youtube.com'], instagram: ['instagram.com'], tiktok: ['tiktok.com'], facebook: ['facebook.com', 'fb.com'],
}
/** A creator's page on their platform. Null when the link leads anywhere else. */
export const creatorUrl = (platform: Platform, value: unknown) => siteUrl(value, CREATOR_SITES[platform] ?? [])

/** The rules of `pipeline/src/umamap/reels.py`: site, path, and the one form in which the link is used, without tracking codes. */
const REELS: [ReelPlatform, RegExp, (id: string) => string][] = [
  ['tiktok', /^\/(@[\w.-]+\/video\/\d+)\/?$/, (id) => `https://www.tiktok.com/${id.toLowerCase()}`],
  ['youtube', /^\/(shorts\/[\w-]{11})\/?$/, (id) => `https://www.youtube.com/${id}`],
  ['instagram', /^\/reels?\/([\w-]+)\/?$/, (id) => `https://www.instagram.com/reel/${id}/`],
  // /share/reel/ is a short link: its code is not the one of the reel.
  ['instagram', /^\/(?!share\/)[\w.]+\/reel\/([\w-]+)\/?$/, (id) => `https://www.instagram.com/reel/${id}/`],
  ['facebook', /^\/(reel\/\d+)\/?$/, (id) => `https://www.facebook.com/${id}`],
  ['facebook', /^\/(share\/r\/[\w-]+)\/?$/, (id) => `https://www.facebook.com/${id}/`],
]

/**
 * The platform and the link of a reel. Null for everything else: long videos, photos, profiles, other sites,
 * and short links, because those do not say where they lead.
 */
export function reelLink(value: unknown): { platform: ReelPlatform; url: string } | null {
  const safe = safeUrl(value)
  if (!safe) return null
  const { host, username, password, pathname } = new URL(safe)
  if (username || password) return null
  const site = host.replace(/^www\./, '').replace(/^m\./, '')
  for (const [platform, path, link] of REELS) {
    const id = site === `${platform}.com` ? path.exec(pathname)?.[1] : undefined
    if (id) return { platform, url: link(id) }
  }
  return null
}

/** The same for every link to one reel. A TikTok link also works with an older name of its creator. */
export const reelKey = (url: string) => url.replace(/\/@[^/]+/, '')

export const hostName = (url: string) => new URL(url).hostname.replace(/^www\./, '')

export const VIDEO_SEARCH = {
  tiktok: 'https://www.tiktok.com/search?q=',
  instagram: 'https://www.instagram.com/explore/search/keyword/?q=',
  youtube: 'https://www.youtube.com/results?search_query=',
  facebook: 'https://www.facebook.com/search/videos/?q=',
} as const satisfies Record<ReelPlatform, string>

/** The name with its branch, or with the area when the branch is unknown. Nothing is said twice. */
export function videoQuery(nameJa: string, branchJa: string | null, area: string | null): string {
  const extra = branchJa ?? area
  return extra && !nameJa.includes(extra) ? `${nameJa} ${extra}` : nameJa
}

export function videoSearchUrl(platform: keyof typeof VIDEO_SEARCH, query: string): string {
  // YouTube is mostly long videos. The word brings its reels up.
  const words = platform === 'youtube' ? `${query} shorts` : query
  // Half of a surrogate pair cannot be encoded and would throw.
  return VIDEO_SEARCH[platform] + encodeURIComponent(words.replace(/\p{Surrogate}/gu, ''))
}

/** The place's own page on OpenStreetMap, from an id such as `osm-n123`. */
export function osmUrl(id: string): string | null {
  const [, type, n] = /^osm-([nwr])(\d+)$/.exec(id) ?? []
  return type && n ? `https://www.openstreetmap.org/${{ n: 'node', w: 'way', r: 'relation' }[type as 'n' | 'w' | 'r']}/${n}` : null
}

export function googleWalkUrl(lat: number, lng: number): string {
  return `https://www.google.com/maps/dir/?api=1&destination=${lat},${lng}&travelmode=walking`
}

export function appleWalkUrl(lat: number, lng: number): string {
  return `https://maps.apple.com/?daddr=${lat},${lng}&dirflg=w`
}

export function shareUrl(origin: string, branchId: string): string {
  return `${origin}/?r=${encodeURIComponent(branchId)}`
}
