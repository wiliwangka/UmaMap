import { useSaved } from '../store/saved'

/** True when a reload would drop saved places that exist only in memory. */
export function wouldLoseSaved(): boolean {
  const { persistent, places, lists } = useSaved.getState()
  return !persistent && (lists.length > 0 || Object.keys(places).length > 0)
}

/** Reloads now, or as soon as storage has recovered and holds everything. */
export async function reloadWhenSaved(reload: () => void): Promise<void> {
  await useSaved.getState().settled()
  if (!wouldLoseSaved()) {
    reload()
    return
  }
  const stop = useSaved.subscribe((s) => {
    if (!s.persistent) return
    stop()
    void reloadWhenSaved(reload)
  })
}

/** A new release takes over at once; the page follows with a reload when that is safe. */
export function registerServiceWorker(onFirstInstall: () => void) {
  if (!('serviceWorker' in navigator)) return
  let installed = navigator.serviceWorker.controller !== null
  let reloading = false
  navigator.serviceWorker.addEventListener('controllerchange', () => {
    if (!installed) {
      installed = true
      onFirstInstall()
    } else if (!reloading) {
      reloading = true
      void reloadWhenSaved(() => location.reload())
    }
  })
  navigator.serviceWorker.register('/sw.js').catch(() => undefined)
}
