import type { Indexed } from '../data'
import { dishName } from '../i18n'
import type { Area, AreaPlace, Branch, Dish, Lang, Station } from '../types'

/** Shinjitai to traditional forms, so 澀谷 finds 渋谷 and 拉麵 finds 拉麺. */
const VARIANTS: Record<string, string> = {
  渋: '澀', 涩: '澀', 沢: '澤', 泽: '澤', 麺: '麵', 面: '麵', 寿: '壽', 黒: '黑', 浅: '淺', 鶏: '雞', 鷄: '雞', 鸡: '雞',
  巣: '巢', 駅: '驛', 焼: '燒', 烧: '燒', 広: '廣', 桜: '櫻', 亀: '龜', 滝: '瀧', 竜: '龍', 辺: '邊', 恵: '惠', 蔵: '藏',
  豊: '豐', 関: '關', 横: '橫', 万: '萬', 国: '國', 円: '圓', 栄: '榮', 鉄: '鐵', 楽: '樂', 东: '東', 银: '銀', 観: '觀',
  気: '氣', 鳗: '鰻', 両: '兩', 戸: '戶', 満: '滿', 専: '專', 门: '門', 来: '來', 宝: '寶', 実: '實', 学: '學', 芸: '藝',
  浜: '濱', 滨: '濱', 内: '內', 瀬: '瀨', 緑: '綠', 绿: '綠',
}

export function normalize(s: string): string {
  return s
    .normalize('NFKC')
    .toLowerCase()
    .normalize('NFD').replace(/[\u0300-\u036f]/g, '').normalize('NFC')
    .replace(/[\u30a1-\u30f6]/g, (c) => String.fromCharCode(c.charCodeAt(0) - 0x60))
    .replace(/[\s\-‐–—・·'’"“”.,、。()（）&＆/]/g, '')
    .replace(/[\u4e00-\u9fff]/g, (c) => VARIANTS[c] ?? c)
}

type Named = Pick<Branch, 'nameJa' | 'nameZh' | 'nameEn' | 'branchJa'> & { dishes?: Dish[] }
const cache = new WeakMap<Named, string[]>()
function haystack(b: Named): string[] {
  let h = cache.get(b)
  if (!h) {
    h = [b.nameJa, b.nameJa + (b.branchJa ?? ''), b.nameZh, b.nameEn, ...(b.dishes ?? []).flatMap((d) => [d.nameJa, d.nameZh, d.nameEn])]
      .flatMap((s) => (s ? [normalize(s)] : []))
    cache.set(b, h)
  }
  return h
}

export function matchesText(b: Named, text: string): boolean {
  const q = normalize(text)
  return q === '' || haystack(b).some((h) => h.includes(q))
}

export type Suggestion =
  | { kind: 'branch'; id: string; branch: Branch }
  | { kind: 'dish'; id: string; dish: Dish; label: string; count: number }
  | { kind: 'area'; id: string; area: Area }
  | { kind: 'station'; id: string; station: Station }
  | { kind: 'place'; id: string; place: AreaPlace }

/** Compares normalized names. Lower is better; null means no match. */
function rank(names: string[], q: string): number | null {
  let best: number | null = null
  for (const n of names) {
    const at = n.indexOf(q)
    if (at < 0) continue
    const r = (at === 0 ? 0 : 10) + Math.min(9, n.length - q.length)
    if (best === null || r < best) best = r
  }
  return best
}

/** `places` are the area's other places, when the visitor has switched them on. Dishes are named in `lang`. */
export function suggest(ix: Indexed, text: string, lang: Lang, places: Iterable<AreaPlace> = []): Suggestion[] {
  // A trailing 駅/站/station is a hint, not part of the stored name.
  const stripped = text.trim().replace(/(駅|站|車站|\s+station)$/i, '')
  const q = normalize(stripped || text)
  if (!q) return []

  const plain = (names: (string | null)[]) => names.flatMap((n) => (n ? [normalize(n)] : []))
  const pick = <T,>(items: T[], names: (t: T) => string[], limit: number): T[] =>
    items
      .flatMap((item) => {
        const r = rank(names(item), q)
        return r === null ? [] : [{ item, r }]
      })
      .sort((a, b) => a.r - b.r)
      .slice(0, limit)
      .map((x) => x.item)

  const areas = pick(ix.data.areas, (a) => plain(Object.values(a.names)), 3)
  const stations = pick(ix.data.stations, (s) => plain([s.nameJa, s.nameZh, s.nameEn]), 4)
  const branches = pick(ix.data.branches, (b) => plain([b.nameJa, b.nameJa + (b.branchJa ?? ''), b.nameZh, b.nameEn]), 6)
  const others = pick([...places], haystack, 6)

  const dishes = new Map<string, { dish: Dish; branches: Set<string> }>()
  for (const b of ix.data.branches) {
    for (const d of b.dishes) {
      const key = normalize(dishName(d, lang).main)
      const entry = dishes.get(key) ?? { dish: d, branches: new Set<string>() }
      entry.branches.add(b.id)
      dishes.set(key, entry)
    }
  }
  const dishHits = pick([...dishes.values()], (d) => plain([d.dish.nameJa, d.dish.nameZh, d.dish.nameEn]), 4)

  return [
    ...areas.map((area): Suggestion => ({ kind: 'area', id: `area-${area.id}`, area })),
    ...stations.map((station): Suggestion => ({ kind: 'station', id: `station-${station.id}`, station })),
    ...branches.map((branch): Suggestion => ({ kind: 'branch', id: `branch-${branch.id}`, branch })),
    ...dishHits.map(({ dish }, i): Suggestion => {
      const label = dishName(dish, lang).main
      return { kind: 'dish', id: `dish-${i}`, dish, label, count: ix.data.branches.filter((b) => matchesText(b, label)).length }
    }),
    ...others.map((place): Suggestion => ({ kind: 'place', id: `place-${place.id}`, place })),
  ]
}
