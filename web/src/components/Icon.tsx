import type { ReactNode } from 'react'
import { categoryColor } from '../config'
import { GLYPHS } from '../map/glyphs'
import type { Category } from '../types'

const PATHS = {
  search: 'M10.5 17a6.5 6.5 0 1 0 0-13 6.5 6.5 0 0 0 0 13zM15.5 15.5L20.5 20.5',
  close: 'M5.5 5.5l13 13M18.5 5.5l-13 13',
  back: 'M14.5 5l-7 7 7 7',
  up: 'M5 15l7-7 7 7',
  down: 'M5 9l7 7 7-7',
  menu: 'M4 7h16M4 12h16M4 17h16',
  filter: 'M4 7h9M17 7h3M4 17h3M11 17h9M15 9.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5zM9 19.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5z',
  locate: 'M12 18.5a6.5 6.5 0 1 0 0-13 6.5 6.5 0 0 0 0 13zM12 2.5v5M12 16.5v5M2.5 12h5M16.5 12h5',
  heat: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 17a5 5 0 1 0 0-10 5 5 0 0 0 0 10zM12 13.2a1.2 1.2 0 1 0 0-2.4 1.2 1.2 0 0 0 0 2.4z',
  bookmark: 'M6.5 3.5h11v17L12 16l-5.5 4.5z',
  share: 'M12 15V3.5M7.5 7.5L12 3l4.5 4.5M6 11.5H4.5v9h15v-9H18',
  external: 'M13.5 4.5h6v6M19.5 4.5L11 13M17 14v5.5H4.5V7H10',
  play: 'M7.5 4.5l12 7.5-12 7.5z',
  plus: 'M12 5v14M5 12h14',
  minus: 'M5 12h14',
  check: 'M4.5 12.5l5 5 10-11',
  copy: 'M8.5 8.5h11v11h-11zM15.5 8.5v-4h-11v11h4',
  walk: 'M13 5.5a1.8 1.8 0 1 0 0-3.6 1.8 1.8 0 0 0 0 3.6zM8.5 21.5l3-6.5 3 2.5 1 4M11.5 15l1.3-6.5-4 1.5-1 3.5M12.8 8.5l2.2 3 3 1',
  station: 'M7 3.5h10a2 2 0 0 1 2 2v9a2.5 2.5 0 0 1-2.5 2.5h-9A2.5 2.5 0 0 1 5 14.5v-9a2 2 0 0 1 2-2zM5 11h14M8.5 14h.01M15.5 14h.01M8 17l-2 3.5M16 17l2 3.5',
  dish: 'M3.5 12h17c0 4-3 7-6 7h-5c-3 0-6-3-6-7zM9 8.5c-1-1.3 1-2.2 0-4M14 8.5c-1-1.3 1-2.2 0-4',
  globe: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM3 12h18M12 3c-5 5-5 13 0 18M12 3c5 5 5 13 0 18',
  // Simple stand-ins for the platforms' own marks.
  tiktok: 'M13.5 3.5v11.7a4 4 0 1 1-4-4M13.5 3.5c.3 3 2.3 5 5.5 5.2',
  instagram: 'M8 3.5h8A4.5 4.5 0 0 1 20.5 8v8a4.5 4.5 0 0 1-4.5 4.5H8A4.5 4.5 0 0 1 3.5 16V8A4.5 4.5 0 0 1 8 3.5zM12 15.8a3.8 3.8 0 1 0 0-7.6 3.8 3.8 0 0 0 0 7.6zM16.9 7.1h.01',
  youtube: 'M6 5.5h12a3 3 0 0 1 3 3v7a3 3 0 0 1-3 3H6a3 3 0 0 1-3-3v-7a3 3 0 0 1 3-3zM10.3 9.2v5.6l4.7-2.8z',
  facebook: 'M16.5 3.5H15a4 4 0 0 0-4 4v13M7.5 11.5h8',
  trash: 'M4.5 6.5h15M9 6.5v-3h6v3M6.5 6.5l1 14h9l1-14',
} as const
export type IconName = keyof typeof PATHS

export function Icon({ name, size = 20, fill = false }: { name: IconName; size?: number; fill?: boolean }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill={fill ? 'currentColor' : 'none'} stroke="currentColor"
      strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" className="shrink-0">
      <path d={PATHS[name]} />
    </svg>
  )
}

/** The same numbering-ring mark used for the map pins. */
export function CategoryRing({ category, size = 40 }: { category: Category; size?: number }): ReactNode {
  return (
    <svg width={size} height={size} viewBox="0 0 40 40" aria-hidden="true" className="shrink-0">
      <circle cx="20" cy="20" r="17.8" strokeWidth="3.6" style={{ fill: 'var(--c-raised)', stroke: categoryColor(category) }} />
      <g transform="translate(9 9) scale(.9167)" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
        <path d={GLYPHS[category]} />
      </g>
    </svg>
  )
}
