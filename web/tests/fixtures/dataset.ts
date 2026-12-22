import type { Branch, Category, Dataset, Platform, Post } from '../../src/types'

/**
 * SYNTHETIC test data. No real restaurant, creator or post appears here, and every id starts
 * with `fixture-`, which production builds refuse to load.
 */
const NOW = '2026-12-20T03:00:00Z'

const spots: [string, string, number, number][] = [
  ['shibuya', '渋谷', 35.6595, 139.7005], ['shinjuku', '新宿', 35.6909, 139.7003], ['asakusa', '浅草', 35.7119, 139.7967], ['ginza', '銀座', 35.6717, 139.765],
]
const zh: Record<string, string> = { shibuya: '澀谷', shinjuku: '新宿', asakusa: '淺草', ginza: '銀座' }
const en: Record<string, string> = { shibuya: 'Shibuya', shinjuku: 'Shinjuku', asakusa: 'Asakusa', ginza: 'Ginza' }
const kinds: Category[] = ['ramen', 'sushi', 'tonkatsu', 'cafe', 'udon', 'yakitori', 'matcha', 'curry']

function branch(i: number): Branch {
  const [area = '', , lat = 0, lng = 0] = spots[i % spots.length] ?? []
  const category = kinds[i % kinds.length] ?? 'other'
  const rich = i % 3 !== 2
  return {
    id: `fixture-branch-${i}`, restaurantId: `fixture-restaurant-${i}`,
    nameJa: `試験食堂 ${i}号`, nameZh: `測試食堂 ${i}號`, nameEn: `Fixture Diner ${i}`, branchJa: i % 5 === 0 ? '試験店' : null,
    category, secondaryCategories: i === 0 ? ['gyoza'] : [],
    address: `東京都試験区試験町${i}-1`, lat: lat + Math.sin(i * 2.4) * 0.004, lng: lng + Math.cos(i * 2.4) * 0.005,
    areaId: `fixture-${area}`, nearestStation: { stationId: `fixture-st-${area}`, distanceM: 120 + i * 30 },
    dishes: rich ? [{ nameJa: `試験丼${i % 4}`, nameZh: `測試丼${i % 4}`, nameEn: `Fixture bowl ${i % 4}` }] : [],
    price: rich ? { minJpy: 900 + i * 250, maxJpy: i % 2 ? 1500 + i * 250 : null, note: null, postId: 'fixture-post-0' } : null,
    openingHours: i % 4 === 3 ? null : { osm: i % 4 === 0 ? '24/7' : i % 4 === 1 ? 'Mo-Su 11:00-15:00,17:00-22:00' : 'off', source: 'osm', checkedAt: NOW },
    lastOrder: rich ? '21:30' : null, walkIn: i < 14 ? i % 2 === 0 : null, reservation: rich ? 'recommended' : null,
    payment: rich ? ['cash', 'ic'] : null, soloFriendly: null, ticketMachine: rich ? true : null,
    website: rich ? 'https://example.com/fixture' : null, reservationUrl: null,
    mentions: i % 2 ? [{ postId: 'fixture-post-0', timestampSeconds: 95 }] : [{ postId: 'fixture-post-0', timestampSeconds: null }, { postId: 'fixture-post-1', timestampSeconds: null }],
    verification: { status: 'two_sources', checkedAt: NOW, osmUrl: 'https://www.openstreetmap.org/' },
    addedAt: NOW,
    ranking: {
      score: Math.max(0.1, 0.9 - i * 0.03),
      reasons: [{ code: 'creators', value: i % 2 ? 1 : 2 }, { code: 'verified', value: null }, ...(i % 2 ? [{ code: 'single_source' as const, value: null }] : [])],
    },
  }
}

export const fixture: Dataset = {
  schemaVersion: 1,
  generatedAt: NOW,
  attributions: [{ name: 'Fixture data', url: 'https://example.com/', license: 'none' }],
  areas: spots.map(([id, ja, lat, lng]) => ({ id: `fixture-${id}`, names: { 'zh-Hant': zh[id] ?? ja, en: en[id] ?? id, ja }, lat, lng, zoom: 14 })),
  stations: spots.map(([id, ja, lat, lng]) => ({ id: `fixture-st-${id}`, nameJa: ja, nameEn: en[id] ?? null, nameZh: zh[id] ?? null, lat, lng })),
  creators: [
    { id: 'fixture-creator-0', name: 'Fixture Creator A', platform: 'youtube', url: 'https://example.com/a', audience: 'taiwan' },
    { id: 'fixture-creator-1', name: 'Fixture Creator B', platform: 'blog', url: null, audience: 'japan' },
  ],
  posts: [
    { id: 'fixture-post-0', platform: 'youtube', url: 'https://www.youtube.com/watch?v=AAAAAAAAAAA', title: 'Fixture video', creatorId: 'fixture-creator-0', language: 'zh-Hant', publishedAt: '2026-11-01T00:00:00Z', checkedAt: NOW, embeddable: true },
    { id: 'fixture-post-1', platform: 'blog', url: 'https://example.com/post', title: null, creatorId: 'fixture-creator-1', language: 'ja', publishedAt: null, checkedAt: NOW, embeddable: false },
  ],
  branches: Array.from({ length: 24 }, (_, i) => branch(i)),
}

const source = (id: string, platform: Platform, url: string): Post => ({
  id: `fixture-post-${id}`, platform, url, title: null, creatorId: `fixture-creator-${platform}`, language: null, publishedAt: null, checkedAt: NOW, embeddable: false,
})
/** The same synthetic data, with a first place recommended on several platforms. The ids are made up. */
export const sourcesFixture: Dataset = {
  ...fixture,
  creators: [
    ...fixture.creators,
    { id: 'fixture-creator-tiktok', name: 'Fixture Creator T', platform: 'tiktok', url: null, audience: null },
    { id: 'fixture-creator-instagram', name: 'Fixture Creator I', platform: 'instagram', url: null, audience: null },
    { id: 'fixture-creator-youtube', name: 'Fixture Creator Y', platform: 'youtube', url: null, audience: null },
  ],
  posts: [
    ...fixture.posts,
    source('tt', 'tiktok', 'https://www.tiktok.com/@fixture/video/1234567890123456789?lang=ja'),
    source('tt-short', 'tiktok', 'https://vm.tiktok.com/ZMfixture/'),
    source('reel', 'instagram', 'https://www.instagram.com/fixture/reel/AAAAAAAAAAA/?igsh=x'),
    source('photo', 'instagram', 'https://www.instagram.com/p/BBBBBBBBBBB/'),
    source('short', 'youtube', 'https://www.youtube.com/shorts/CCCCCCCCCCC'),
  ],
  branches: fixture.branches.map((b, i) => (i !== 0 ? b : {
    ...b,
    mentions: ['tt', 'tt-short', 'reel', 'photo', 'short', '0', '1'].map((id) => ({ postId: `fixture-post-${id}`, timestampSeconds: id === '0' ? 95 : null })),
  })),
}
