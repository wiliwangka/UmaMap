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

export function embedUrl(url: string, seconds: number | null): string | null {
  const id = youtubeId(url)
  if (!id) return null
  const start = seconds ? `&start=${Math.floor(seconds)}` : ''
  return `https://www.youtube-nocookie.com/embed/${id}?autoplay=1&playsinline=1&rel=0${start}`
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
