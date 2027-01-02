import type { Branch, Category, Dataset, Post, ReelPlatform } from '../../src/types'

/**
 * SYNTHETIC test data. No real restaurant, creator or post appears here, and every id starts
 * with `fixture-`, which production builds refuse to load.
 */
const NOW = '2026-12-20T03:00:00Z'
/** Yesterday: titles and names from YouTube are hidden after 30 days. */
const CHECKED = new Date(Date.now() - 86_400_000).toISOString()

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
    mentions: i % 2 ? [{ postId: 'fixture-post-0', timestampSeconds: null }] : [{ postId: 'fixture-post-0', timestampSeconds: null }, { postId: 'fixture-post-1', timestampSeconds: null }],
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
  generatedAt: NOW, popularityCheckedAt: null,
  attributions: [{ name: 'Fixture data', url: 'https://example.com/', license: 'none' }],
  areas: spots.map(([id, ja, lat, lng]) => ({ id: `fixture-${id}`, names: { 'zh-Hant': zh[id] ?? ja, en: en[id] ?? id, ja }, lat, lng, zoom: 14 })),
  stations: spots.map(([id, ja, lat, lng]) => ({ id: `fixture-st-${id}`, nameJa: ja, nameEn: en[id] ?? null, nameZh: zh[id] ?? null, lat, lng })),
  creators: [
    { id: 'fixture-creator-0', name: 'Fixture Creator A', platform: 'youtube', url: 'https://www.youtube.com/@fixture-a', audience: 'taiwan' },
    { id: 'fixture-creator-1', name: 'Fixture Creator B', platform: 'instagram', url: null, audience: 'japan' },
  ],
  posts: [
    { id: 'fixture-post-0', platform: 'youtube', url: 'https://www.youtube.com/shorts/AAAAAAAAAAA', title: 'Fixture reel', creatorId: 'fixture-creator-0', language: 'zh-Hant', publishedAt: '2026-11-01T00:00:00Z', checkedAt: CHECKED, embeddable: true },
    { id: 'fixture-post-1', platform: 'instagram', url: 'https://www.instagram.com/reel/BBBBBBBBBBB/', title: null, creatorId: 'fixture-creator-1', language: 'ja', publishedAt: null, checkedAt: CHECKED, embeddable: false },
  ],
  branches: Array.from({ length: 24 }, (_, i) => branch(i)),
}

const source = (id: string, platform: ReelPlatform, url: string): Post => ({
  id: `fixture-post-${id}`, platform, url, title: null, creatorId: `fixture-creator-${platform}`, language: null, publishedAt: null, checkedAt: CHECKED, embeddable: false,
})
/** The same synthetic data, with a first place that has seven reels on four platforms. The ids are made up. */
export const reelsFixture: Dataset = {
  ...fixture,
  creators: [
    ...fixture.creators,
    { id: 'fixture-creator-tiktok', name: 'Fixture Creator T', platform: 'tiktok', url: null, audience: null },
    { id: 'fixture-creator-instagram', name: 'Fixture Creator I', platform: 'instagram', url: null, audience: null },
    { id: 'fixture-creator-youtube', name: 'Fixture Creator Y', platform: 'youtube', url: null, audience: null },
    { id: 'fixture-creator-facebook', name: 'Fixture Creator F', platform: 'facebook', url: null, audience: null },
  ],
  posts: [
    ...fixture.posts,
    source('tt', 'tiktok', 'https://www.tiktok.com/@fixture/video/1234567890123456789?lang=ja'),
    source('tt-2', 'tiktok', 'https://www.tiktok.com/@fixture/video/1234567890123456780'),
    source('reel', 'instagram', 'https://www.instagram.com/fixture/reel/AAAAAAAAAAA/?igsh=x'),
    source('fb', 'facebook', 'https://www.facebook.com/reel/1234567890123456'),
    source('short', 'youtube', 'https://www.youtube.com/shorts/CCCCCCCCCCC'),
  ],
  branches: fixture.branches.map((b, i) => (i !== 0 ? b : {
    ...b,
    mentions: ['tt', 'tt-2', 'reel', 'fb', 'short', '0', '1'].map((id) => ({ postId: `fixture-post-${id}`, timestampSeconds: null })),
  })),
}

const KIND_CYCLE = ['restaurant', 'pub', 'restaurant', 'bar', 'cafe', 'fast_food', 'restaurant', 'pub'] as const
const CATEGORY_CYCLE = ['ramen', 'izakaya', null, null, 'cafe', null, 'soba', null] as const

/** A SYNTHETIC `areas/ueno.json`. Like the real area, most places stand in a few tight groups and most facts are unknown. */
export function areaFixture(count = 40) {
  const centre = { lat: 35.712314, lng: 139.776755 }
  let seed = 7
  const random = () => (seed = (seed * 16807) % 2147483647) / 2147483647
  const groups = Array.from({ length: 12 }, () => ({ angle: random() * 2 * Math.PI, far: 120 + random() * 520 }))
  const places = Array.from({ length: count }, (_, i) => {
    const g = groups[i % groups.length] ?? { angle: 0, far: 0 }
    const loose = i % 4 === 0
    const angle = loose ? random() * 2 * Math.PI : g.angle + (random() - 0.5) * 0.35
    const distanceM = Math.round(loose ? 780 * Math.sqrt(random()) : Math.min(780, g.far + (random() - 0.5) * 110))
    const k = i % KIND_CYCLE.length
    return {
      id: `fixture-osm-${i}`, nameJa: `見本酒場 ${i}番`, nameZh: null as string | null, nameEn: i % 3 === 0 ? `Sample Bar ${i}` : null, branchJa: null as string | null,
      kind: KIND_CYCLE[k], category: CATEGORY_CYCLE[k],
      lat: centre.lat + (Math.cos(angle) * distanceM) / 111320, lng: centre.lng + (Math.sin(angle) * distanceM) / 90400, distanceM,
      address: null as string | null, openingHours: (i % 10 === 0 ? 'Mo-Su 11:00-23:00' : null) as string | null,
      website: null as string | null, instagram: null as string | null, facebook: null as string | null, branchId: null as string | null, videos: [] as object[],
    }
  })
  const [full, filmed, twin] = places
  if (full && filmed && twin) {
    Object.assign(full, {
      nameZh: '樣品酒場 0號', branchJa: '上野店', kind: 'pub', category: 'izakaya', address: '東京都試験区上野1-1', openingHours: '24/7', distanceM: 1,
      lat: centre.lat + 0.00001, lng: centre.lng, website: 'https://example.com/fixture-place', instagram: 'https://www.instagram.com/fixture_place/', facebook: 'https://www.facebook.com/fixture.place',
    })
    Object.assign(filmed, {
      distanceM: 2,
      videos: [
        { platform: 'tiktok', url: 'https://www.tiktok.com/@fixture/video/1234567890123456789', title: null, creator: 'Fixture Creator T', creatorUrl: 'https://www.tiktok.com/@fixture', checkedAt: CHECKED },
        { platform: 'instagram', url: 'https://www.instagram.com/reel/AAAAAAAAAAA/', title: null, creator: null, creatorUrl: null, checkedAt: CHECKED },
      ],
    })
    Object.assign(twin, { branchId: 'fixture-branch-0', nameJa: '試験食堂 0号', distanceM: 3 })
  }
  return {
    schemaVersion: 1, id: 'ueno', names: { 'zh-Hant': '上野', en: 'Ueno', ja: '上野' }, center: centre, radiusM: 800,
    generatedAt: NOW, sourceDate: '2026-12-22', places,
  }
}
