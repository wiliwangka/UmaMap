import type { Branch } from '../types'

export type OpenState = 'open' | 'closed' | 'unknown'
export interface Interval { from: Date; to: Date }
export interface DayHours { date: Date; intervals: Interval[] }
export interface HoursInfo { state: OpenState; nextChange: Date | null; week: DayHours[] }

type Module = typeof import('opening_hours')
let pending: Promise<Module> | null = null

/** The parser is about 150 kB gzipped, so it is fetched only when hours are needed. */
export function loadHours(): Promise<Module> {
  pending ??= import('opening_hours').catch((e: unknown) => {
    pending = null
    throw e
  })
  return pending
}

/**
 * The library reads a Date's local fields. This returns a Date whose local fields show Tokyo
 * wall-clock time, so results do not depend on the visitor's own time zone.
 */
export function tokyoWallClock(now: Date): Date {
  const parts = Object.fromEntries(
    new Intl.DateTimeFormat('en-US', {
      timeZone: 'Asia/Tokyo', hourCycle: 'h23',
      year: 'numeric', month: 'numeric', day: 'numeric', hour: 'numeric', minute: 'numeric',
    }).formatToParts(now).map((p) => [p.type, Number(p.value)]),
  )
  return new Date(parts.year ?? 0, (parts.month ?? 1) - 1, parts.day ?? 1, parts.hour ?? 0, parts.minute ?? 0)
}

const JP = { lat: '35.68', lon: '139.74', address: { country_code: 'jp', state: '東京都' } }

function parse(mod: Module, osm: string) {
  try {
    return new mod.default(osm, JP)
  } catch {
    return null
  }
}

export function openState(mod: Module, osm: string | undefined, now: Date): OpenState {
  const oh = osm ? parse(mod, osm) : null
  if (!oh) return 'unknown'
  const at = tokyoWallClock(now)
  if (oh.getUnknown(at)) return 'unknown'
  return oh.getState(at) ? 'open' : 'closed'
}

export function openStates(mod: Module, places: Pick<Branch, 'id' | 'openingHours'>[], now: Date): Map<string, OpenState> {
  return new Map(places.map((b) => [b.id, openState(mod, b.openingHours?.osm, now)]))
}

const HOUR = 3_600_000
const nextMidnight = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + 1)

/**
 * 18:00-02:00 belongs to the day it starts. Anything lasting a full day, or running past the
 * next noon, is cut at midnight so that every day it covers shows its own hours.
 */
function splitByDay({ from, to }: Interval): Interval[] {
  const midnight = nextMidnight(from)
  if (to <= midnight) return [{ from, to }]
  if (to.getTime() - from.getTime() < 24 * HOUR && to.getTime() <= midnight.getTime() + 12 * HOUR) return [{ from, to }]
  return [{ from, to: midnight }, ...splitByDay({ from: midnight, to })]
}

const two = (n: number) => String(n).padStart(2, '0')
export const clock = (d: Date) => `${two(d.getHours())}:${two(d.getMinutes())}`
/** Midnight at the end of a day is written 24:00, as Japanese shop signs do. */
export const closingClock = (d: Date) => (clock(d) === '00:00' ? '24:00' : clock(d))

export function hoursInfo(mod: Module, osm: string, now: Date): HoursInfo | null {
  const oh = parse(mod, osm)
  if (!oh) return null
  const at = tokyoWallClock(now)
  const next = oh.getNextChange(at) ?? null
  const day = (i: number) => new Date(at.getFullYear(), at.getMonth(), at.getDate() + i)
  const spans: Interval[] = []
  for (const [from, to, unknown] of oh.getOpenIntervals(day(-1), day(9))) {
    if (unknown) continue
    const last = spans.at(-1)
    if (last && last.to.getTime() === from.getTime()) last.to = to
    else spans.push({ from, to })
  }
  const pieces = spans.flatMap(splitByDay)
  const week = Array.from({ length: 7 }, (_, i): DayHours => ({
    date: day(i),
    intervals: pieces.filter((p) => p.from >= day(i) && p.from < day(i + 1)),
  }))
  return { state: openState(mod, osm, now), nextChange: next, week }
}
