import * as openingHours from 'opening_hours'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { indexDataset } from '../../src/data'
import { validateDataset } from '../../src/data/validate'
import { applyFilters, availableModes, EMPTY_FILTERS, mixedScore } from '../../src/lib/filters'
import { readable } from '../../src/lib/reelLang'
import { circleRing, distanceM, isCovered, openingPlaces, pinSpots } from '../../src/lib/geo'
import { clock, closingClock, hoursInfo, openState, tokyoWallClock, type OpenState } from '../../src/lib/hours'
import { normalize, suggest } from '../../src/lib/search'
import { googleWalkUrl, safeUrl } from '../../src/lib/url'
import { fixture, reelsFixture } from '../fixtures/dataset'
import { OTHER_LINKS, REEL_LINKS } from '../fixtures/links'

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
  it('keeps places whose creator name or reel title was blanked', () => {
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
    expect(isCovered(shibuya, fixture.branches)).toBe(true)
    expect(isCovered({ lat: 35.4657, lng: 139.6223 }, fixture.branches)).toBe(true) // Yokohama Station
    expect(isCovered({ lat: 34.6937, lng: 135.5023 }, fixture.branches)).toBe(false) // Osaka, until a place there is added
    expect(isCovered({ lat: 34.6937, lng: 135.5023 }, [...fixture.branches, { lat: 34.7025, lng: 135.4959 }])).toBe(true)
    expect(isCovered(shibuya, [])).toBe(false)
  })
  it('opens on Tokyo, and elsewhere only when there is nothing in Tokyo', () => {
    const osaka = { lat: 34.7025, lng: 135.4959 }
    expect(openingPlaces([shibuya, osaka])).toEqual([shibuya])
    expect(openingPlaces([osaka])).toEqual([osaka])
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
  it('filters by the language of the reels, whichever way Chinese is written', () => {
    const all = (languages: string[], kind = 'zh-Hant') => {
      const data = { ...fixture, posts: fixture.posts.map((p) => (p.language === 'zh-Hant' ? { ...p, language: kind } : p)) }
      return applyFilters(indexDataset(data), { ...EMPTY_FILTERS, languages }, null, null, now).results.map((r) => r.branch.id)
    }
    const chinese = fixture.branches.filter((b) => b.mentions.some((m) => m.postId === 'fixture-post-0')).map((b) => b.id).sort()
    expect(chinese.length).toBeGreaterThan(0)
    for (const kind of ['zh-Hant', 'zh-Hans', 'zh', 'yue-HK']) expect(all(['zh'], kind).sort()).toEqual(chinese)
    expect(all(['ko'])).toEqual([])
    expect(all(['zh', 'ja'])).toHaveLength(24)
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
    expect(suggest(ix, q, 'zh-Hant').map((s) => s.kind)).toContain(kind)
  })
  it.each([['新橫濱', '新横浜'], ['關內', '関内'], ['二子玉川', '二子玉川'], ['綠園都市', '緑園都市']])('finds the station written %s without a Chinese name', (q, nameJa) => {
    const station = { id: 'st-new', nameJa, nameZh: null, nameEn: null, lat: 35.5, lng: 139.6 }
    const wider = indexDataset({ ...fixture, stations: [...fixture.stations, station] })
    expect(suggest(wider, q, 'zh-Hant').filter((s) => s.kind === 'station')).toHaveLength(1)
  })
  it('returns nothing for places outside the dataset', () => {
    expect(suggest(ix, '大阪', 'zh-Hant')).toEqual([])
    expect(suggest(ix, '  ', 'zh-Hant')).toEqual([])
  })
  it('names a dish in the language of the page, and counts what that name finds', () => {
    const dish = (lang: 'zh-Hant' | 'en' | 'ja') => suggest(ix, '丼1', lang).concat(suggest(ix, 'bowl 1', lang)).find((s) => s.kind === 'dish')
    expect(dish('en')).toMatchObject({ label: 'Fixture bowl 1', count: 4 })
    expect(dish('ja')).toMatchObject({ label: '試験丼1', count: 4 })
    expect(dish('zh-Hant')).toMatchObject({ label: '測試丼1', count: 4 })
    const some = indexDataset({ ...fixture, branches: fixture.branches.map((b, i) => (i === 1 ? { ...b, dishes: b.dishes.map((d) => ({ ...d, nameEn: null })) } : b)) })
    expect(suggest(some, 'bowl 1', 'en').find((s) => s.kind === 'dish')).toMatchObject({ label: 'Fixture bowl 1', count: 3 })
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
  it('follow the same rules for reels as the pipeline', () => {
    const pipeline = readFileSync(join(import.meta.dirname, '../../../pipeline/src/umamap/reels.py'), 'utf8')
    const web = readFileSync(join(import.meta.dirname, '../../src/lib/url.ts'), 'utf8')
    const rules = [...pipeline.matchAll(/^ {4}\("(\w+)", "([\w.]+)", r"([^"]+)", "([^"]+)"\),$/gm)]
    expect(rules.length).toBeGreaterThan(4)
    for (const [, platform = '', site, path = '', link = ''] of rules) {
      expect(site).toBe(`${platform}.com`)
      expect(web).toContain(`['${platform}', /^${path.replaceAll('/', '\\/')}$/, (id) => \`${link.replace('{}', platform === 'tiktok' ? '${id.toLowerCase()}' : '${id}')}\`]`)
    }
    expect(web.match(/^ {2}\['\w+', \/\^/gm)).toHaveLength(rules.length)
  })
  it('builds walking directions and rejects other schemes', () => {
    expect(googleWalkUrl(35.1, 139.2)).toContain('travelmode=walking')
    expect(safeUrl('javascript:alert(1)')).toBeNull()
  })
})

describe('reels of a place', () => {
  const reels = (data: typeof fixture) => indexDataset(data).recommenders.get('fixture-branch-0')?.reels.map((r) => r.post.id)
  it('start with one from each platform, then one from each creator, and keep the given order otherwise', () => {
    expect(reels(reelsFixture)).toEqual(['tt', 'reel', 'fb', 'short', '0', '1', 'tt-2'].map((id) => `fixture-post-${id}`))
  })
  it('are listed once, however often a place is mentioned in one', () => {
    const [first, ...others] = fixture.branches
    if (!first) throw new Error('fixture')
    expect(reels({ ...fixture, branches: [{ ...first, mentions: [...first.mentions, ...first.mentions] }, ...others] })).toEqual(['fixture-post-0', 'fixture-post-1'])
  })
  it("come in the reader's language first, or in the one that was asked for, and keep their order otherwise", () => {
    const list = indexDataset(reelsFixture).recommenders.get('fixture-branch-0')?.reels ?? []
    const order = (asked: string[], lang: 'ja' | 'en' | 'zh-Hant') => readable(list, asked, lang).map((r) => r.post.id.replace('fixture-post-', ''))
    expect(order([], 'en')).toEqual(['tt', 'reel', 'fb', 'short', '0', '1', 'tt-2'])
    expect(order([], 'zh-Hant')).toEqual(['0', 'tt', 'reel', 'fb', 'short', '1', 'tt-2'])
    expect(order(['ja'], 'zh-Hant')).toEqual(['1', 'tt', 'reel', 'fb', 'short', '0', 'tt-2'])
  })
  const withLink = (platform: string, url: string) =>
    validateDataset({ ...fixture, posts: fixture.posts.map((p) => (p.id === 'fixture-post-1' ? { ...p, platform, url } : p)) }, { allowFixtures: true })
  it.each(REEL_LINKS)('are taken from a %s link: %s', (platform, url, link) => {
    for (const says of [platform, 'user']) {
      const { dataset, skipped } = withLink(says, url)
      expect(skipped).toBe(0)
      expect(dataset.posts[1]).toMatchObject({ platform, url: link })
    }
  })
  it.each(OTHER_LINKS)('are not %s: %s %s', (_what, platform, url) => {
    const { dataset, skipped } = withLink(platform, url)
    expect(skipped).toBe(1)
    expect(reels(dataset)).toEqual(['fixture-post-0'])
  })
  it('are what puts a place on the map: without one it is left out', () => {
    const posts = fixture.posts.map((p) => ({ ...p, url: 'https://www.youtube.com/watch?v=AAAAAAAAAAA' }))
    expect(validateDataset({ ...fixture, posts }, { allowFixtures: true })).toMatchObject({ dataset: { posts: [], branches: [] }, skipped: 26 })
  })
  it('lead to their creator only on the platform that the data names', () => {
    const creators = fixture.creators.map((c) => ({ ...c, url: 'https://example.com/fixture' }))
    expect(validateDataset({ ...fixture, creators }, { allowFixtures: true }).dataset.creators.map((c) => c.url)).toEqual([null, null])
    expect(validateDataset(fixture, { allowFixtures: true }).dataset.creators.map((c) => c.url)).toEqual(['https://www.youtube.com/@fixture-a', null])
  })
})

describe('video platforms', () => {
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

describe('a file that is missing during an upload', () => {
  const site = (path: string) => readFileSync(join(import.meta.dirname, '../../public', path), 'utf8')
  it('is answered with a page of its own, not with the home page', () => {
    expect(site('404.html')).toContain('href="/"')
    expect(site('404.html')).not.toMatch(/<script|<style|style=/) // the CSP blocks them
  })
  it('is not kept by the browser', () => {
    expect(site('_headers')).not.toMatch(/immutable|max-age=\d{4,}/)
  })
})

describe('pins at one address', () => {
  const at = (id: string, lat = 35.681252, lng = 139.767242) => ({ id, lat, lng })
  it('stand apart, close to the address, and the others stay where they are', () => {
    const places = [at('a'), at('b'), at('c'), at('alone', 35.7, 139.7)]
    const spots = pinSpots(places)
    expect([...spots.keys()]).toEqual(['a', 'b', 'c', 'alone'])
    const shared = ['a', 'b', 'c'].flatMap((id) => spots.get(id) ?? [])
    for (const s of shared) expect(distanceM(s, at('a'))).toBeCloseTo(12, 0)
    for (const s of shared) for (const other of shared) if (s !== other) expect(distanceM(s, other)).toBeGreaterThan(15)
    expect(spots.get('alone')).toEqual({ lat: 35.7, lng: 139.7 })
    expect(places[0]).toEqual(at('a')) // the saved position is untouched
  })
})

describe('numbers and names from YouTube', () => {
  const DAY = 86_400_000
  const ago = (days: number) => new Date(Date.now() - days * DAY).toISOString()
  const load = (patch: object) => validateDataset({ ...reelsFixture, ...patch }, { allowFixtures: true }).dataset
  const dated = reelsFixture.posts.map((p, i) => ({ ...p, publishedAt: `2026-0${i + 1}-01` }))
  const first = (data: ReturnType<typeof load>) => indexDataset(data).recommenders.get('fixture-branch-0')
  const ids = (list?: { post: { id: string } }[]) => list?.map((r) => r.post.id.replace('fixture-post-', ''))
  const given = ['tt', 'tt-2', 'reel', 'fb', 'short', '0', '1']

  it('keep the order of popularity in an opened place, and mix the platforms in the list', () => {
    const found = first(load({ posts: dated, popularityCheckedAt: ago(1) }))
    expect(ids(found?.reels)).toEqual(given)
    expect(ids(found?.listed)?.slice(0, 2)).toEqual(['tt', 'reel'])
  })
  it('stop deciding the order after 30 days, and the newest come first', () => {
    const data = load({ posts: dated, popularityCheckedAt: ago(31) })
    expect(data.popularityCheckedAt).toBeNull()
    const days = data.branches[0]?.mentions.map((m) => data.posts.find((p) => p.id === m.postId)?.publishedAt ?? '') ?? []
    expect(days).toHaveLength(given.length)
    expect(days).toEqual([...days].sort().reverse())
  })
  it('hide titles and channel names after 30 days, but only those from YouTube', () => {
    const posts = reelsFixture.posts.map((p) => ({ ...p, title: 'T', checkedAt: ago(31) }))
    const data = load({ posts })
    for (const p of data.posts) expect(p.title).toBe(p.platform === 'youtube' ? null : 'T')
    for (const c of data.creators) expect(c.name === '').toBe(c.platform === 'youtube')
    expect(load({}).creators.every((c) => c.name !== '')).toBe(true)
  })
})
