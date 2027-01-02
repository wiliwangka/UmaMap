import type { Category, Lang } from './types'

export const DATA_URL = '/data/umamap.json'

/** Where creators and restaurants can ask for a removal. Public, so never a personal address. */
export const CONTACT_EMAIL = 'Umamap.jp@gmail.com'
/** When the terms or the privacy policy last changed. Visitors who agreed before that are told again. */
export const LEGAL_DATE = '2027-01-02'

/** The area with a list of every food place. Its file loads only when the visitor asks for it. */
export const AREA: { id: string; names: Record<Lang, string>; searchName: string } = {
  id: 'ueno', names: { 'zh-Hant': '上野站', en: 'Ueno Station', ja: '上野駅' }, searchName: '上野',
}
/** Rows shown at first, and added by each press of "show more". */
export const AREA_PAGE = 50

/** The only place that names a map provider. Self-hosted PMTiles can replace these. */
export const MAP_STYLES = {
  light: 'https://tiles.openfreemap.org/styles/positron',
  dark: 'https://tiles.openfreemap.org/styles/dark',
} as const

export const TOKYO_CENTER: [number, number] = [139.7454, 35.6762]
/** The map opens on the places this near to the centre of Tokyo, where most of them are. */
export const OPENING_M = 60_000
/** Whoever is further than this from every place on the map is told that nothing is near yet. */
export const COVERED_M = 30_000

export const RADII_M = [500, 1000, 3000, 5000] as const
export const BUDGETS_JPY = [1000, 2000, 3000, 5000, 10000] as const

/** Discovery modes switch on once this many branches support them. */
export const MODE_THRESHOLDS = { known: 12, matching: 5 } as const
export const TRENDING_DAYS = 90

/** Rice, noodle, grill and so on share a line colour, the way related train lines do. */
export type Line = 'noodle' | 'sea' | 'meat' | 'fry' | 'bar' | 'sweet' | 'plain'
export const LINE_COLORS: Record<Line, string> = {
  noodle: '#B97A12',
  sea: '#2B7796',
  meat: '#8E3B4C',
  fry: '#96602F',
  bar: '#56648A',
  sweet: '#567F45',
  plain: '#726C62',
}
export const CATEGORY_LINE: Record<Category, Line> = {
  ramen: 'noodle', udon: 'noodle', soba: 'noodle', italian: 'noodle',
  sushi: 'sea', kaisendon: 'sea', unagi: 'sea',
  yakiniku: 'meat', wagyu: 'meat', gyukatsu: 'meat', hamburg_steak: 'meat', western: 'meat',
  tonkatsu: 'fry', tempura: 'fry', curry: 'fry', chinese: 'fry',
  yakitori: 'bar', izakaya: 'bar', gyoza: 'bar', street_food: 'bar',
  matcha: 'sweet', dessert: 'sweet', cafe: 'sweet', bakery: 'sweet',
  other: 'plain',
}
export const categoryColor = (c: Category) => LINE_COLORS[CATEGORY_LINE[c]]
