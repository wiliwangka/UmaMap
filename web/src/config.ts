import type { Category } from './types'

export const DATA_URL = '/data/umamap.json'

/** The only place that names a map provider. Self-hosted PMTiles can replace these. */
export const MAP_STYLES = {
  light: 'https://tiles.openfreemap.org/styles/positron',
  dark: 'https://tiles.openfreemap.org/styles/dark',
} as const

export const TOKYO_CENTER: [number, number] = [139.7454, 35.6762]
/** Greater Tokyo box used to decide whether a location is inside our coverage. */
export const TOKYO_BOUNDS = { south: 35.48, north: 35.9, west: 138.9, east: 139.95 }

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
  ramen: 'noodle', udon: 'noodle', soba: 'noodle',
  sushi: 'sea', kaisendon: 'sea', unagi: 'sea',
  yakiniku: 'meat', wagyu: 'meat', gyukatsu: 'meat', hamburg_steak: 'meat',
  tonkatsu: 'fry', tempura: 'fry', curry: 'fry',
  yakitori: 'bar', izakaya: 'bar', gyoza: 'bar', street_food: 'bar',
  matcha: 'sweet', dessert: 'sweet', cafe: 'sweet', bakery: 'sweet',
  other: 'plain',
}
export const categoryColor = (c: Category) => LINE_COLORS[CATEGORY_LINE[c]]
