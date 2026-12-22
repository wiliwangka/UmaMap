import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { registerSW } from 'virtual:pwa-register'
import { App } from './App'
import { DATA_URL } from './config'
// Loaded here, not with the map chunk, so a map retry never comes back unstyled.
import 'maplibre-gl/dist/maplibre-gl.css'
import './styles.css'

const root = document.getElementById('root')
if (!root) throw new Error('#root is missing')
createRoot(root).render(<StrictMode><App /></StrictMode>)

if (import.meta.env.PROD) {
  const firstVisit = !navigator.serviceWorker?.controller
  registerSW({ immediate: true })
  // The first visit loads data before the worker exists, so ask once more to fill its cache.
  if (firstVisit) {
    navigator.serviceWorker?.addEventListener('controllerchange', () => void fetch(DATA_URL).catch(() => undefined), { once: true })
  }
}
