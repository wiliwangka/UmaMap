import { useMemo, type ReactNode } from 'react'
import { BUDGETS_JPY } from '../config'
import { AUDIENCE_KEY, formatYen, languageName, type Key } from '../i18n'
import { availableModes, MODES, type AreaOutcome, type Mode, type Outcome } from '../lib/filters'
import { useApp } from '../store/app'
import { useT } from '../store/prefs'
import { AUDIENCES } from '../types'
import { CategoryChip, useCategories } from './Chips'
import { Dialog } from './Dialog'
import { RadiusChips, useOriginName } from './RadiusChips'

const MODE_KEY: Record<Mode, Key> = {
  trending: 'modeTrending', hidden: 'modeHidden', walkIn: 'modeWalkIn', solo: 'modeSolo', minimalJapanese: 'modeMinimalJapanese',
}

/** Places that a reel language needs before it can be chosen. */
const FEW = 3

function Section({ title, hint, children }: { title: string; hint?: ReactNode; children: ReactNode }) {
  return (
    <section className="border-b border-line py-4 first:pt-0 last:border-0 last:pb-0">
      <h3 className="h-sec mb-1">{title}</h3>
      {children}
      {hint && <p className="mt-1 text-[13px] text-ink2">{hint}</p>}
    </section>
  )
}

export function FilterDialog({ outcome, others }: { outcome: Outcome; others: AreaOutcome | null }) {
  const { t, lang } = useT()
  const ix = useApp((s) => s.ix)
  const filters = useApp((s) => s.filters)
  const { set, setFilters, clearFilters } = useApp.getState()
  const originName = useOriginName()
  const categories = useCategories()
  const audiences = useMemo(() => {
    const seen = new Set([...(ix?.recommenders.values() ?? [])].flatMap((r) => [...r.audiences]))
    return AUDIENCES.filter((a) => seen.has(a))
  }, [ix])
  // The most common first. A language of one or two places is not worth a button.
  const languages = useMemo(() => {
    const places = new Map<string, number>()
    for (const r of ix?.recommenders.values() ?? []) for (const l of r.languages) places.set(l, (places.get(l) ?? 0) + 1)
    return [...places].filter(([, n]) => n >= FEW).sort((a, b) => b[1] - a[1]).map(([l]) => l)
  }, [ix])
  const priced = ix?.data.branches.filter((b) => b.price).length ?? 0
  const modes = useMemo(() => (ix ? availableModes(ix) : new Set<Mode>()), [ix])
  const unknownHours = outcome.unknownHours + (others?.unknownHours ?? 0)
  const close = () => set({ dialog: null })

  return (
    <Dialog title={t('filters')} onClose={close} footer={
      <>
        <button type="button" className="btn" onClick={clearFilters}>{t('clearAll')}</button>
        <button type="button" className="btn btn-main flex-1" onClick={close}>{t('showResults', { n: outcome.results.length + (others?.results.length ?? 0) })}</button>
      </>
    }>
      <Section title={t('hours')} hint={filters.openNow && unknownHours > 0 ? t('unknownHours', { n: unknownHours }) : t('openNowHint')}>
        <button type="button" className="chip" aria-pressed={filters.openNow} onClick={() => setFilters({ openNow: !filters.openNow })}>
          <span>{t('openNow')}</span>
        </button>
      </Section>
      <Section title={t('categories')}>
        <div className="flex flex-wrap gap-x-1.5">{categories.map((c) => <CategoryChip key={c} category={c} />)}</div>
      </Section>
      {languages.length > 1 && (
        <Section title={t('reelLanguages')} hint={t('reelLanguagesHint')}>
          <div className="flex flex-wrap gap-x-1.5">
            {languages.map((l) => {
              const on = filters.languages.includes(l)
              return (
                <button key={l} type="button" className="chip" aria-pressed={on}
                  onClick={() => setFilters({ languages: on ? filters.languages.filter((x) => x !== l) : [...filters.languages, l] })}>
                  <span>{languageName(l, lang) ?? l.toUpperCase()}</span>
                </button>
              )
            })}
          </div>
        </Section>
      )}
      <Section title={t('radius')} hint={originName ? t('radiusFrom', { name: originName }) : t('radiusNeedsPlace')}>
        {originName && <RadiusChips />}
      </Section>
      <Section title={t('budget')} hint={priced === 0 ? t('budgetNone')
        : filters.budget !== null && outcome.unknownPrice > 0 ? t('unknownPrice', { n: outcome.unknownPrice }) : t('budgetHint', { n: priced })}>
        {priced > 0 && (
          <div className="flex flex-wrap gap-x-1.5" role="radiogroup" aria-label={t('budget')}>
            {[null, ...BUDGETS_JPY].map((b) => (
              <button key={b ?? 'any'} type="button" role="radio" aria-checked={filters.budget === b} className="chip tnum" onClick={() => setFilters({ budget: b })}>
                <span>{b === null ? t('budgetAny') : t('budgetUpTo', { n: formatYen(b) })}</span>
              </button>
            ))}
          </div>
        )}
      </Section>
      {audiences.length > 0 && (
        <Section title={t('audience')} hint={outcome.unknownAudience > 0 ? t('unknownAudience', { n: outcome.unknownAudience }) : undefined}>
          <div className="flex flex-wrap gap-x-1.5">
            {audiences.map((a) => {
              const on = filters.audiences.includes(a)
              return (
                <button key={a} type="button" className="chip" aria-pressed={on}
                  onClick={() => setFilters({ audiences: on ? filters.audiences.filter((x) => x !== a) : [...filters.audiences, a] })}>
                  <span>{t(AUDIENCE_KEY[a])}</span>
                </button>
              )
            })}
          </div>
        </Section>
      )}
      <Section title={t('modes')} hint={modes.size < MODES.length ? t('modesNotEnough') : undefined}>
        <div className="flex flex-wrap gap-x-1.5">
          {[...MODES].sort((a, b) => Number(modes.has(b)) - Number(modes.has(a))).map((m) => {
            const on = filters.modes.includes(m)
            return (
              <button key={m} type="button" className="chip" disabled={!modes.has(m)} aria-pressed={modes.has(m) ? on : undefined}
                onClick={() => setFilters({ modes: on ? filters.modes.filter((x) => x !== m) : [...filters.modes, m] })}>
                <span>{t(MODE_KEY[m])}</span>
              </button>
            )
          })}
        </div>
      </Section>
    </Dialog>
  )
}
