import type { Platform } from '../types'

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

/** Where the posts of each named platform live. The others are sites of all kinds. */
const PLATFORM_SITES: Partial<Record<Platform, string[]>> = {
  youtube: ['youtube.com', 'youtu.be'], instagram: ['instagram.com'], tiktok: ['tiktok.com'], facebook: ['facebook.com', 'fb.com', 'fb.watch'],
  threads: ['threads.com', 'threads.net'], xiaohongshu: ['xiaohongshu.com', 'xhslink.com'],
}
export function platformUrl(platform: Platform, value: unknown): string | null {
  const sites = PLATFORM_SITES[platform]
  return sites ? siteUrl(value, sites) : safeUrl(value)
}

export const hostName = (url: string) => new URL(url).hostname.replace(/^www\./, '')

const YT_ID = /^[A-Za-z0-9_-]{11}$/

export function youtubeId(url: string): string | null {
  const safe = safeUrl(url)
  if (!safe) return null
  const u = new URL(safe)
  const host = u.hostname.replace(/^(www|m)\./, '')
  let id: string | null = null
  if (host === 'youtu.be') id = u.pathname.slice(1).split('/')[0] ?? null
  else if (host === 'youtube.com') {
    id = u.pathname === '/watch' ? u.searchParams.get('v') : (/^\/(?:shorts|embed|live)\/([^/]+)/.exec(u.pathname)?.[1] ?? null)
  }
  return id && YT_ID.test(id) ? id : null
}

/** The same for every address of one post, whatever was added when it was shared. A short link cannot be matched. */
export function postKey(url: string): string {
  const yt = youtubeId(url)
  if (yt) return `youtube ${yt}`
  const u = new URL(url)
  const site = u.hostname.replace(/^(www|m)\./, '')
  const path = u.pathname.replace(/\/+$/, '')
  const id = site === 'tiktok.com' ? /\/(?:video|photo)\/(\d+)/.exec(path)?.[1] : site === 'instagram.com' ? /\/(?:p|reels?|tv)\/([\w-]+)/.exec(path)?.[1] : null
  return id ? `${site} ${id}` : site + path + u.search
}

export function postLink(url: string, seconds: number | null): string {
  if (seconds === null || !youtubeId(url)) return url
  const u = new URL(url)
  u.searchParams.set('t', String(Math.floor(seconds)))
  return u.href
}

/** Whether a post is surely a video. An Instagram /p/ link can also be a photo, so it does not count. */
export function isVideo(platform: Platform, url: string): boolean {
  const path = url.replace(/[?#].*/, '')
  if (platform === 'tiktok') return !path.includes('/photo/')
  return platform === 'youtube' || (platform === 'instagram' && /\/reels?\//.test(path))
}

export const VIDEO_SEARCH = {
  tiktok: 'https://www.tiktok.com/search?q=',
  instagram: 'https://www.instagram.com/explore/search/keyword/?q=',
  youtube: 'https://www.youtube.com/results?search_query=',
  facebook: 'https://www.facebook.com/search/videos/?q=',
} as const satisfies Partial<Record<Platform, string>>

/** The name with its branch, or with the area when the branch is unknown. Nothing is said twice. */
export function videoQuery(nameJa: string, branchJa: string | null, area: string | null): string {
  const extra = branchJa ?? area
  return extra && !nameJa.includes(extra) ? `${nameJa} ${extra}` : nameJa
}

export function videoSearchUrl(platform: keyof typeof VIDEO_SEARCH, query: string): string {
  // Half of a surrogate pair cannot be encoded and would throw.
  return VIDEO_SEARCH[platform] + encodeURIComponent(query.replace(/\p{Surrogate}/gu, ''))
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
