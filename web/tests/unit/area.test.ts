import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { indexDataset } from '../../src/data'
import { extraVideos, indexArea, placeCategory, validateArea } from '../../src/data/area'
import { EMPTY_FILTERS, filterPlaces } from '../../src/lib/filters'
import { suggest } from '../../src/lib/search'
import { osmUrl, postKey, siteUrl, videoQuery, videoSearchUrl } from '../../src/lib/url'
import { useApp } from '../../src/store/app'
import { areaFixture, fixture } from '../fixtures/dataset'

const allow = { allowFixtures: true }
const ix = indexDataset(fixture)
const load = (raw: unknown = areaFixture()) => validateArea(raw, 'ueno', allow)
const index = (raw?: unknown) => indexArea(load(raw), ix.branches)
const withPlace = (patch: object) => {
  const raw = areaFixture(4)
  Object.assign(raw.places[3] ?? {}, patch)
  return raw
}

describe('area file', () => {
  it('reads every place and keeps unknown facts unknown', () => {
    const { data, skipped } = load()
    expect(skipped).toBe(0)
    expect(data.places).toHaveLength(40)
    expect(data.places[0]).toMatchObject({ openingHours: { osm: '24/7', source: 'osm', checkedAt: '2026-12-22' }, instagram: 'https://www.instagram.com/fixture_place/' })
    expect(data.places[3]).toMatchObject({ address: null, openingHours: null, website: null, category: null, videos: [] })
  })

  it('drops bad entries without failing the rest', () => {
    for (const patch of [{ id: '' }, { id: 'fixture-osm-0' }, { nameJa: null }, { nameJa: '  ' }, { lat: '35' }, { lat: 95 }, { lng: null }]) {
      const { data, skipped } = load(withPlace(patch))
      expect([data.places.length, skipped], JSON.stringify(patch)).toEqual([3, 1])
    }
    const raw = areaFixture(4)
    expect(load({ ...raw, places: [...raw.places, null, 'x', []] })).toMatchObject({ skipped: 3 })
  })

  it('forgets a bad detail but keeps the place', () => {
    const at = (patch: object) => load(withPlace(patch)).data.places[3]
    expect(at({ kind: 'spaceport', category: 'soup' })).toMatchObject({ kind: null, category: null })
    expect(at({ website: 'javascript:alert(1)', address: 7, openingHours: {}, branchId: 3, nameEn: [] })).toMatchObject({ website: null, address: null, openingHours: null, branchId: null, nameEn: null })
    expect(at({ distanceM: null })?.distanceM).toBeGreaterThan(0)
    // Labelled with the site's name, so it has to be that site.
    expect(at({ instagram: 'https://instagram.com.evil.example/x', facebook: 'https://evilfacebook.com/x' })).toMatchObject({ instagram: null, facebook: null })
  })

  it('keeps only videos with a safe link', () => {
    const video = { platform: 'tiktok', url: 'https://www.tiktok.com/@u/video/1234567890123456789', title: null, creator: null, creatorUrl: 'javascript:alert(1)', checkedAt: '2026-12-22' }
    const place = load(withPlace({ videos: [video, { ...video, url: 'javascript:alert(1)' }, { ...video, platform: 'myspace' }, { ...video, checkedAt: 'soon' }, null] })).data.places[3]
    expect(place?.videos).toEqual([{ ...video, creatorUrl: null }])
  })

  it('keeps a video but not a creator link that leads to another site', () => {
    const video = { platform: 'tiktok', url: 'https://www.tiktok.com/@u/video/1', title: null, creator: null, checkedAt: '2026-12-22' }
    const { data } = load(withPlace({ videos: [{ ...video, creatorUrl: 'https://example.com/x' }, { ...video, url: 'https://www.tiktok.com/@u/video/2', creatorUrl: 'https://www.tiktok.com/@u' }] }))
    expect(data.places[3]?.videos.map((v) => v.creatorUrl)).toEqual([null, 'https://www.tiktok.com/@u'])
  })
  it('drops a video whose link leads to another site than its platform says', () => {
    const video = { url: '', title: null, creator: null, creatorUrl: null, checkedAt: '2026-12-22' }
    const kept = (platform: string, url: string) => load(withPlace({ videos: [{ ...video, platform, url }] })).data.places[3]?.videos.length
    for (const [platform, url] of [
      ['tiktok', 'https://www.tiktok.com/@u/video/1'], ['tiktok', 'https://vm.tiktok.com/x/'], ['instagram', 'https://www.instagram.com/reel/x/'],
      ['youtube', 'https://youtu.be/AAAAAAAAAAA'], ['youtube', 'https://m.youtube.com/watch?v=AAAAAAAAAAA'], ['facebook', 'https://fb.watch/x/'],
      ['facebook', 'https://ja-jp.facebook.com/x/videos/1'], ['threads', 'https://www.threads.com/@u/post/x'], ['xiaohongshu', 'https://xhslink.com/x'], ['blog', 'https://example.com/post'],
    ] as const) expect(kept(platform, url), url).toBe(1)
    for (const [platform, url] of [
      ['tiktok', 'https://www.instagram.com/reel/x/'], ['tiktok', 'https://tiktok.com.evil.example/@u/video/1'], ['youtube', 'https://evilyoutube.com/watch?v=AAAAAAAAAAA'],
      ['instagram', 'https://example.com/reel/x/'], ['facebook', 'https://www.tiktok.com/@u/video/1'],
    ] as const) expect(kept(platform, url), url).toBe(0)
  })

  it('refuses a file that cannot be used at all', () => {
    const raw = areaFixture(3)
    for (const bad of [null, [], '<!doctype html>', {}, { ...raw, schemaVersion: 2 }, { ...raw, id: 'shibuya' }, { ...raw, center: null }, { ...raw, radiusM: 0 }, { ...raw, places: null }, { ...raw, places: [{}] }]) {
      expect(() => load(bad)).toThrow()
    }
    expect(() => validateArea(raw, 'ueno')).toThrow('no usable places')
  })
})

describe('recommended places in the area', () => {
  it('stand in for the area entry with the same branch', () => {
    const area = index()
    expect(area.places.has('fixture-osm-2')).toBe(false)
    expect(area.twins.get('fixture-osm-2')).toBe('fixture-branch-0')
    expect(area.places.size).toBe(39)
  })
  it('do not hide an entry whose branch is not in the data', () => {
    const area = index(withPlace({ branchId: 'fixture-gone' }))
    expect(area.places.has('fixture-osm-3')).toBe(true)
  })
  it('take over the videos of every entry for them, each once and without their own sources', () => {
    const raw = areaFixture(6)
    const video = (platform: string, url: string) => ({ platform, url, title: null, creator: null, creatorUrl: null, checkedAt: '2026-12-22' })
    // The fixture's first branch already has the YouTube video AAAAAAAAAAA as a source.
    Object.assign(raw.places[2] ?? {}, { videos: [video('tiktok', 'https://www.tiktok.com/@u/video/1'), video('youtube', 'https://youtu.be/AAAAAAAAAAA?si=x')] })
    Object.assign(raw.places[4] ?? {}, { branchId: 'fixture-branch-0', videos: [video('tiktok', 'https://m.tiktok.com/@u/video/1?lang=ja'), video('tiktok', 'https://www.tiktok.com/@u/video/2')] })
    const area = index(raw)
    const [first, second] = fixture.branches
    if (!first || !second) throw new Error('fixture')
    expect(extraVideos(area, first, ix.posts).map((v) => v.url)).toEqual(['https://www.tiktok.com/@u/video/1', 'https://www.tiktok.com/@u/video/2'])
    expect(extraVideos(area, second, ix.posts)).toEqual([])
    expect(area.places.size).toBe(4)
  })
  it('leave the others nearest first', () => {
    const far = [...index().places.values()].map((p) => p.distanceM)
    expect(far).toEqual([...far].sort((a, b) => a - b))
  })
})

describe('filters on the area list', () => {
  const places = [...index().places.values()]
  const run = (patch: object, centre = null as { lat: number; lng: number } | null, open: Map<string, 'open' | 'closed' | 'unknown'> | null = null) =>
    filterPlaces(places, { ...EMPTY_FILTERS, ...patch }, centre, open)

  it('uses category and counts the unknown ones', () => {
    const out = run({ categories: ['cafe'] })
    expect(out.results.length).toBeGreaterThan(0)
    expect(out.results.every((r) => placeCategory(r.place) === 'cafe')).toBe(true)
    expect(out.unknownCategory).toBe(places.filter((p) => placeCategory(p) === null).length)
  })
  it('counts a café without a category as a café', () => {
    expect(placeCategory({ kind: 'cafe', category: null })).toBe('cafe')
    expect(placeCategory({ kind: 'bar', category: null })).toBeNull()
  })
  it('leaves out unknown hours and says how many', () => {
    const out = run({ openNow: true }, null, new Map([['fixture-osm-0', 'open'], ['fixture-osm-10', 'closed']]))
    expect(out.results.map((r) => r.place.id)).toEqual(['fixture-osm-0'])
    expect(out.unknownHours).toBe(places.length - 2)
  })
  it('cannot judge budget, audience or mode', () => {
    for (const patch of [{ budget: 2000 }, { audiences: ['taiwan'] }, { modes: ['walkIn'] }]) {
      expect(run(patch)).toEqual({ results: [], unknownHours: 0, unknownCategory: 0, unjudged: places.length })
    }
  })
  it('measures from the chosen point and respects the radius', () => {
    const from = { lat: 35.7083, lng: 139.7745 }
    const out = run({ radius: 500 }, from)
    expect(out.results.length).toBeLessThan(places.length)
    expect(out.results.every((r, i, all) => r.distance <= 500 && r.distance >= (all[i - 1]?.distance ?? 0))).toBe(true)
  })
  it('finds names in the search box only when the list is given', () => {
    expect(suggest(ix, '樣品酒場').map((s) => s.kind)).toEqual([])
    expect(suggest(ix, '樣品酒場', places)).toMatchObject([{ kind: 'place', place: { id: 'fixture-osm-0' } }])
    expect(run({ text: 'sample bar 3' }).results.map((r) => r.place.nameEn)).toContain('Sample Bar 3')
  })
})

describe('video searches', () => {
  it('uses the branch, else the area, and repeats neither', () => {
    expect(videoQuery('一蘭', '上野店', '上野')).toBe('一蘭 上野店')
    expect(videoQuery('一蘭', null, '上野')).toBe('一蘭 上野')
    expect(videoQuery('上野精養軒', null, '上野')).toBe('上野精養軒')
    expect(videoQuery('一蘭', null, null)).toBe('一蘭')
  })
  it('encodes whatever a name contains', () => {
    const q = 'A&B #1 / 50% "麺"?x=1 上野'
    const urls = {
      tiktok: 'https://www.tiktok.com/search?q=', instagram: 'https://www.instagram.com/explore/search/keyword/?q=',
      youtube: 'https://www.youtube.com/results?search_query=', facebook: 'https://www.facebook.com/search/videos/?q=',
    } as const
    for (const [p, start] of Object.entries(urls)) {
      const url = videoSearchUrl(p as keyof typeof urls, q)
      expect(url).toBe(start + encodeURIComponent(q))
      const u = new URL(url)
      expect([...u.searchParams]).toEqual([[p === 'youtube' ? 'search_query' : 'q', q]])
      expect(u.hash).toBe('')
    }
    expect(videoSearchUrl('tiktok', 'x\ud83c')).toBe('https://www.tiktok.com/search?q=x')
    expect(videoSearchUrl('tiktok', '🍜')).toBe(`https://www.tiktok.com/search?q=${encodeURIComponent('🍜')}`)
  })
  it('links to a site only when the address is on it', () => {
    expect(siteUrl('https://www.instagram.com/x/', ['instagram.com'])).toBe('https://www.instagram.com/x/')
    expect(siteUrl('https://ja-jp.facebook.com/x', ['facebook.com', 'fb.com'])).toBe('https://ja-jp.facebook.com/x')
    for (const u of ['https://notinstagram.com/x', 'https://instagram.com@evil.example/x', '@handle', 'javascript:instagram.com', null]) expect(siteUrl(u, ['instagram.com'])).toBeNull()
  })
  it('knows one post by all its addresses', () => {
    for (const same of [
      ['https://www.youtube.com/watch?v=AAAAAAAAAAA&t=3', 'https://youtu.be/AAAAAAAAAAA', 'https://m.youtube.com/shorts/AAAAAAAAAAA'],
      ['https://www.tiktok.com/@u/video/12', 'https://tiktok.com/@renamed/video/12?lang=ja'],
      ['https://www.instagram.com/reel/AbC_-1/', 'https://www.instagram.com/u/reel/AbC_-1/?igsh=x', 'https://instagram.com/p/AbC_-1'],
      ['https://example.com/post/', 'http://www.example.com/post'],
    ]) expect(new Set(same.map(postKey)).size, same[0]).toBe(1)
    const different = ['https://www.tiktok.com/@u/video/1', 'https://www.tiktok.com/@u/video/12', 'https://vm.tiktok.com/1/', 'https://www.facebook.com/watch?v=1', 'https://www.facebook.com/watch?v=2']
    expect(new Set(different.map(postKey)).size).toBe(different.length)
  })
  it('finds the OpenStreetMap page from the id', () => {
    expect(osmUrl('osm-n123')).toBe('https://www.openstreetmap.org/node/123')
    expect(osmUrl('osm-w9')).toBe('https://www.openstreetmap.org/way/9')
    expect(osmUrl('osm-r9')).toBe('https://www.openstreetmap.org/relation/9')
    for (const id of ['osm-x1', 'osm-n1/../2', 'n1', 'fixture-osm-1']) expect(osmUrl(id)).toBeNull()
  })
})

describe('switching the area on and off', () => {
  const initial = useApp.getState()
  let address = ''
  const app = () => useApp.getState()
  beforeEach(() => {
    vi.stubEnv('MODE', 'e2e')
    address = ''
    vi.stubGlobal('location', { get search() { return address } })
    const go = (_s: unknown, _t: string, url: string) => { address = url.slice(1) }
    vi.stubGlobal('window', { history: { pushState: go, replaceState: go } })
    useApp.setState({ ...initial, status: 'ready', ix }, true)
  })
  afterEach(() => {
    vi.unstubAllGlobals()
    vi.unstubAllEnvs()
  })
  const answer = (raw: unknown, status = 200) => {
    const f = vi.fn(() => Promise.resolve(new Response(typeof raw === 'string' ? raw : JSON.stringify(raw), { status })))
    vi.stubGlobal('fetch', f)
    return f
  }

  it('fetches once, only when asked', async () => {
    const f = answer(areaFixture())
    expect(app().areaOn).toBe(false)
    await app().showArea(true)
    await app().showArea(false)
    await app().showArea(true)
    expect(f).toHaveBeenCalledTimes(1)
    expect(app()).toMatchObject({ areaOn: true, areaStatus: 'ready', camera: { to: { kind: 'radius', metres: 800 } } })
  })
  it('reports a missing or broken file and can try again', async () => {
    for (const [raw, status] of [['', 404], ['<!doctype html>', 200], ['{}', 200]] as const) {
      answer(raw, status)
      await app().showArea(true)
      expect(app()).toMatchObject({ areaOn: true, areaStatus: 'error', area: null, status: 'ready' })
    }
    answer(areaFixture())
    await app().showArea(true)
    expect(app().areaStatus).toBe('ready')
  })
  it('ignores an answer that arrives after switching off', async () => {
    answer(areaFixture())
    const pending = app().showArea(true)
    await app().showArea(false)
    await pending
    expect(app()).toMatchObject({ areaOn: false, camera: null })
  })
  it('gives a place its own address and closes it with the switch', async () => {
    answer(areaFixture())
    await app().showArea(true)
    app().select('fixture-osm-0')
    expect(address).toBe('?area=ueno&p=fixture-osm-0')
    app().select('fixture-branch-1')
    expect(address).toBe('?r=fixture-branch-1')
    app().select('fixture-osm-0')
    await app().showArea(false)
    expect(app().selected).toBeNull()
    expect(address).toBe('')
  })
  it('takes along the small square that a tap on close dots set', async () => {
    answer(areaFixture())
    await app().showArea(true)
    app().listWithin({ north: 35.7124, south: 35.7122, west: 139.7766, east: 139.7768 })
    expect(app().filters.bounds).not.toBeNull()
    await app().showArea(false)
    expect(app().filters.bounds).toBeNull()
  })
  it('takes along the categories that no recommended place has', async () => {
    answer(areaFixture())
    await app().showArea(true)
    app().setFilters({ categories: ['soba', 'gyoza', 'ramen'], openNow: true })
    await app().showArea(false)
    // Gyoza is only a second category of a recommended place, and that counts.
    expect(app().filters).toMatchObject({ categories: ['gyoza', 'ramen'], openNow: true })
  })
  it('closes the open place before listing what a tap could mean', async () => {
    answer(areaFixture())
    await app().showArea(true)
    app().select('fixture-osm-0')
    const bounds = { north: 35.72, south: 35.71, east: 139.78, west: 139.77 }
    app().listWithin(bounds)
    expect(app()).toMatchObject({ selected: null, tab: 'discover', snap: 'half', filters: { bounds } })
    expect(address).toBe('')
  })
  it('opens an address, sends a recommended one to its own page and reports a missing one', async () => {
    answer(areaFixture())
    address = '?area=ueno&p=fixture-osm-1'
    app().followAddress()
    await vi.waitFor(() => expect(app().selected).toBe('fixture-osm-1'))
    address = '?area=ueno&p=fixture-osm-2'
    app().followAddress()
    expect(app().selected).toBe('fixture-branch-0')
    expect(address).toBe('?r=fixture-branch-0')
    address = '?area=ueno&p=fixture-gone'
    app().followAddress()
    expect(app()).toMatchObject({ selected: null, link: 'missing' })
    expect(address).toBe('')
  })
})
