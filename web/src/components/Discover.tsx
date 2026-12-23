import type { ReactNode } from 'react'
import { activeFilterCount, type AreaOutcome, type Outcome, type Sort } from '../lib/filters'
import type { OpenState } from '../lib/hours'
import { originPoint, useApp } from '../store/app'
import { useT } from '../store/prefs'
import { AreaPlaces, AreaSwitch } from './Area'
import { BranchList } from './BranchList'
import { Icon } from './Icon'
import { RadiusChips, useOriginName } from './RadiusChips'

export function Message({ title, hint, children }: { title: string; hint?: string; children?: ReactNode }) {
  return (
    <div className="px-5 py-10 text-center" role="status">
      <p className="text-[17px] font-bold">{title}</p>
      {hint && <p className="mx-auto mt-1 max-w-[32ch] text-[14px] text-ink2">{hint}</p>}
      {children && <div className="mt-4 flex justify-center gap-2">{children}</div>}
    </div>
  )
}

function Skeleton() {
  const { t } = useT()
  return (
    <div role="status" aria-label={t('loading')} className="animate-pulse px-5 pt-1">
      {[0, 1, 2, 3, 4].map((i) => (
        <div key={i} className="flex gap-3.5 py-3">
          <div className="size-10 rounded-full border-4 border-line" />
          <div className="flex-1 space-y-2 pt-1"><div className="h-4 w-2/5 rounded-sm bg-line" /><div className="h-3 w-3/5 rounded-sm bg-line" /></div>
        </div>
      ))}
    </div>
  )
}

interface Props { outcome: Outcome; area: AreaOutcome | null; states: ReadonlyMap<string, OpenState> | null; hours: { loading: boolean; failed: boolean; retry: () => void } }

export function Discover({ outcome, area, states, hours }: Props) {
  const { t } = useT()
  const status = useApp((s) => s.status)
  const total = useApp((s) => s.ix?.data.branches.length ?? 0)
  const skipped = useApp((s) => s.skipped)
  const filters = useApp((s) => s.filters)
  const { load, setFilters, clearFilters, clearOrigin, notify } = useApp.getState()
  const hasOrigin = useApp((s) => originPoint(s) !== null)
  const originName = useOriginName()

  if (status === 'loading') return <Skeleton />
  if (status === 'error') {
    return <Message title={t('loadFailed')} hint={t('loadFailedHint')}><button type="button" className="btn btn-main" onClick={() => void load()}>{t('retry')}</button></Message>
  }
  if (total === 0) return <Message title={t('emptyData')} hint={t('emptyDataHint')} />

  const changeSort = (sort: Sort) => {
    if (sort === 'distance' && !hasOrigin) notify('sortNeedsPlace')
    else setFilters({ sort })
  }
  const waiting = filters.openNow && hours.loading

  return (
    <>
      <div className="flex min-h-11 items-center justify-between gap-3 px-4 desk:px-5">
        <p className="tnum text-[14px] font-semibold" role="status">{waiting ? t('hoursLoading') : area ? t('countBoth', { n: outcome.results.length, m: area.results.length }) : t('countPlaces', { n: outcome.results.length })}</p>
        <label className="relative flex items-center text-[14px] text-ink2">
          <span className="sr-only">{t('sort')}</span>
          <select className="h-11 appearance-none bg-transparent pr-6 text-right text-[14px]! font-semibold text-ink" value={hasOrigin ? filters.sort : 'recommended'}
            onChange={(e) => changeSort(e.target.value as Sort)}>
            <option value="recommended">{t('sortRecommended')}</option>
            <option value="distance">{t('sortDistance')}</option>
          </select>
          <span className="pointer-events-none absolute right-0"><Icon name="down" size={16} /></span>
        </label>
      </div>
      <AreaSwitch found={waiting ? 0 : (area?.results.length ?? 0)} />
      {originName && (
        <div className="px-4 desk:px-5">
          <div className="flex items-center justify-between text-[13px] text-ink2">
            <span>{t('radiusFrom', { name: originName })}</span>
            <button type="button" className="icon-btn -mr-3" aria-label={`${t('clear')} ${originName}`}
              onClick={clearOrigin}><Icon name="close" size={16} /></button>
          </div>
          <div className="-mt-2"><RadiusChips /></div>
        </div>
      )}
      {(filters.bounds || filters.text) && (
        <div className="flex flex-wrap gap-1.5 px-4 desk:px-5">
          {filters.text && <Applied label={filters.text} onClear={() => setFilters({ text: '' })} />}
          {filters.bounds && <Applied label={t('filterHere')} onClear={() => setFilters({ bounds: null })} />}
        </div>
      )}
      {filters.openNow && hours.failed && (
        <p className="mx-4 mb-2 text-[13px] desk:mx-5" role="alert">{t('hoursFailed')} <button type="button" className="link min-h-11 font-semibold" onClick={hours.retry}>{t('retry')}</button></p>
      )}
      {!waiting && outcome.unknownHours + outcome.unknownPrice + outcome.unknownAudience > 0 && (
        <div className="mx-4 mb-2 border-l-2 border-line pl-2.5 text-[13px] text-ink2 desk:mx-5">
          {outcome.unknownHours > 0 && <p>{t('unknownHours', { n: outcome.unknownHours })}</p>}
          {outcome.unknownPrice > 0 && <p>{t('unknownPrice', { n: outcome.unknownPrice })}</p>}
          {outcome.unknownAudience > 0 && <p>{t('unknownAudience', { n: outcome.unknownAudience })}</p>}
        </div>
      )}
      {area && !waiting && <h2 className="px-4 pt-2 text-[15px] font-bold desk:px-5">{t('areaRecommended')} <span className="tnum font-medium text-ink2">{outcome.results.length}</span></h2>}
      {waiting ? <Skeleton /> : outcome.results.length > 0 ? <BranchList results={outcome.results} states={states} />
        : area && area.results.length > 0 ? <p className="px-4 pb-3 text-[14px] desk:px-5">{t('emptyResults')}</p> : (
        <Message title={t('emptyResults')} hint={t('emptyResultsHint')}>
          {activeFilterCount(filters) > 0 && <button type="button" className="btn" onClick={clearFilters}>{t('clearAll')}</button>}
        </Message>
      )}
      {area && !waiting && <AreaPlaces outcome={area} states={states} />}
      {skipped > 0 && <p className="px-5 pb-4 text-[13px] text-ink2">{t('skipped', { n: skipped })}</p>}
    </>
  )
}

function Applied({ label, onClear }: { label: string; onClear: () => void }) {
  const { t } = useT()
  return (
    <button type="button" className="chip" onClick={onClear} aria-label={`${t('clear')} ${label}`}>
      <span className="border-ink!">{label}<Icon name="close" size={14} /></span>
    </button>
  )
}
