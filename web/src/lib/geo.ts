import { COVERED_M, OPENING_M, TOKYO_CENTER } from '../config'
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

/** What the map shows at first: Tokyo. A few places in other parts of Japan would leave the middle of the map empty. */
export function openingPlaces<T extends LatLng>(places: readonly T[]): readonly T[] {
  const around = places.filter((p) => distanceM(p, { lat: TOKYO_CENTER[1], lng: TOKYO_CENTER[0] }) <= OPENING_M)
  return around.length > 0 ? around : places
}

/** Grows by itself with the data: no list of cities to keep up to date. */
export const isCovered = (p: LatLng, places: readonly LatLng[]) => places.some((b) => distanceM(p, b) <= COVERED_M)

/**
 * Where to draw each pin. Places at one address (a station, a mall) have the same position and would hide each other,
 * so they stand in a small circle around it. Only for drawing: distances and directions use the real position.
 */
export function pinSpots(places: readonly (LatLng & { id: string })[], radius = 12): Map<string, LatLng> {
  const groups = new Map<string, (LatLng & { id: string })[]>()
  for (const p of places) {
    const key = `${p.lat.toFixed(5)},${p.lng.toFixed(5)}`
    const group = groups.get(key)
    if (group) group.push(p)
    else groups.set(key, [p])
  }
  const spots = new Map<string, LatLng>()
  for (const group of groups.values()) {
    for (const p of group) spots.set(p.id, { lat: p.lat, lng: p.lng })
    const [first, second] = group
    if (first && second) circleRing(first, radius, group.length).slice(0, -1).forEach(([lng, lat], i) => spots.set(group[i]?.id ?? '', { lat, lng }))
  }
  return spots
}

/** Closed ring approximating a circle, for drawing the radius filter. */
export function circleRing(c: LatLng, radius: number, steps = 72): [number, number][] {
  const dLat = radius / 111320
  const dLng = dLat / Math.cos((c.lat * Math.PI) / 180)
  return Array.from({ length: steps + 1 }, (_, i) => {
    const t = ((i % steps) / steps) * 2 * Math.PI
    return [c.lng + dLng * Math.cos(t), c.lat + dLat * Math.sin(t)]
  })
}
