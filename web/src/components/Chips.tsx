import { useMemo } from 'react'
import { categoryColor } from '../config'
import { activeFilterCount } from '../lib/filters'
import { useApp } from '../store/app'
import { useT } from '../store/prefs'
import type { Category } from '../types'
import { Icon } from './Icon'

/** Categories present in the data, most common first, with "other" last. */
export function useCategories(): Category[] {
  const ix = useApp((s) => s.ix)
  const area = useApp((s) => (s.areaOn ? s.area : null))
  return useMemo(() => {
    const n = new Map<Category, number>()
    for (const b of ix?.data.branches ?? []) {
      for (const c of new Set([b.category, ...b.secondaryCategories])) n.set(c, (n.get(c) ?? 0) + 1)
    }
    for (const c of area?.categories ?? []) if (!n.has(c)) n.set(c, 0)
    return [...n].sort((a, b) => Number(a[0] === 'other') - Number(b[0] === 'other') || b[1] - a[1]).map(([c]) => c)
  }, [ix, area])
}

export function CategoryChip({ category }: { category: Category }) {
  const { t } = useT()
  const on = useApp((s) => s.filters.categories.includes(category))
  const toggle = () => {
    const { filters, setFilters } = useApp.getState()
    setFilters({ categories: on ? filters.categories.filter((c) => c !== category) : [...filters.categories, category] })
  }
  return (
    <button type="button" className="chip" aria-pressed={on} onClick={toggle}>
      <span><i className="size-2.5 rounded-full border-[2.5px]" style={{ borderColor: categoryColor(category) }} />{t(`cat_${category}`)}</span>
    </button>
  )
}

export function QuickChips() {
  const { t } = useT()
  const filters = useApp((s) => s.filters)
  const { set, setFilters } = useApp.getState()
  const n = activeFilterCount(filters)
  return (
    <div className="no-bar flex gap-1.5 overflow-x-auto overscroll-x-contain" role="group" aria-label={t('filters')}>
      <button type="button" className="chip" aria-label={n ? t('filtersActive', { n }) : t('filters')} aria-haspopup="dialog" onClick={(e) => { e.currentTarget.focus(); set({ dialog: 'filters' }) }}>
        <span className="font-semibold!"><Icon name="filter" size={18} />{t('filters')}
          {n > 0 && <b className="tnum -mr-1 min-w-5 rounded bg-accent px-1 text-center text-[12px] leading-5 text-on-accent">{n}</b>}
        </span>
      </button>
      <button type="button" className="chip" aria-pressed={filters.openNow} onClick={() => setFilters({ openNow: !filters.openNow })}>
        <span>{t('openNow')}</span>
      </button>
      {useCategories().map((c) => <CategoryChip key={c} category={c} />)}
    </div>
  )
}
