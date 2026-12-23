import type { Map as MapLibreMap } from 'maplibre-gl'
import { categoryColor } from '../config'
import { CATEGORIES, type Category } from '../types'
import { GLYPHS } from './glyphs'

const RATIO = 3

const glyph = (c: Category, color: string, size: number, at: [number, number]) => {
  const k = size / 24
  return `<g transform="translate(${at[0] - size / 2} ${at[1] - size / 2}) scale(${k})" fill="none" stroke="${color}" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="${GLYPHS[c]}"/></g>`
}

/** Ring marker, after the station numbering rings on Tokyo railway maps. */
function pinSvg(c: Category, dark: boolean) {
  const face = dark ? '#24211D' : '#FFFDF8'
  const ink = dark ? '#F1ECE1' : '#1E1C19'
  const halo = dark ? '#191816' : '#FFFFFF'
  return svg(34, 34, `<circle cx="17" cy="17" r="16" fill="${halo}" fill-opacity=".9"/><circle cx="17" cy="17" r="13.2" fill="${face}" stroke="${categoryColor(c)}" stroke-width="3"/>${glyph(c, ink, 16, [17, 17])}`)
}

/** Drop-shaped marker. The plain one, for places nobody recommended, stays clear of the accent colour. */
function selectedSvg(c: Category, dark: boolean, plain = false) {
  const halo = dark ? '#191816' : '#FFFFFF'
  const fill = plain ? (dark ? '#B5AD9F' : '#5D574E') : '#C8371B'
  return svg(52, 62, `<g fill="${halo}" stroke="${halo}" stroke-width="4" stroke-linejoin="round"><path d="M26 59L15 44h22z"/><circle cx="26" cy="26" r="22"/></g><g fill="${fill}"><path d="M26 59L15 44h22z"/><circle cx="26" cy="26" r="22"/></g>${glyph(c, plain && dark ? '#191816' : '#FFFFFF', 28, [26, 26])}`)
}

const svg = (w: number, h: number, body: string) =>
  `<svg xmlns="http://www.w3.org/2000/svg" width="${w * RATIO}" height="${h * RATIO}" viewBox="0 0 ${w} ${h}">${body}</svg>`

async function raster(source: string): Promise<HTMLImageElement> {
  const img = new Image()
  img.src = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(source)}`
  await img.decode()
  return img
}

export async function addPinImages(map: MapLibreMap, dark: boolean, current: () => boolean) {
  const jobs = CATEGORIES.flatMap((c): [string, string][] => [
    [`pin-${c}`, pinSvg(c, dark)],
    [`sel-${c}`, selectedSvg(c, dark)],
  ])
  jobs.push(['sel-area', selectedSvg('other', dark, true)])
  await Promise.all(jobs.map(async ([id, source]) => {
    const img = await raster(source)
    if (current() && !map.hasImage(id)) map.addImage(id, img, { pixelRatio: RATIO })
  }))
}

/** Cluster badges are drawn locally so they never depend on a remote font. */
export function clusterImage(count: string, dark: boolean): ImageData | null {
  const size = count.length > 2 ? 44 : count.length > 1 ? 38 : 34
  const canvas = document.createElement('canvas')
  canvas.width = canvas.height = size * RATIO
  const g = canvas.getContext('2d')
  if (!g) return null
  g.scale(RATIO, RATIO)
  g.beginPath()
  g.arc(size / 2, size / 2, size / 2 - 1, 0, Math.PI * 2)
  g.fillStyle = dark ? '#191816' : '#FFFFFF'
  g.fill()
  g.beginPath()
  g.arc(size / 2, size / 2, size / 2 - 3, 0, Math.PI * 2)
  g.fillStyle = dark ? '#F1ECE1' : '#1E1C19'
  g.fill()
  g.fillStyle = dark ? '#191816' : '#FFFFFF'
  g.font = '700 14px "Helvetica Neue", Arial, sans-serif'
  g.textAlign = 'center'
  g.textBaseline = 'middle'
  g.fillText(count, size / 2, size / 2 + 0.5)
  return g.getImageData(0, 0, canvas.width, canvas.height)
}
