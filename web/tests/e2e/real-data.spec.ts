import { expect, test } from '@playwright/test'
import { existsSync } from 'node:fs'
import { join } from 'node:path'
import type { Dataset } from '../../src/types'

const published = join(import.meta.dirname, '../../public/data/umamap.json')
const publishedArea = join(import.meta.dirname, '../../public/data/areas/ueno.json')

/** Written out here on purpose, so that a mistake in the page's own rules shows. */
const REEL = /^https:\/\/www\.(tiktok\.com\/@[\w.-]+\/video\/\d+|youtube\.com\/shorts\/[\w-]{11}|instagram\.com\/reel\/[\w-]+\/|facebook\.com\/(reel\/\d+|share\/r\/[\w-]+\/))$/
const notReels = (links: (string | null)[]) => links.filter((l) => !l || !REEL.test(l))

test.describe('published dataset', () => {
  test.skip(!existsSync(published), 'the pipeline has not produced a dataset yet')
  test.beforeEach(({ page }) => page.route('https://tiles.openfreemap.org/**', (r) => r.fulfill({ json: { version: 8, sources: {}, layers: [] } })))

  // The pipeline rewrites this file, so only properties that hold for every run are checked.
  test('shows every published place, each with a reel, and skips none', async ({ page }) => {
    const response = page.waitForResponse('**/data/umamap.json')
    await page.goto('/')
    const { branches, posts, creators, stations, areas } = (await (await response).json()) as Dataset
    expect(branches.length).toBeGreaterThan(0)
    const ids = [branches, posts, creators, stations, areas].flat().map((x) => x.id)
    expect(ids.filter((id) => id.startsWith('fixture-'))).toEqual([])

    await expect(page.locator('#places [data-branch]')).toHaveCount(branches.length)
    await expect(page.getByText('資料格式錯誤', { exact: false })).toHaveCount(0)
    const shown = await page.locator('#places [data-branch]').evaluateAll((rows) => rows.map((r) => r.getAttribute('data-branch')))
    expect([...shown].sort()).toEqual(branches.map((b) => b.id).sort())

    expect(notReels(posts.map((p) => p.url))).toEqual([])
    const linked = await page.locator('#places li:has([data-branch])').evaluateAll((rows) => rows.map((r) => [...r.querySelectorAll('a')].map((a) => a.getAttribute('href'))))
    expect(linked.filter((l) => l.length === 0)).toEqual([])
    expect(notReels(linked.flat())).toEqual([])
  })

  test('opens the detail of every place without a blank or broken field', async ({ page }) => {
    const errors: string[] = []
    page.on('pageerror', (e) => errors.push(e.message))
    const response = page.waitForResponse('**/data/umamap.json')
    await page.goto('/')
    const { branches } = (await (await response).json()) as Dataset
    // Opens every place in turn (about 0.15 s each), so the limit grows with the map instead of staying at 30 s.
    test.setTimeout(30_000 + branches.length * 500)
    for (const b of branches) {
      await page.locator(`#places [data-branch="${b.id}"]`).click()
      const detail = page.getByRole('article')
      await expect(detail.getByRole('heading', { level: 2 })).toHaveText(b.nameJa)
      const watch = detail.getByRole('link', { name: /^在 (TikTok|Instagram|YouTube Shorts|Facebook) 觀看$/ })
      await expect(watch).toHaveCount(new Set(b.mentions.map((m) => m.postId)).size)
      expect(notReels(await detail.locator('a.btn-main').evaluateAll((all) => all.map((a) => a.getAttribute('href'))))).toEqual([])
      await expect(detail.locator('a.btn-main')).toHaveCount(await watch.count())
      await expect(page.locator('iframe')).toHaveCount(0)
      await expect(detail).not.toContainText(/undefined|null|NaN|Invalid Date/)
      await page.getByRole('button', { name: '返回清單' }).click()
    }
    expect(errors).toEqual([])
  })

  test('lists every published area place once, and repeats no recommended one', async ({ page }) => {
    test.skip(!existsSync(publishedArea), 'the pipeline has not produced an area file yet')
    const errors: string[] = []
    page.on('pageerror', (e) => errors.push(e.message))
    const response = page.waitForResponse('**/data/areas/ueno.json')
    await page.goto('/')
    await page.getByRole('switch').click()
    const raw = (await (await response).json()) as { places: { id: string; branchId: string | null }[] }
    expect(raw.places.filter((p) => p.id.startsWith('fixture-'))).toEqual([])
    const branches = await page.locator('#places [data-branch]').evaluateAll((all) => all.map((r) => r.getAttribute('data-branch')))
    const expected = raw.places.filter((p) => !p.branchId || !branches.includes(p.branchId)).length
    await expect(page.getByText(`推薦 ${branches.length} 間，其他 ${expected} 間`)).toBeVisible()
    await expect(page.getByText('資料格式錯誤', { exact: false })).toHaveCount(0)
    const rows = page.locator('#places [data-place]')
    const more = page.getByRole('button', { name: /^再顯示/ })
    while (await more.count()) await more.click()
    await expect(rows).toHaveCount(expected)
    await expect(page.locator('#places')).not.toContainText(/undefined|null|NaN/)
    for (const i of [0, Math.floor(expected / 2), expected - 1]) {
      await rows.nth(i).click()
      await expect(page.getByRole('article').getByRole('note')).toBeVisible()
      await expect(page.getByRole('article')).not.toContainText(/undefined|null|NaN|Invalid Date/)
      await page.getByRole('button', { name: '返回清單' }).click()
    }
    expect(errors).toEqual([])
  })

  test('opens again offline after one visit', async ({ page, context }) => {
    await page.goto('/')
    await page.evaluate(() => navigator.serviceWorker.ready)
    await expect.poll(() => page.evaluate(async () => (await caches.match('/data/umamap.json', { ignoreSearch: true })) !== undefined), { timeout: 15_000 }).toBe(true)
    await expect(page.locator('#places [data-branch]')).not.toHaveCount(0)
    const n = await page.locator('#places [data-branch]').count()
    await context.setOffline(true)
    await page.reload()
    await expect(page.locator('#places [data-branch]')).toHaveCount(n)
    await expect(page.getByText('目前離線', { exact: false })).toBeVisible()
    const tiles = await page.evaluate(async () => (await Promise.all((await caches.keys()).map(async (k) => (await (await caches.open(k)).keys()).map((r) => r.url)))).flat())
    expect(tiles.filter((u) => u.includes('openfreemap') || u.includes('/._'))).toEqual([])
  })

  test('keeps the area list for offline use once it has been opened', async ({ page, context }) => {
    test.skip(!existsSync(publishedArea), 'the pipeline has not produced an area file yet')
    const kept = () => page.evaluate(async () => (await caches.match('/data/areas/ueno.json')) !== undefined)
    await page.goto('/')
    await page.waitForFunction(() => navigator.serviceWorker.controller !== null)
    await expect(page.locator('#places [data-branch]')).not.toHaveCount(0)
    expect(await kept()).toBe(false)
    await page.getByRole('switch').click()
    await expect(page.locator('#places [data-place]')).not.toHaveCount(0)
    const count = (await page.getByText(/^推薦 \d+ 間，其他 \d+ 間$/).textContent()) ?? ''
    await expect.poll(kept).toBe(true)
    await context.setOffline(true)
    await page.reload()
    await page.getByRole('switch').click()
    await expect(page.getByText(count, { exact: true })).toBeVisible()
    await expect(page.locator('#places [data-place]')).not.toHaveCount(0)
  })
})
