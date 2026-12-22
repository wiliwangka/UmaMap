import { useSaved } from '../store/saved'
import { exportSaved } from './saved'

export function downloadSaved() {
  const { places, lists } = useSaved.getState()
  const url = URL.createObjectURL(new Blob([exportSaved({ places: Object.values(places), lists })], { type: 'application/json' }))
  const a = document.createElement('a')
  a.href = url
  a.download = `umamap-saved-${new Date().toISOString().slice(0, 10)}.json`
  a.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
