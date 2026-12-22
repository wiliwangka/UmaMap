import { TOKYO_BOUNDS } from '../config'
import type { LatLng } from '../types'

/** Straight-line (great-circle) distance in metres. Never a walking distance. */
export function distanceM(a: LatLng, b: LatLng): number {
  const rad = Math.PI / 180
  const dLat = (b.lat - a.lat) * rad
  const dLng = (b.lng - a.lng) * rad
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(a.lat * rad) * Math.cos(b.lat * rad) * Math.sin(dLng / 2) ** 2
  return 2 * 6371008.8 * Math.asin(Math.min(1, Math.sqrt(h)))
}

export interface Bounds { south: number; north: number; west: number; east: number }

export const inBounds = (p: LatLng, b: Bounds) => p.lat >= b.south && p.lat <= b.north && p.lng >= b.west && p.lng <= b.east

export const inTokyo = (p: LatLng) => inBounds(p, TOKYO_BOUNDS)

/** Closed ring approximating a circle, for drawing the radius filter. */
export function circleRing(c: LatLng, radius: number, steps = 72): [number, number][] {
  const dLat = radius / 111320
  const dLng = dLat / Math.cos((c.lat * Math.PI) / 180)
  return Array.from({ length: steps + 1 }, (_, i) => {
    const t = ((i % steps) / steps) * 2 * Math.PI
    return [c.lng + dLng * Math.cos(t), c.lat + dLat * Math.sin(t)]
  })
}
