import { expect, test, type Page } from '@playwright/test'
import { existsSync } from 'node:fs'
import { join } from 'node:path'
import type { Dataset } from '../../src/types'

const published = join(import.meta.dirname, '../../public/data/umamap.json')
const publishedArea = join(import.meta.dirname, '../../public/data/areas/ueno.json')

/** Written out here on purpose, so that a mistake in the page's own rules shows. */
const REEL = /^https:\/\/www\.(tiktok\.com\/@[\w.-]+\/video\/\d+|youtube\.com\/shorts\/[\w-]{11}|instagram\.com\/reel\/[\w-]+\/|facebook\.com\/(reel\/\d+|share\/r\/[\w-]+\/))$/
/** The file the site serves. Asked for on its own: the browser's tools do not hand back a response of more than 10 MB. */
const served = async (page: Page) => {
  const response = await page.request.get('/data/umamap.json')
  expect(response.ok()).toBe(true)
  return (await response.json()) as Dataset
}
const notReels = (links: (string | null)[]) => links.filter((l) => !l || !REEL.test(l))

test.describe('published dataset', () => {
  test.skip(!existsSync(published), 'the pipeline has not produced a dataset yet')
  test.beforeEach(({ page }) => page.route('https://tiles.openfreemap.org/**', (r) => r.fulfill({ json: { version: 8, sources: {}, layers: [] } })))

  // The pipeline rewrites this file, so only properties that hold for every run are checked.
  test('shows every published place, each with a reel, and skips none', async ({ page }) => {
    await page.goto('/')
    const { branches, posts, creators, stations, areas } = await served(page)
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
    await page.goto('/')
    const { branches } = await served(page)
    await expect(page.locator('#places [data-branch]')).toHaveCount(branches.length)
    test.setTimeout(60_000 + branches.length * 300)
    // The page itself opens place after place. With a message to the browser for each step, 1,300 places take 12 minutes.
    const opened = await page.evaluate(async (ids) => {
      const until = async <T,>(find: () => T | null | undefined | false) => {
        for (const end = performance.now() + 5000; performance.now() < end; await new Promise((r) => setTimeout(r, 5))) {
          const found = find()
          if (found) return found
        }
        return null
      }
      const button = (root: ParentNode, text: RegExp) =>
        [...root.querySelectorAll('button')].find((b) => text.test(b.getAttribute('aria-label') ?? b.textContent ?? ''))
      const out = []
      for (const { id, name, reels } of ids) {
        document.querySelector<HTMLElement>(`#places [data-branch="${id}"]`)?.click()
        const detail = await until(() => [...document.querySelectorAll('article')].find((a) => a.querySelector('h2')?.textContent === name))
        if (!detail) return [...out, { id, problem: 'did not open' }]
        const links = () => [...detail.querySelectorAll('a.btn-main')]
        // Eight at first, the others behind a button.
        if (reels > 8) button(detail, new RegExp(`^顯示全部 ${reels} 則短影音$`))?.click()
        await until(() => links().length === reels)
        out.push({
          id,
          hrefs: links().map((a) => a.getAttribute('href')),
          labels: links().map((a) => a.textContent),
          iframes: document.querySelectorAll('iframe').length,
          broken: /undefined|null|NaN|Invalid Date/.exec((detail as HTMLElement).innerText)?.[0],
        })
        button(document, /返回清單/)?.click()
        if (!(await until(() => !document.querySelector('article h2')))) return [...out, { id, problem: 'did not close' }]
      }
      return out
    }, branches.map((b) => ({ id: b.id, name: b.nameJa, reels: new Set(b.mentions.map((m) => m.postId)).size })))
    expect(opened.filter((o) => 'problem' in o)).toEqual([])
    expect(opened).toHaveLength(branches.length)
    const reelsOf = new Map(branches.map((b) => [b.id, new Set(b.mentions.map((m) => m.postId)).size]))
    expect(opened.filter((o) => o.hrefs?.length !== reelsOf.get(o.id) || o.iframes || o.broken)).toEqual([])
    expect(notReels(opened.flatMap((o) => o.hrefs ?? []))).toEqual([])
    expect(opened.flatMap((o) => o.labels ?? []).filter((l) => !/^在 (TikTok|Instagram|YouTube Shorts|Facebook) 觀看/.test(l ?? ''))).toEqual([])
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
    // Not by role: with thousands of rows, each such lookup takes a second.
    const more = page.locator('button', { hasText: /^再顯示/ })
    const back = page.locator('button:text-is("返回清單")')
    while (await more.count()) await more.click()
    await expect(rows).toHaveCount(expected)
    await expect(page.locator('#places')).not.toContainText(/undefined|null|NaN/)
    for (const i of [0, Math.floor(expected / 2), expected - 1]) {
      await rows.nth(i).click()
      await expect(page.getByRole('article').getByRole('note')).toBeVisible()
      await expect(page.getByRole('article')).not.toContainText(/undefined|null|NaN|Invalid Date/)
      await back.click()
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
