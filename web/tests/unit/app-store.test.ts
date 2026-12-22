import { afterEach, expect, it, vi } from 'vitest'
import { useApp } from '../../src/store/app'

afterEach(() => vi.unstubAllGlobals())

const locateAt = (latitude: number, longitude: number) => {
  vi.stubGlobal('navigator', { geolocation: { getCurrentPosition: (ok: (p: unknown) => void) => ok({ coords: { latitude, longitude } }) } })
  useApp.getState().locate()
}

it('forgets the radius and distance order when a new fix is outside Tokyo', () => {
  vi.stubGlobal('location', { search: '' })
  locateAt(35.66, 139.7)
  useApp.getState().setFilters({ radius: 500 })
  expect(useApp.getState()).toMatchObject({ geo: 'ok', filters: { sort: 'distance', radius: 500 } })
  locateAt(49.28, -123.12)
  expect(useApp.getState()).toMatchObject({ geo: 'outside', origin: null, user: null, filters: { sort: 'recommended', radius: null } })
})

it('leaves a chosen station alone when the visitor is outside Tokyo', () => {
  useApp.setState({ origin: { kind: 'station', id: 'fixture-st' } })
  useApp.getState().setFilters({ radius: 1000, sort: 'distance' })
  locateAt(49.28, -123.12)
  expect(useApp.getState()).toMatchObject({ origin: { kind: 'station' }, filters: { sort: 'distance', radius: 1000 } })
})
