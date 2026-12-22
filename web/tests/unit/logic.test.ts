import * as openingHours from 'opening_hours'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { indexDataset } from '../../src/data'
import { validateDataset } from '../../src/data/validate'
import { applyFilters, availableModes, EMPTY_FILTERS, mixedScore } from '../../src/lib/filters'
import { circleRing, distanceM, inTokyo } from '../../src/lib/geo'
import { clock, closingClock, hoursInfo, openState, tokyoWallClock, type OpenState } from '../../src/lib/hours'
import { normalize, suggest } from '../../src/lib/search'
import { googleWalkUrl, isVideo, postLink, safeUrl, youtubeId } from '../../src/lib/url'
import { fixture } from '../fixtures/dataset'

const ix = indexDataset(fixture)
const shibuya = { lat: 35.6595, lng: 139.7005 }
const now = Date.parse('2026-12-22T00:00:00Z')

describe('validateDataset', () => {
  const copy = () => structuredClone(fixture) as unknown as { branches: Record<string, unknown>[]; posts: Record<string, unknown>[] } & Record<string, unknown>

  it('accepts a full dataset', () => {
    const { dataset, skipped } = validateDataset(fixture, { allowFixtures: true })
    expect(skipped).toBe(0)
    expect(dataset.branches).toEqual(fixture.branches)
  })
  it('refuses synthetic entries unless asked', () => {
    expect(validateDataset(fixture).dataset.branches).toHaveLength(0)
  })
  it('skips malformed entries and keeps the rest', () => {
    const d = copy()
    Object.assign(d.branches[0] ?? {}, { lat: 'north' })
    Object.assign(d.branches[1] ?? {}, { mentions: [] })
    Object.assign(d.branches[2] ?? {}, { ranking: null })
    d.branches.push(null as never)
    const { dataset, skipped } = validateDataset(d, { allowFixtures: true })
    expect(skipped).toBe(4)
    expect(dataset.branches).toHaveLength(21)
  })
  it('keeps places in a category it does not know yet, as "other"', () => {
    const d = copy()
    Object.assign(d.branches[0] ?? {}, { category: 'okonomiyaki', secondaryCategories: ['okonomiyaki', 'ramen'] })
    Object.assign(d.branches[1] ?? {}, { category: 'gyukatsu' })
    const { dataset, skipped } = validateDataset(d, { allowFixtures: true })
    expect(skipped).toBe(0)
    expect(dataset.branches[0]).toMatchObject({ category: 'other', secondaryCategories: ['ramen'] })
    expect(dataset.branches[1]?.category).toBe('gyukatsu')
  })
  it('keeps places whose creator name or video title was blanked', () => {
    const d = copy() as ReturnType<typeof copy> & { creators: Record<string, unknown>[] }
    Object.assign(d.creators[0] ?? {}, { name: '' })
    Object.assign(d.creators[1] ?? {}, { name: null })
    Object.assign(d.posts[0] ?? {}, { title: null })
    const { dataset, skipped } = validateDataset(d, { allowFixtures: true })
    expect(skipped).toBe(0)
    expect(dataset.branches).toHaveLength(24)
    expect(dataset.creators.map((c) => c.name)).toEqual(['', ''])
  })
  it('drops URLs that are not http or https', () => {
    const d = copy()
    Object.assign(d.branches[0] ?? {}, { website: 'javascript:alert(1)' })
    const { dataset } = validateDataset(d, { allowFixtures: true })
    expect(dataset.branches[0]?.website).toBeNull()
    Object.assign(d.posts[0] ?? {}, { url: 'data:text/html,x' })
    expect(validateDataset(d, { allowFixtures: true }).dataset.posts).toHaveLength(1)
  })
  it.each([null, [], {}, { schemaVersion: 2, branches: [] }, { schemaVersion: 1 }])('rejects %j', (bad) => {
    expect(() => validateDataset(bad)).toThrow()
  })
})

describe('distance', () => {
  it('measures a known straight line', () => {
    // Shibuya to Shinjuku station is about 3.5 km.
    expect(distanceM(shibuya, { lat: 35.6909, lng: 139.7003 })).toBeGreaterThan(3450)
    expect(distanceM(shibuya, { lat: 35.6909, lng: 139.7003 })).toBeLessThan(3530)
    expect(distanceM(shibuya, shibuya)).toBe(0)
  })
  it('draws the radius at the right distance', () => {
    for (const [lng, lat] of circleRing(shibuya, 1000)) expect(Math.abs(distanceM(shibuya, { lat, lng }) - 1000)).toBeLessThan(5)
  })
  it('knows what is outside Tokyo', () => {
    expect(inTokyo(shibuya)).toBe(true)
    expect(inTokyo({ lat: 34.6937, lng: 135.5023 })).toBe(false)
  })
})

describe('filters', () => {
  const run = (patch: object, centre: typeof shibuya | null = null, open: Map<string, OpenState> | null = null) =>
    applyFilters(ix, { ...EMPTY_FILTERS, ...patch }, centre, open, now)

  it('includes secondary categories', () => {
    expect(run({ categories: ['gyoza'] }).results.map((r) => r.branch.id)).toEqual(['fixture-branch-0'])
  })
  it('applies the radius only when there is a centre', () => {
    expect(run({ radius: 1000 }).results).toHaveLength(24)
    const near = run({ radius: 1000 }, shibuya).results
    expect(near).toHaveLength(6)
    expect(near.every((r) => (r.distance ?? Infinity) <= 1000)).toBe(true)
  })
  it('leaves out and counts unknown prices', () => {
    const { results, unknownPrice } = run({ budget: 2000 })
    expect(results.every((r) => (r.branch.price?.minJpy ?? Infinity) <= 2000)).toBe(true)
    expect(unknownPrice).toBe(8)
  })
  it('leaves out and counts unknown hours', () => {
    const states = new Map<string, OpenState>(fixture.branches.map((b, i) => [b.id, i < 5 ? 'open' : i < 8 ? 'unknown' : 'closed']))
    expect(run({ openNow: true }, null, states)).toMatchObject({ unknownHours: 3 })
    expect(run({ openNow: true }, null, states).results).toHaveLength(5)
  })
  it('filters by creator audience', () => {
    expect(run({ audiences: ['japan'] }).results).toHaveLength(12)
  })
  it('counts places hidden because the audience is unknown', () => {
    const blind = indexDataset({ ...fixture, creators: fixture.creators.map((c) => (c.audience === 'taiwan' ? { ...c, audience: null } : c)) })
    const { results, unknownAudience } = applyFilters(blind, { ...EMPTY_FILTERS, audiences: ['japan'] }, null, null, now)
    expect(results).toHaveLength(12)
    expect(unknownAudience).toBe(12)
    expect(run({ audiences: ['japan'] }).unknownAudience).toBe(0)
  })
  it('sorts by distance', () => {
    const d = run({ sort: 'distance' }, shibuya).results.map((r) => r.distance ?? 0)
    expect(d).toEqual([...d].sort((a, b) => a - b))
  })
  it('mixes nearness into recommendation without letting it win outright', () => {
    expect(mixedScore(0.5, null)).toBe(0.5)
    expect(mixedScore(0.5, 100)).toBeGreaterThan(mixedScore(0.5, 3000))
    expect(mixedScore(0.95, 5000)).toBeGreaterThan(mixedScore(0.35, 700))
  })
  it('switches modes on only with enough verified data', () => {
    expect([...availableModes(ix, now)]).toEqual(['walkIn'])
    const few = indexDataset({ ...fixture, branches: fixture.branches.slice(0, 11) })
    expect(availableModes(few, now).size).toBe(0)
  })
})

describe('search', () => {
  it('folds kana, width, accents and character variants', () => {
    expect(normalize('ラーメン')).toBe(normalize('らーめん'))
    expect(normalize('涩谷')).toBe(normalize('渋谷'))
    expect(normalize('Kōenji')).toBe('koenji')
    expect(normalize('ＡＢＣ')).toBe('abc')
  })
  it.each([['澀谷', 'area'], ['渋谷駅', 'station'], ['Shibuya station', 'station'], ['fixture diner 3', 'branch'], ['測試丼1', 'dish']])('finds %s as %s', (q, kind) => {
    expect(suggest(ix, q).map((s) => s.kind)).toContain(kind)
  })
  it('returns nothing for places outside the dataset', () => {
    expect(suggest(ix, '大阪')).toEqual([])
    expect(suggest(ix, '  ')).toEqual([])
  })
})

describe('opening hours', () => {
  const mod = openingHours as unknown as Parameters<typeof openState>[0]
  // 2026-12-21 is a Monday. 03:00Z is 12:00 in Tokyo.
  const noon = new Date('2026-12-21T03:00:00Z')
  it('evaluates in Tokyo time', () => {
    expect(tokyoWallClock(noon).getHours()).toBe(12)
    expect(openState(mod, 'Mo-Fr 11:00-13:00', noon)).toBe('open')
    expect(openState(mod, 'Mo-Fr 03:00-04:00', noon)).toBe('closed')
  })
  it('treats missing and unreadable hours as unknown', () => {
    expect(openState(mod, undefined, noon)).toBe('unknown')
    expect(openState(mod, 'whenever we feel like it', noon)).toBe('unknown')
  })
  it('knows Japanese public holidays', () => {
    expect(openState(mod, 'Mo-Su 11:00-22:00; PH off', new Date('2027-01-01T03:00:00Z'))).toBe('closed')
  })
  it('keeps a night past midnight on the day it starts', () => {
    const info = hoursInfo(mod, 'Mo-Su 18:00-02:00', noon)
    expect(info?.week).toHaveLength(7)
    expect(info?.week[0]?.intervals).toHaveLength(1)
    expect(info?.week[0]?.intervals[0]?.to.getHours()).toBe(2)
    expect(info?.state).toBe('closed')
  })
  it('is still open at 01:00 when closing time is past midnight', () => {
    const one = new Date('2026-12-21T16:00:00Z') // Tuesday 01:00 in Tokyo
    expect(openState(mod, 'Mo-Su 18:00-02:00', one)).toBe('open')
    const info = hoursInfo(mod, 'Mo-Su 18:00-02:00', one)
    expect(info?.nextChange?.getHours()).toBe(2)
    expect(info?.week[0]?.intervals.map((v) => v.from.getHours())).toEqual([18])
  })
  const table = (osm: string) =>
    hoursInfo(mod, osm, noon)?.week.map((d) => d.intervals.map((v) => `${clock(v.from)}-${closingClock(v.to)}`).join(' '))
  it('shows days that are open around the clock', () => {
    expect(table('Mo-Fr 00:00-24:00; Sa,Su 10:00-20:00')).toEqual([...Array<string>(5).fill('00:00-24:00'), '10:00-20:00', '10:00-20:00'])
    expect(table('Mo-Tu 10:00-20:00; Fr 18:00-24:00; Sa 00:00-24:00; Su 00:00-02:00')).toEqual(
      ['10:00-20:00', '10:00-20:00', '', '', '18:00-24:00', '00:00-24:00', '00:00-02:00'])
    expect(table('Fr 18:00-24:00; Sa 00:00-14:00')).toEqual(['', '', '', '', '18:00-24:00', '00:00-14:00', ''])
  })
})

describe('links', () => {
  it('reads YouTube ids from the usual forms only', () => {
    for (const u of ['https://www.youtube.com/watch?v=AAAAAAAAAAA', 'https://youtu.be/AAAAAAAAAAA?si=x', 'https://m.youtube.com/shorts/AAAAAAAAAAA']) {
      expect(youtubeId(u)).toBe('AAAAAAAAAAA')
    }
    expect(youtubeId('https://evil.example/watch?v=AAAAAAAAAAA')).toBeNull()
  })
  it('adds timestamps', () => {
    expect(postLink('https://www.youtube.com/watch?v=AAAAAAAAAAA', 95.6)).toBe('https://www.youtube.com/watch?v=AAAAAAAAAAA&t=95')
    expect(postLink('https://example.com/a', 95)).toBe('https://example.com/a')
    expect(postLink('https://youtu.be/AAAAAAAAAAA?si=x', 95)).toBe('https://youtu.be/AAAAAAAAAAA?si=x&t=95')
    expect(postLink('https://vm.tiktok.com/ZMfixture/', 95)).toBe('https://vm.tiktok.com/ZMfixture/')
  })
  it('builds walking directions and rejects other schemes', () => {
    expect(googleWalkUrl(35.1, 139.2)).toContain('travelmode=walking')
    expect(safeUrl('javascript:alert(1)')).toBeNull()
  })
})

describe('video platforms', () => {
  it('knows which posts are videos', () => {
    expect(isVideo('youtube', 'https://youtu.be/AAAAAAAAAAA')).toBe(true)
    expect(isVideo('tiktok', 'https://www.tiktok.com/@fixture/video/1234567890123456789')).toBe(true)
    expect(isVideo('tiktok', 'https://vm.tiktok.com/ZMfixture/')).toBe(true)
    expect(isVideo('tiktok', 'https://www.tiktok.com/@fixture/photo/1234567890123456789')).toBe(false)
    expect(isVideo('instagram', 'https://www.instagram.com/fixture/reel/AAAAAAAAAAA/')).toBe(true)
    expect(isVideo('instagram', 'https://www.instagram.com/reels/AAAAAAAAAAA/')).toBe(true)
    // A /p/ link can just as well be a photo.
    expect(isVideo('instagram', 'https://www.instagram.com/p/AAAAAAAAAAA/?next=/reel/x')).toBe(false)
    expect(isVideo('blog', 'https://example.com/reel/1')).toBe(false)
  })

  it('cannot be framed or contacted by the page', () => {
    const headers = readFileSync(join(import.meta.dirname, '../../public/_headers'), 'utf8')
    const policies = headers.match(/Content-Security-Policy: .*/g) ?? []
    expect(policies).toHaveLength(1)
    const rules = (policies[0] ?? '').replace('Content-Security-Policy: ', '').split(';').map((r) => r.trim())
    expect(rules).toContain("default-src 'none'")
    expect(rules.filter((r) => /^(frame|child)-src/.test(r))).toEqual(["frame-src 'none'"])
    expect(headers).not.toMatch(/youtube|ytimg|tiktok|instagram/)
  })
})
