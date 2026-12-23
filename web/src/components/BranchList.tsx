import { memo, useEffect, useRef } from 'react'
import { formatDistance, formatYen, placeName } from '../i18n'
import type { Result } from '../lib/filters'
import type { OpenState } from '../lib/hours'
import { useApp } from '../store/app'
import { useT } from '../store/prefs'
import { useSaved } from '../store/saved'
import type { Branch } from '../types'
import { CategoryRing, Icon } from './Icon'
import { ReelLinks } from './Reels'

export function SaveButton({ branch }: { branch: Branch }) {
  const { t, lang } = useT()
  const saved = useSaved((s) => branch.id in s.places)
  const name = placeName(branch, lang).main
  const toggle = () => {
    const store = useSaved.getState()
    if (!saved) {
      store.save(branch.id, branch.nameJa)
      return
    }
    const gone = store.remove(branch.id)
    if (gone) useApp.getState().notify('removedToast', { name }, () => useSaved.getState().restore(gone))
  }
  return (
    <button type="button" onClick={toggle} aria-pressed={saved} className={`icon-btn ${saved ? 'text-accent' : 'text-ink2'}`}
      aria-label={t(saved ? 'unsavePlace' : 'savePlace', { name })}>
      <Icon name="bookmark" fill={saved} />
    </button>
  )
}

interface RowProps { result: Result; state: OpenState | undefined; selected: boolean; note?: string | undefined }

const Row = memo(function Row({ result: { branch: b, distance }, state, selected, note }: RowProps) {
  const { t, lang } = useT()
  const ix = useApp((s) => s.ix)
  const ref = useRef<HTMLLIElement>(null)
  const { select, set } = useApp.getState()
  const name = placeName(b, lang)
  const area = b.areaId ? ix?.areas.get(b.areaId)?.names[lang] : null
  const from = ix?.recommenders.get(b.id)

  useEffect(() => {
    if (selected) ref.current?.scrollIntoView({ block: 'nearest' })
  }, [selected])

  return (
    // The rings sit on one line, like stops on a route diagram.
    <li ref={ref} className={`group relative [contain-intrinsic-size:auto_136px] [content-visibility:auto] before:absolute before:inset-y-0 before:left-[35px] before:w-0.5 before:bg-line first:before:top-6 last:before:bottom-[calc(100%-2rem)] desk:before:left-[39px] ${selected ? 'bg-sunk' : 'hover:bg-raised'}`}
      onMouseEnter={() => set({ hovered: b.id })} onMouseLeave={() => set({ hovered: null })}>
      <div className="flex items-start pr-1.5 pl-4 desk:pl-5">
        <button type="button" data-branch={b.id} className="flex min-w-0 flex-1 gap-3.5 pt-3 pb-1 text-left -outline-offset-2!" aria-current={selected || undefined}
          onClick={() => select(b.id)} onFocus={(e) => { if (e.target.matches(':focus-visible')) set({ hovered: b.id }) }} onBlur={() => set({ hovered: null })}>
          <span className="relative"><CategoryRing category={b.category} /></span>
          <span className="min-w-0 flex-1">
            <span lang={name.mainLang} className="block text-[17px] leading-snug font-bold">
              {name.main}{name.branch && <span className="ml-1.5 text-[13px] font-medium text-ink2">{name.branch}</span>}
            </span>
            {name.other && <span lang={name.otherLang} className="block truncate text-[14px] leading-snug text-ink2">{name.other}</span>}
            <span className="tnum mt-1 flex flex-wrap gap-x-2.5 text-[13px] text-ink2">
              <span className="text-ink">{t(`cat_${b.category}`)}</span>
              {distance !== null && <span className="font-semibold text-ink">{t('straightShort', { d: formatDistance(distance) })}</span>}
              {area && <span>{area}</span>}
              {b.price && <span>{t('priceFrom', { a: formatYen(b.price.minJpy) })}</span>}
              {state && state !== 'unknown' && <span className={state === 'open' ? 'font-semibold text-open' : ''}>{t(state)}</span>}
              <span>{t('recommendedBy', { n: from?.creators.length ?? 0 })}</span>
            </span>
            {note && <span className="mt-1.5 block border-l-2 border-accent pl-2 text-[13px] whitespace-pre-line">{note}</span>}
          </span>
        </button>
        <span className="pt-1.5"><SaveButton branch={b} /></span>
      </div>
      <ReelLinks branch={b} />
    </li>
  )
})

interface Props { results: Result[]; states: ReadonlyMap<string, OpenState> | null; notes?: Record<string, { note: string }> }
export function BranchList({ results, states, notes }: Props) {
  const selected = useApp((s) => s.selected)
  return (
    <ul className="pb-3">
      {results.map((r) => (
        <Row key={r.branch.id} result={r} state={states?.get(r.branch.id)} selected={selected === r.branch.id} note={notes?.[r.branch.id]?.note || undefined} />
      ))}
    </ul>
  )
}
