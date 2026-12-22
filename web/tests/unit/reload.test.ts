import 'fake-indexeddb/auto'
import { beforeEach, expect, it, vi } from 'vitest'
import { registerServiceWorker, reloadWhenSaved } from '../../src/lib/reload'
import { useSaved } from '../../src/store/saved'

beforeEach(() => useSaved.setState({ persistent: true, places: {}, lists: [] }))
const place = { branchId: 'fixture-a', name: '試験', savedAt: '2026-12-01T00:00:00Z', lists: [], visited: false, note: '' }

it('reloads for a new version when everything is stored', async () => {
  const reload = vi.fn()
  await reloadWhenSaved(reload)
  expect(reload).toHaveBeenCalledOnce()
})

it('holds the reload until unsaved places are stored', async () => {
  useSaved.setState({ persistent: false, places: { 'fixture-a': place } })
  const reload = vi.fn()
  await reloadWhenSaved(reload)
  expect(reload).not.toHaveBeenCalled()
  useSaved.setState({ persistent: true })
  await vi.waitFor(() => expect(reload).toHaveBeenCalledOnce())
})

it.each([
  ['an update waits for unsaved places', {}, false],
  ['the first install only fills the cache', null, true],
])('%s', async (_name, controller, first) => {
  const worker = Object.assign(new EventTarget(), { controller, register: vi.fn().mockResolvedValue(undefined) })
  const reload = vi.fn()
  const onFirst = vi.fn()
  vi.stubGlobal('navigator', { serviceWorker: worker })
  vi.stubGlobal('location', { reload })
  useSaved.setState({ persistent: false, places: { 'fixture-a': place } })
  registerServiceWorker(onFirst)
  worker.dispatchEvent(new Event('controllerchange'))
  await useSaved.getState().settled()
  expect(onFirst).toHaveBeenCalledTimes(first ? 1 : 0)
  expect(reload).not.toHaveBeenCalled()
  useSaved.setState({ persistent: true })
  await new Promise((r) => setTimeout(r, 20))
  expect(reload).toHaveBeenCalledTimes(first ? 0 : 1)
  vi.unstubAllGlobals()
})

it('reloads once for an update that follows the first install, however often it is told', async () => {
  const worker = Object.assign(new EventTarget(), { controller: null, register: vi.fn().mockResolvedValue(undefined) })
  const reload = vi.fn()
  const onFirst = vi.fn()
  vi.stubGlobal('navigator', { serviceWorker: worker })
  vi.stubGlobal('location', { reload })
  registerServiceWorker(onFirst)
  worker.dispatchEvent(new Event('controllerchange'))
  await new Promise((r) => setTimeout(r, 20))
  expect(onFirst).toHaveBeenCalledOnce()
  expect(reload).not.toHaveBeenCalled()
  worker.dispatchEvent(new Event('controllerchange'))
  worker.dispatchEvent(new Event('controllerchange'))
  await new Promise((r) => setTimeout(r, 20))
  expect(onFirst).toHaveBeenCalledOnce()
  expect(reload).toHaveBeenCalledOnce()
  vi.unstubAllGlobals()
})
