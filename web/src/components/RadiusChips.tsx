import { RADII_M } from '../config'
import { stationLabel } from '../i18n'
import { originPoint, useApp } from '../store/app'
import { useT } from '../store/prefs'

export function useOriginName(): string | null {
  const { t, lang } = useT()
  const origin = useApp((s) => s.origin)
  const ix = useApp((s) => s.ix)
  if (!origin) return null
  if (origin.kind === 'user') return t('myLocation')
  if (origin.kind === 'area') return ix?.areas.get(origin.id)?.names[lang] ?? null
  const station = ix?.stations.get(origin.id)
  return station ? stationLabel(station, lang, t) : null
}

export function RadiusChips() {
  const { t } = useT()
  const radius = useApp((s) => s.filters.radius)
  const setFilters = useApp((s) => s.setFilters)
  const choose = (r: number | null) => {
    setFilters({ radius: r, ...(r !== null && { bounds: null }) })
    const app = useApp.getState()
    const at = originPoint(app)
    if (r !== null && at) app.move({ kind: 'radius', at, metres: r })
  }
  return (
    <div className="no-bar flex gap-1.5 overflow-x-auto" role="radiogroup" aria-label={t('radius')}>
      {[null, ...RADII_M].map((r) => (
        <button key={r ?? 'any'} type="button" role="radio" aria-checked={radius === r} className="chip tnum"
          onClick={() => choose(r)}>
          <span>{r === null ? t('radiusAny') : r < 1000 ? `${r} m` : `${r / 1000} km`}</span>
        </button>
      ))}
    </div>
  )
}
