import { Component, lazy, Suspense, type ComponentType, type ReactNode } from 'react'
import type { MapViewProps } from '../map/MapView'
import { useT } from '../store/prefs'

const fresh = (): ComponentType<MapViewProps> => lazy(() => import('../map/MapView'))

export function MapMessage({ title, hint, children }: { title: string; hint: string; children?: ReactNode }) {
  return (
    <div role="status" className="flex h-1/2 flex-col items-center justify-end p-6 text-center desk:h-full desk:justify-center">
      <p className="text-[17px] font-bold">{title}</p>
      <p className="text-[14px] text-ink2">{hint}</p>
      {children && <div className="mt-3">{children}</div>}
    </div>
  )
}

function Failed({ again, onRetry }: { again: boolean; onRetry: () => void }) {
  const { t } = useT()
  return (
    <MapMessage title={t('mapFailed')} hint={t('mapNoWebglHint')}>
      <button type="button" className="btn btn-main" onClick={onRetry}>{t(again ? 'reloadPage' : 'retry')}</button>
    </MapMessage>
  )
}

function Loading() {
  const { t } = useT()
  return <p role="status" className="sr-only">{t('mapLoading')}</p>
}

/** Keeps a failed map download or crash away from the list, search and saved places. */
export class MapBoundary extends Component<MapViewProps, { failed: boolean; tries: number; View: ComponentType<MapViewProps> }> {
  override state = { failed: false, tries: 0, View: fresh() }

  static getDerivedStateFromError() {
    return { failed: true }
  }

  retry = () => {
    // Some browsers remember a failed module, and a new release renames it. Reloading solves both.
    if (this.state.tries > 0) location.reload()
    else this.setState({ failed: false, tries: 1, View: fresh() })
  }

  override render() {
    const { failed, tries, View } = this.state
    if (failed) return <Failed again={tries > 0} onRetry={this.retry} />
    return <Suspense fallback={<Loading />}><View {...this.props} /></Suspense>
  }
}
