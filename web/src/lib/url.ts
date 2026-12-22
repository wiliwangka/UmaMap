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

export function googleWalkUrl(lat: number, lng: number): string {
  return `https://www.google.com/maps/dir/?api=1&destination=${lat},${lng}&travelmode=walking`
}

export function appleWalkUrl(lat: number, lng: number): string {
  return `https://maps.apple.com/?daddr=${lat},${lng}&dirflg=w`
}

export function shareUrl(origin: string, branchId: string): string {
  return `${origin}/?r=${encodeURIComponent(branchId)}`
}
