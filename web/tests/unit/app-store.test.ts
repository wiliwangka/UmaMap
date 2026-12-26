import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { indexDataset } from '../../src/data'
import { useApp } from '../../src/store/app'
import { fixture } from '../fixtures/dataset'

beforeEach(() => {
  vi.stubGlobal('location', { search: '' })
  useApp.setState({ ix: indexDataset(fixture) })
})
afterEach(() => vi.unstubAllGlobals())

const locateAt = (latitude: number, longitude: number) => {
  vi.stubGlobal('navigator', { geolocation: { getCurrentPosition: (ok: (p: unknown) => void) => ok({ coords: { latitude, longitude } }) } })
  useApp.getState().locate()
}

it('forgets the radius and distance order when a new fix is far from every place', () => {
  locateAt(35.66, 139.7)
  useApp.getState().setFilters({ radius: 500 })
  expect(useApp.getState()).toMatchObject({ geo: 'ok', filters: { sort: 'distance', radius: 500 } })
  locateAt(49.28, -123.12)
  expect(useApp.getState()).toMatchObject({ geo: 'outside', origin: null, user: null, filters: { sort: 'recommended', radius: null } })
})

it('believes a position that arrives before the data', () => {
  useApp.setState({ ix: null })
  locateAt(34.69, 135.5)
  expect(useApp.getState()).toMatchObject({ geo: 'ok', user: { lat: 34.69 } })
})

it('leaves a chosen station alone when the visitor is far from every place', () => {
  useApp.setState({ origin: { kind: 'station', id: 'fixture-st' } })
  useApp.getState().setFilters({ radius: 1000, sort: 'distance' })
  locateAt(49.28, -123.12)
  expect(useApp.getState()).toMatchObject({ origin: { kind: 'station' }, filters: { sort: 'distance', radius: 1000 } })
})
