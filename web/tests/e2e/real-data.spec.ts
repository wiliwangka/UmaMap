import { expect, test } from '@playwright/test'
import { existsSync } from 'node:fs'
import { join } from 'node:path'
import type { Dataset } from '../../src/types'

const published = join(import.meta.dirname, '../../public/data/umamap.json')

test.describe('published dataset', () => {
  test.skip(!existsSync(published), 'the pipeline has not produced a dataset yet')
  test.beforeEach(({ page }) => page.route('https://tiles.openfreemap.org/**', (r) => r.fulfill({ json: { version: 8, sources: {}, layers: [] } })))

  // The pipeline rewrites this file, so only properties that hold for every run are checked.
  test('shows every published place, each with a source, and skips none', async ({ page }) => {
    const response = page.waitForResponse('**/data/umamap.json')
    await page.goto('/')
    const { branches, posts, creators, stations, areas } = (await (await response).json()) as Dataset
    expect(branches.length).toBeGreaterThan(0)
    const ids = [branches, posts, creators, stations, areas].flat().map((x) => x.id)
    expect(ids.filter((id) => id.startsWith('fixture-'))).toEqual([])

    await expect(page.locator('#places li')).toHaveCount(branches.length)
    await expect(page.getByText('資料格式錯誤', { exact: false })).toHaveCount(0)
    const shown = await page.locator('#places [data-branch]').evaluateAll((rows) => rows.map((r) => r.getAttribute('data-branch')))
    expect([...shown].sort()).toEqual(branches.map((b) => b.id).sort())
  })

  test('opens the detail of every place without a blank or broken field', async ({ page }) => {
    const errors: string[] = []
    page.on('pageerror', (e) => errors.push(e.message))
    const response = page.waitForResponse('**/data/umamap.json')
    await page.goto('/')
    const { branches } = (await (await response).json()) as Dataset
    for (const b of branches) {
      await page.locator(`#places [data-branch="${b.id}"]`).click()
      const detail = page.getByRole('article')
      await expect(detail.getByRole('heading', { level: 2 })).toHaveText(b.nameJa)
      await expect(detail.getByRole('link', { name: /開啟原文|^在 .+(觀看|開啟|開始看)$/ })).toHaveCount(b.mentions.length)
      await expect(page.locator('iframe')).toHaveCount(0)
      await expect(detail).not.toContainText(/undefined|null|NaN|Invalid Date/)
      await page.getByRole('button', { name: '返回清單' }).click()
    }
    expect(errors).toEqual([])
  })

  test('opens again offline after one visit', async ({ page, context }) => {
    await page.goto('/')
    await page.evaluate(() => navigator.serviceWorker.ready)
    await expect.poll(() => page.evaluate(async () => (await caches.match('/data/umamap.json', { ignoreSearch: true })) !== undefined), { timeout: 15_000 }).toBe(true)
    await expect(page.locator('#places li')).not.toHaveCount(0)
    const n = await page.locator('#places li').count()
    await context.setOffline(true)
    await page.reload()
    await expect(page.locator('#places li')).toHaveCount(n)
    await expect(page.getByText('目前離線', { exact: false })).toBeVisible()
    const tiles = await page.evaluate(async () => (await Promise.all((await caches.keys()).map(async (k) => (await (await caches.open(k)).keys()).map((r) => r.url)))).flat())
    expect(tiles.filter((u) => u.includes('openfreemap') || u.includes('/._'))).toEqual([])
  })
})
