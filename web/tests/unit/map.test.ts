import type { FeatureCollection, Point } from 'geojson'
import type { Map as MapLibreMap } from 'maplibre-gl'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { fixture } from '../fixtures/dataset'
import { pinSpots } from '../../src/lib/geo'
import { addOverlays, syncPlaces } from '../../src/map/overlays'
import { CATEGORIES } from '../../src/types'

/** Images take a moment to decode. By then the visitor may have changed the theme, and with it the map style. */
describe('overlays for a style that may be outdated', () => {
  afterEach(() => vi.unstubAllGlobals())

  function setup() {
    let decoded = () => {}
    const wait = new Promise<void>((resolve) => { decoded = resolve })
    vi.stubGlobal('Image', class { src = ''; decode = () => wait })
    const map = { setMissingStyleImageResolver: vi.fn(), hasImage: () => false, addImage: vi.fn(), getSource: () => undefined, addSource: vi.fn(), addLayer: vi.fn() }
    return { map, decoded, add: (current: () => boolean) => addOverlays(map as unknown as MapLibreMap, false, true, current) }
  }

  it('adds the images and layers while the style is current', async () => {
    const { map, decoded, add } = setup()
    const done = add(() => true)
    decoded()
    expect(await done).toBe(true)
    expect(map.addImage).toHaveBeenCalledTimes(CATEGORIES.length * 2 + 1)
    expect(map.addLayer).toHaveBeenCalled()
  })
  it('adds nothing once the style has been replaced', async () => {
    const { map, decoded, add } = setup()
    let current = true
    const done = add(() => current)
    current = false
    decoded()
    expect(await done).toBe(false)
    for (const f of [map.addImage, map.addSource, map.addLayer]) expect(f).not.toHaveBeenCalled()
  })
})

describe('ordinary pins', () => {
  it('are drawn at their own spots when two places have one address', () => {
    const [first, second] = fixture.branches
    if (!first || !second) throw new Error('the fixture needs two branches')
    const pair = [first, { ...second, lat: first.lat, lng: first.lng }]
    const setData = vi.fn<(data: FeatureCollection<Point>) => void>()
    syncPlaces({ getSource: () => ({ setData }) } as unknown as MapLibreMap, pair, pinSpots(pair))
    const drawn = setData.mock.calls[0]?.[0].features.map((f) => f.geometry.coordinates.join())
    expect(new Set(drawn).size).toBe(2)
  })
})
