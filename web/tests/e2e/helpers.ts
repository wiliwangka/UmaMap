import { expect, test as base, type Page } from '@playwright/test'
import { fixture } from '../fixtures/dataset'

export { expect }

/** Synthetic data, and a stub in place of the tile host so tests do not lean on a public service. */
export const blank = { version: 8, sources: {}, layers: [{ id: 'background', type: 'background', paint: { 'background-color': '#eee' } }] }

export const test = base.extend<{ errors: string[] }>({
  serviceWorkers: 'block',
  errors: [async ({ page }, use) => {
    const errors: string[] = []
    page.on('pageerror', (e) => errors.push(e.message))
    page.on('console', (m) => {
      if (/Content Security Policy/i.test(m.text())) errors.push(m.text())
    })
    // Visitors who have agreed to the terms before. The test of that notice clears this.
    await page.addInitScript(() => {
      if (!localStorage.getItem('umamap.prefs')) localStorage.setItem('umamap.prefs', JSON.stringify({ agreed: '2999-01-01' }))
    })
    await use(errors)
    expect(errors).toEqual([])
  }, { auto: true }],
})

export async function open(page: Page, path = '/', data: unknown = fixture) {
  await page.route('https://tiles.openfreemap.org/**', (r) => r.fulfill({ json: blank }))
  await page.route('**/data/umamap.json*', (r) => r.fulfill({ json: data }))
  await page.goto(path)
}
export const isPhone = (page: Page) => (page.viewportSize()?.width ?? 0) < 900
export const rows = (page: Page) => page.locator('#places [data-branch]')
/** A whole list entry: the button that opens the place, the save button and the reel links. */
export const entry = (page: Page, n: number) => page.locator('#places li').filter({ has: page.locator(`[data-branch="fixture-branch-${n}"]`) })
export const useLang = (page: Page, lang: string) => page.addInitScript((l) => {
  const prefs = JSON.parse(localStorage.getItem('umamap.prefs') ?? '{}') as Record<string, unknown>
  if (!prefs.lang) localStorage.setItem('umamap.prefs', JSON.stringify({ ...prefs, lang: l }))
}, lang)
export const mapReady = (page: Page) => expect(page.getByTestId('map')).toHaveAttribute('data-ready', 'true')
