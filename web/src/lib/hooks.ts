import { useCallback, useEffect, useState, useSyncExternalStore } from 'react'
import { usePrefs } from '../store/prefs'
import { loadHours } from './hours'

export function useMedia(query: string): boolean {
  const subscribe = useCallback((notify: () => void) => {
    const m = window.matchMedia(query)
    m.addEventListener('change', notify)
    return () => m.removeEventListener('change', notify)
  }, [query])
  return useSyncExternalStore(subscribe, () => window.matchMedia(query).matches)
}

export const useDesktop = () => useMedia('(min-width: 900px)')

export function useDark(): boolean {
  const theme = usePrefs((s) => s.theme)
  const system = useMedia('(prefers-color-scheme: dark)')
  return theme === 'system' ? system : theme === 'dark'
}

type HoursModule = Awaited<ReturnType<typeof loadHours>>

/** Loads the opening-hours parser only while `needed` is true. */
export function useHours(needed: boolean) {
  const [mod, setMod] = useState<HoursModule | null>(null)
  const [failed, setFailed] = useState(false)
  const [attempt, setAttempt] = useState(0)
  useEffect(() => {
    if (!needed || mod) return
    let live = true
    loadHours().then(
      (m) => live && setMod(m),
      () => live && setFailed(true),
    )
    return () => {
      live = false
    }
  }, [needed, mod, attempt])
  const retry = useCallback(() => {
    setFailed(false)
    setAttempt((n) => n + 1)
  }, [])
  return { mod, failed, retry }
}

/** Current time, refreshed each minute so open and closed states do not go stale. */
export function useNow(): Date {
  const [now, setNow] = useState(() => new Date())
  useEffect(() => {
    const id = setInterval(() => setNow(new Date()), 60_000)
    return () => clearInterval(id)
  }, [])
  return now
}
