import AxeBuilder from '@axe-core/playwright'
import type { Page } from '@playwright/test'
import { readFileSync } from 'node:fs'
import { fixture } from '../fixtures/dataset'
import { blank, expect, isPhone, mapReady, open, rows, test } from './helpers'

/** What the device has stored. Storing takes a moment longer than showing, so poll this before a reload. */
const storedKeys = (page: Page, store: 'places' | 'lists') => page.evaluate((name) => new Promise((done) => {
  const db = indexedDB.open('umamap')
  db.onsuccess = () => {
    const all = db.result.transaction(name).objectStore(name).getAllKeys()
    all.onsuccess = () => { db.result.close(); done(all.result) }
  }
}), store)

/** Lets a test hold back animation frames, on which MapLibre finishes loading a style. */
const holdFrames = (page: Page) => page.addInitScript(() => {
  const real = window.requestAnimationFrame.bind(window)
  const held: FrameRequestCallback[] = []
  const w = window as unknown as { hold: boolean; release: () => void }
  w.hold = false
  w.release = () => { w.hold = false; held.splice(0).forEach((f) => real(f)) }
  window.requestAnimationFrame = (f) => (w.hold ? held.push(f) : real(f))
})

test('opens straight on a populated map in Traditional Chinese', async ({ page }) => {
  await open(page)
  await mapReady(page)
  await expect(page.locator('html')).toHaveAttribute('lang', 'zh-Hant')
  await expect(page.getByText('24 間餐廳').first()).toBeVisible()
  await expect(rows(page)).toHaveCount(24)
  await expect(page.getByRole('dialog')).toHaveCount(0)
})

test('selects from the list, shares by link and returns with Back', async ({ page }) => {
  await open(page)
  await page.getByText('試験食堂 0号').click()
  await expect(page).toHaveURL(/\?r=fixture-branch-0$/)
  const detail = page.getByRole('article')
  await expect(detail.getByRole('heading', { level: 2 })).toHaveText('試験食堂 0号')
  await expect(detail.getByText('不代表食物好壞', { exact: false })).toBeVisible()
  await expect(detail.getByText('直線距離 120 m')).toBeVisible()
  await expect(detail.getByText('24 小時營業')).toBeVisible()
  // The date is that of the map data. Nobody checked the hours.
  await expect(detail.getByText(/^來源：OpenStreetMap，地圖資料日期 /)).toBeVisible()
  await expect(detail.getByRole('link', { name: 'Google 地圖' })).toHaveAttribute('href', /travelmode=walking/)
  await expect(detail.getByRole('link', { name: 'Apple 地圖' })).toHaveAttribute('href', /dirflg=w/)
  await page.goBack()
  await expect(detail).toHaveCount(0)
})

test('Back puts focus on the row, also after a tap on the text of the place', async ({ page }) => {
  await open(page)
  await page.getByText('試験食堂 1号').click()
  await expect(page.getByRole('article')).toBeVisible()
  await page.evaluate(() => (document.activeElement as HTMLElement | null)?.blur())
  await page.evaluate(() => document.getElementById('places')?.focus())
  await page.goBack()
  await expect(page.locator('#places [data-branch="fixture-branch-1"]')).toBeFocused()
})

test('a reel without a date is not called recent', async ({ page }) => {
  await open(page, '/?r=fixture-branch-0', {
    ...fixture,
    posts: fixture.posts.map((x) => ({ ...x, publishedAt: null })),
    branches: fixture.branches.map((b) => ({ ...b, ranking: { ...b.ranking, reasons: [{ code: 'recent', value: 3 }] } })),
  })
  await expect(page.getByRole('article')).toContainText('不代表食物好壞')
  await expect(page.getByRole('article')).not.toContainText(/近期|最近(?!車站)/)
})

test('opens a shared link and finds that pin on the map', async ({ page }) => {
  await open(page, '/?r=fixture-branch-1')
  await expect(page.getByRole('heading', { level: 2 })).toHaveText('試験食堂 1号')
  await mapReady(page)
  await page.waitForTimeout(1500)
  await page.getByRole('button', { name: '返回清單' }).click()
  await expect(page.getByRole('article')).toHaveCount(0)
  // The pin was centred in the part of the map left visible beside the panels.
  const box = await page.getByTestId('map').boundingBox()
  if (!box) throw new Error('no map')
  const pad = isPhone(page) ? { top: 132, bottom: 450, left: 28, right: 28 } : { top: 72, bottom: 48, left: 448, right: 64 }
  await page.waitForTimeout(500)
  await page.mouse.click(box.x + (pad.left + box.width - pad.right) / 2, box.y + (pad.top + box.height - pad.bottom) / 2)
  await expect(page).toHaveURL(/\?r=fixture-branch-1$/)
})

test('searches stations, dishes and explains which area is covered', async ({ page }) => {
  await open(page)
  const box = page.getByRole('combobox', { name: /搜尋/ })
  await box.fill('大阪')
  await expect(page.getByText('UmaMap 目前以東京與橫濱等近郊城市為主', { exact: false })).toBeVisible()
  await box.fill('澀谷')
  await box.press('ArrowDown')
  await box.press('ArrowDown')
  await expect(page.getByRole('listbox').getByRole('option', { selected: true })).toContainText('渋谷站')
  await box.press('Enter')
  await expect(page.getByText('以「渋谷站」為中心')).toBeVisible()
  await page.getByRole('radio', { name: '1 km' }).click()
  await expect(page.getByText('6 間餐廳')).toBeVisible()
  await expect(page.getByText(/^直線 /).first()).toBeVisible()
  await page.getByRole('button', { name: '清除 渋谷站' }).click()
  await box.fill('測試丼1')
  await box.press('Enter')
  await expect(rows(page)).toHaveCount(4)
})

test('combines filters and says how many were left out as unknown', async ({ page }) => {
  await open(page)
  await page.getByRole('button', { name: '篩選', exact: true }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByRole('radio', { name: '¥2,000 以內' }).click()
  await expect(dialog.getByText('另有 8 間符合條件但價格未知', { exact: false })).toBeVisible()
  await expect(dialog.getByRole('button', { name: '隱藏好店' })).toBeDisabled()
  await expect(dialog.getByRole('button', { name: '免預約' })).toBeEnabled()
  await dialog.getByRole('button', { name: '全部清除' }).click()
  await dialog.getByRole('button', { name: '營業中' }).click()
  await expect(dialog.getByText('另有 6 間符合條件但營業時間未知', { exact: false })).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(dialog).toHaveCount(0)
  await expect(page.getByRole('button', { name: '篩選，已套用 1 項' })).toBeFocused()
})

test('saves places with notes and lists that survive a reload, then exports and imports', async ({ page }) => {
  await open(page)
  await page.getByRole('button', { name: '收藏「試験食堂 0号」', exact: true }).first().click()
  await page.getByText('試験食堂 0号').first().click()
  if (isPhone(page)) await page.getByRole('button', { name: /展開清單/ }).click()
  await page.getByRole('button', { name: '標記為去過' }).click()
  await page.getByLabel('筆記').fill('靠窗的位子')
  await page.getByRole('button', { name: '新增清單' }).click()
  await page.getByLabel('清單名稱').fill('第一天')
  await page.getByRole('button', { name: '建立' }).click()
  await expect(page.getByRole('button', { name: '第一天' })).toHaveAttribute('aria-pressed', 'true')

  await page.goto('/')
  await page.getByRole('tab', { name: '收藏 1' }).click()
  await expect(page.getByText('靠窗的位子')).toBeVisible()
  const saved = page.waitForEvent('download')
  await page.getByRole('button', { name: '匯出收藏' }).click()
  const path = await (await saved).path()

  const input = page.locator('input[type=file]')
  await input.setInputFiles({ name: 'x.json', mimeType: 'application/json', buffer: Buffer.from('{"nope":1}') })
  await expect(page.getByRole('alert')).toHaveText('這不是 UmaMap 的收藏檔案。')
  await page.getByRole('button', { name: '取消收藏「試験食堂 0号」' }).click()
  await expect(page.getByRole('tab', { name: '收藏', exact: true })).toBeVisible()
  await input.setInputFiles(path)
  await expect(page.getByText('靠窗的位子')).toBeVisible()
})

test('a saved place that has left the data keeps its note and lists, which can still be edited, exported and restored', async ({ page }) => {
  await open(page)
  await page.getByRole('button', { name: '收藏「試験食堂 0号」', exact: true }).click()
  await page.getByRole('button', { name: '收藏「試験食堂 1号」', exact: true }).click()
  await page.getByRole('tab', { name: '收藏 2' }).click()
  // The next visit gets data without the first place.
  await page.unroute('**/data/umamap.json*')
  await open(page, '/', { ...fixture, branches: fixture.branches.slice(1) })
  await page.getByRole('tab', { name: '收藏 2' }).click()
  const row = page.locator('[data-missing="fixture-branch-0"]')
  await expect(page.locator('[data-missing]')).toHaveCount(1)
  await expect(row).toContainText('試験食堂 0号已不在目前的資料中')

  const edit = row.getByRole('button', { name: '編輯筆記與清單' })
  await edit.click()
  await expect(edit).toHaveAttribute('aria-expanded', 'true')
  await row.getByLabel('筆記').fill('靠窗的位子')
  await row.getByRole('button', { name: '新增清單' }).click()
  await row.getByLabel('清單名稱').fill('第一天')
  await row.getByRole('button', { name: '建立' }).click()
  await expect(row.getByRole('button', { name: '第一天' })).toHaveAttribute('aria-pressed', 'true')
  await edit.click()

  // An edit that takes it out of the shown list does not take it away from under the finger.
  await page.getByRole('radio', { name: '還沒去' }).click()
  await edit.click()
  await row.getByRole('button', { name: '標記為去過' }).click()
  await expect(row.getByRole('button', { name: '去過了' })).toBeVisible()
  await edit.click()
  await expect(row).toHaveCount(0)
  await page.getByRole('radio', { name: '第一天' }).click()
  await expect(page.locator('#places [data-branch]')).toHaveCount(0)
  await expect(row).toBeVisible()

  // A new list starts empty, even while a place is being edited.
  await edit.click()
  await page.getByRole('button', { name: '新增清單' }).first().click()
  await page.getByLabel('清單名稱').fill('第二天')
  await page.getByRole('button', { name: '建立' }).click()
  await expect(page.getByRole('radio', { name: '第二天' })).toBeChecked()
  await expect(row).toHaveCount(0)
  await expect.poll(() => storedKeys(page, 'lists')).toHaveLength(2)

  await page.reload()
  await page.getByRole('tab', { name: '收藏 2' }).click()
  const whole = '試験食堂 0号已不在目前的資料中去過了、第一天靠窗的位子編輯筆記與清單試験食堂 0号'
  await expect(row).toHaveText(whole)
  const { violations } = await new AxeBuilder({ page }).include('#places').analyze()
  expect(violations).toEqual([])

  const download = page.waitForEvent('download')
  await page.getByRole('button', { name: '匯出收藏' }).click()
  const file = JSON.parse(readFileSync(await (await download).path(), 'utf8')) as { places: Record<string, unknown>[]; lists: { id: string; name: string }[] }
  expect(file.lists.map((l) => l.name)).toEqual(['第一天', '第二天'])
  expect(file.places.find((p) => p.branchId === 'fixture-branch-0')).toMatchObject({ name: '試験食堂 0号', note: '靠窗的位子', visited: true, lists: [file.lists[0]?.id] })

  await row.getByRole('button', { name: '取消收藏「試験食堂 0号」' }).click()
  await expect(row).toHaveCount(0)
  await page.getByRole('button', { name: '復原' }).click()
  await expect(row).toHaveText(whole)
  await expect.poll(() => storedKeys(page, 'places')).toEqual(['fixture-branch-0', 'fixture-branch-1'])
  await page.reload()
  await page.getByRole('tab', { name: '收藏 2' }).click()
  await expect(row).toHaveText(whole)
})

test('the reasons are counted from the reels that are shown', async ({ page }) => {
  const reasons = [{ code: 'creators', value: 9 }, { code: 'platforms', value: 9 }, { code: 'recent', value: 9 }, { code: 'verified', value: null }]
  const on = (daysAgo: number) => new Date(Date.now() - daysAgo * 86_400_000).toISOString()
  const data = (publishedAt: string, status: string) => ({
    ...fixture, posts: fixture.posts.map((p) => ({ ...p, publishedAt })),
    branches: fixture.branches.map((b) => ({ ...b, verification: { ...b.verification, status }, ranking: { score: 0.5, reasons } })),
  })
  const shown = page.getByRole('article').locator('section', { hasText: '為什麼推薦' }).getByRole('listitem')
  await open(page, '/?r=fixture-branch-0', data(on(0), 'two_sources'))
  await expect(shown).toHaveText(['2 位不同的創作者推薦', '出現在 2 個平台', '最近一次推薦就在今天', '地址已與 OpenStreetMap 比對'])
  await expect(page.getByRole('article')).toContainText('地址 150 公尺內，OpenStreetMap 上有名稱相近的店家。我們沒有到現場確認。地圖資料日期 2026年12月20日')
  await page.unroute('**/data/umamap.json*')
  await open(page, '/?r=fixture-branch-1', data(on(3), 'human_reviewed'))
  await expect(shown).toHaveText(['目前只有一位創作者推薦', '最近一次推薦在 3 天前', '由人工依現有資料核准'])
  await expect(page.getByRole('article')).toContainText('由人工依現有資料核准2026年12月20日 核准')
  // Without a place on OpenStreetMap, the pin comes from the address.
  await page.unroute('**/data/umamap.json*')
  const byAddress = data(on(3), 'human_reviewed')
  await open(page, '/?r=fixture-branch-1', { ...byAddress, branches: byAddress.branches.map((b) => ({ ...b, verification: { ...b.verification, osmUrl: null } })) })
  await expect(page.getByRole('article')).toContainText('由人工依現有資料核准圖釘依地址標示，可能有一個街廓的誤差，請以地址為準。2026年12月20日 核准')
})

test('the privacy text says who is contacted and when', async ({ page }) => {
  await open(page)
  await page.getByRole('button', { name: '選單' }).click()
  await page.getByRole('button', { name: '關於 UmaMap' }).click()
  await expect(page.getByRole('dialog')).toContainText('這個 App 不會連線到短影音平台')
})

test('switches language and theme and remembers both', async ({ page }) => {
  await open(page)
  await page.getByRole('combobox', { name: '語言（Language）' }).selectOption('English')
  await page.getByRole('button', { name: 'Menu' }).click()
  await page.getByRole('radio', { name: 'Dark' }).click()
  await page.getByLabel('100 yen in TWD').fill('20')
  await page.reload()
  await expect(page.locator('html')).toHaveAttribute('lang', 'en')
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
  await page.getByText('Fixture Diner 0').click()
  await expect(page.getByRole('article').getByText('試験食堂 0号 試験店', { exact: true }).first()).toBeVisible()
  await expect(page.getByText(/about TWD\s?180/)).toBeVisible()
})

test.describe('location', () => {
  test('asks only on tap and measures from there', async ({ page, context }) => {
    await page.addInitScript(() => {
      const real = navigator.geolocation.getCurrentPosition.bind(navigator.geolocation)
      const w = window as unknown as { asked: number }
      w.asked = 0
      navigator.geolocation.getCurrentPosition = (...args) => {
        w.asked++
        real(...args)
      }
    })
    const asked = () => page.evaluate(() => (window as unknown as { asked: number }).asked)
    await context.grantPermissions(['geolocation'])
    await context.setGeolocation({ latitude: 35.6595, longitude: 139.7005 })
    await open(page)
    await expect(rows(page)).toHaveCount(24)
    await mapReady(page)
    expect(await asked()).toBe(0)
    await page.getByRole('button', { name: '顯示我的位置' }).click()
    await expect(page.getByText('以「我的位置」為中心的直線距離')).toBeVisible()
    expect(await asked()).toBe(1)
  })
  test('explains an unavailable position', async ({ page }) => {
    await open(page)
    await page.evaluate(() => {
      navigator.geolocation.getCurrentPosition = (_ok, fail) => fail?.({ code: 2, PERMISSION_DENIED: 1 } as GeolocationPositionError)
    })
    await page.getByRole('button', { name: '顯示我的位置' }).click()
    await expect(page.getByText('目前無法取得位置', { exact: false })).toBeVisible()
  })
  test('says so when no place is near the visitor', async ({ page, context }) => {
    await context.grantPermissions(['geolocation'])
    await context.setGeolocation({ latitude: 49.28, longitude: -123.12 })
    await open(page)
    await page.getByRole('button', { name: '顯示我的位置' }).click()
    await expect(page.getByText('你附近還沒有收錄的餐廳', { exact: false })).toBeVisible()
  })
  test('explains a denied permission', async ({ page }) => {
    await open(page)
    await page.evaluate(() => {
      navigator.geolocation.getCurrentPosition = (_ok, fail) => fail?.({ code: 1, PERMISSION_DENIED: 1 } as GeolocationPositionError)
    })
    await page.getByRole('button', { name: '顯示我的位置' }).click()
    await expect(page.getByText('沒有定位權限', { exact: false })).toBeVisible()
  })
})

test('offers to search the area after panning', async ({ page }) => {
  await open(page, '/?r=fixture-branch-0')
  await mapReady(page)
  await page.waitForTimeout(1200)
  await page.getByRole('button', { name: '返回清單' }).click()
  const box = await page.getByTestId('map').boundingBox()
  if (!box) throw new Error('no map')
  const x = box.x + box.width / 2
  const y = box.y + box.height * 0.33
  await page.mouse.move(x, y)
  await page.mouse.down()
  await page.mouse.move(x + 40, y + 20, { steps: 6 })
  await page.mouse.up()
  await page.getByRole('button', { name: '搜尋這個區域' }).click()
  await expect(page.getByRole('button', { name: '清除 地圖範圍內' })).toBeVisible()
  expect(await rows(page).count()).toBeLessThan(24)
})

for (const how of ['mouse', 'keyboard'] as const) {
  test(`moves focus into the detail and back to its row (${how})`, async ({ page }) => {
    await open(page)
    const row = page.locator('#places').getByRole('button', { name: /^試験食堂 8号/ })
    if (how === 'mouse') await row.click()
    else {
      await row.focus()
      await page.keyboard.press('Enter')
    }
    await expect(page.getByRole('heading', { level: 2 })).toBeFocused()
    const back = page.getByRole('button', { name: '返回清單' })
    if (how === 'mouse') await back.click()
    else {
      await back.focus()
      await page.keyboard.press('Enter')
    }
    await expect(row).toBeFocused()
  })
}

test('hides the phone list while a place is open, and goes back to the same spot', async ({ page }) => {
  await open(page)
  test.skip(!isPhone(page), 'the wide layout shows the list and the place side by side')
  const row = page.locator('#places [data-branch="fixture-branch-15"]')
  const top = () => page.locator('#places').evaluate((el) => el.closest('[data-scroller]')?.scrollTop ?? -1)
  await row.scrollIntoViewIfNeeded()
  await expect.poll(top).toBeGreaterThan(0)
  const before = await top()
  await row.click()
  await expect(page.getByRole('article')).toBeVisible()
  await expect(row).toBeHidden()
  expect(await top()).toBe(0)
  await page.getByRole('button', { name: '返回清單' }).click()
  await expect(row).toBeFocused()
  expect(Math.abs((await top()) - before)).toBeLessThan(2)
})

test('falls back to plain labels when YouTube names are blank', async ({ page }) => {
  const [first, ...others] = fixture.creators
  const [post, ...posts] = fixture.posts
  await open(page, '/?r=fixture-branch-1', { ...fixture, creators: [{ ...first, name: '' }, ...others], posts: [{ ...post, title: null }, ...posts] })
  const detail = page.getByRole('article')
  await expect(detail.getByText('YouTube 創作者', { exact: true })).toBeVisible()
  await expect(detail.getByRole('link', { name: '在 YouTube Shorts 觀看' })).toBeVisible()
  await expect(detail).not.toContainText(/undefined|null/)
})

test('says how many places the audience filter cannot judge', async ({ page }) => {
  await open(page, '/', { ...fixture, creators: fixture.creators.map((c) => (c.audience === 'taiwan' ? { ...c, audience: null } : c)) })
  await page.getByRole('button', { name: '篩選', exact: true }).click()
  await page.getByRole('dialog').getByRole('button', { name: '日本' }).click()
  await expect(page.getByRole('dialog').getByText(/另有 12 間.*觀眾未知/)).toBeVisible()
})

test.describe('a shared link to a place we do not have', () => {
  for (const [lang, text] of [['zh-Hant', '找不到連結中的餐廳'], ['en', 'The place in this link'], ['ja', 'リンク先のお店']] as const) {
    test(`is explained in ${lang}`, async ({ page }) => {
      await page.addInitScript((l) => localStorage.setItem('umamap.prefs', JSON.stringify({ lang: l })), lang)
      await open(page, '/?r=fixture-gone')
      await expect(page.getByText(text, { exact: false })).toBeVisible()
      await expect(page).toHaveURL(/\/$/)
      await expect(rows(page)).toHaveCount(24)
    })
  }
  test('waits for the network when the first copy was old', async ({ page }) => {
    await page.route('https://tiles.openfreemap.org/**', (r) => r.fulfill({ json: blank }))
    let release = () => {}
    const held = new Promise<void>((done) => { release = done })
    const fresh = (url: string) => url.includes('?fresh')
    await page.route('**/data/umamap.json*', async (r) => {
      // The first answer stands in for a stale cached copy without the newest places.
      if (!fresh(r.request().url())) return r.fulfill({ json: { ...fixture, branches: fixture.branches.slice(0, 5) } })
      await held
      return r.fulfill({ json: fixture })
    })
    await page.goto('/?r=fixture-branch-20')
    await expect(rows(page)).toHaveCount(5)
    await page.waitForTimeout(300)
    await expect(page.getByText('找不到連結中的餐廳', { exact: false })).toHaveCount(0)
    release()
    await expect(page.getByRole('heading', { level: 2 })).toHaveText('試験食堂 20号')
  })
  test('is kept and tried again when it could not be checked', async ({ page }) => {
    await page.route('https://tiles.openfreemap.org/**', (r) => r.fulfill({ json: blank }))
    let down = true
    const some = { ...fixture, branches: fixture.branches.slice(0, 5) }
    await page.route('**/data/umamap.json*', (r) => {
      if (!r.request().url().includes('?fresh')) return r.fulfill({ json: some })
      return down ? r.abort() : r.fulfill({ json: fixture })
    })
    await page.goto('/?r=fixture-branch-20')
    const notice = page.getByText('目前無法確認連結中的餐廳', { exact: false })
    await expect(notice).toBeVisible()
    await expect(notice).not.toContainText('離線')
    await expect(page).toHaveURL(/\?r=fixture-branch-20$/)
    await page.getByRole('button', { name: '重試' }).click()
    await expect(notice).toBeVisible()
    down = false
    await page.evaluate(() => window.dispatchEvent(new Event('online')))
    await expect(page.getByRole('heading', { level: 2 })).toHaveText('試験食堂 20号')
    await expect(notice).toHaveCount(0)
  })
  test('shows that it is checking and does not interrupt a place opened meanwhile', async ({ page }) => {
    await page.route('https://tiles.openfreemap.org/**', (r) => r.fulfill({ json: blank }))
    let release = () => {}
    const held = new Promise<void>((done) => { release = done })
    await page.route('**/data/umamap.json*', async (r) => {
      if (!r.request().url().includes('?fresh')) return r.fulfill({ json: { ...fixture, branches: fixture.branches.slice(0, 5) } })
      await held
      return r.fulfill({ json: fixture })
    })
    await page.goto('/?r=fixture-branch-20')
    await expect(page.getByText('正在確認連結')).toBeVisible()
    await page.getByText('試験食堂 0号').click()
    await expect(page.getByText('正在確認連結')).toHaveCount(0)
    const answered = page.waitForResponse('**/data/umamap.json?fresh=1')
    release()
    await answered
    await page.waitForTimeout(300)
    await expect(page.getByRole('heading', { level: 2 })).toHaveText('試験食堂 0号')
    await expect(page).toHaveURL(/fixture-branch-0$/)
    await expect(page.getByText('找不到連結中的餐廳', { exact: false })).toHaveCount(0)
  })
})

test.describe('when things fail', () => {
  test('the map code does not load: everything else works and retry recovers', async ({ page }) => {
    await page.route('**/assets/MapView-*.js', (r) => r.abort())
    await open(page)
    await expect(page.getByText('地圖載入失敗')).toBeVisible()
    await expect(rows(page)).toHaveCount(24)
    await page.getByRole('button', { name: '收藏「試験食堂 0号」', exact: true }).click()
    await expect(page.getByRole('tab', { name: '收藏 1' })).toBeVisible()
    await page.getByRole('combobox', { name: /搜尋/ }).fill('澀谷')
    await expect(page.getByRole('listbox').getByRole('option').first()).toBeVisible()
    await page.getByRole('combobox', { name: /搜尋/ }).press('Escape')
    await page.unroute('**/assets/MapView-*.js')
    await page.getByRole('button', { name: '重試' }).click()
    await mapReady(page)
    await expect(page.getByRole('tab', { name: '收藏 1' })).toBeVisible()
  })
  test('reloading for the map warns first when saved places are only in memory', async ({ page }) => {
    await page.addInitScript(() => {
      IDBFactory.prototype.open = () => {
        throw new DOMException('blocked', 'SecurityError')
      }
    })
    await page.route('**/assets/MapView-*.js', (r) => r.abort())
    await open(page)
    await page.getByRole('button', { name: '收藏「試験食堂 0号」', exact: true }).click()
    await page.getByRole('button', { name: '重試' }).click()
    await page.getByRole('button', { name: '重新載入頁面' }).click()
    const dialog = page.getByRole('dialog', { name: '收藏還沒儲存' })
    await expect(dialog).toBeVisible()
    const saved = page.waitForEvent('download')
    await dialog.getByRole('button', { name: '匯出收藏' }).click()
    await saved
    await dialog.getByRole('button', { name: '取消' }).click()
    await expect(page.getByRole('tab', { name: '收藏 1' })).toBeVisible()
    await page.getByRole('button', { name: '重新載入頁面' }).click()
    await dialog.getByRole('button', { name: '仍要重新載入' }).click()
    await expect(page.getByRole('tab', { name: '收藏', exact: true })).toBeVisible()
  })
  test('reloads for the map at once when nothing would be lost', async ({ page }) => {
    await page.route('**/assets/MapView-*.js', (r) => r.abort())
    await open(page)
    await page.getByRole('button', { name: '收藏「試験食堂 0号」', exact: true }).click()
    await page.getByRole('button', { name: '重試' }).click()
    await page.unroute('**/assets/MapView-*.js')
    await page.getByRole('button', { name: '重新載入頁面' }).click()
    await mapReady(page)
    await expect(page.getByRole('tab', { name: '收藏 1' })).toBeVisible()
  })
  test('the base map comes back with the connection', async ({ page }) => {
    await open(page)
    await page.unroute('https://tiles.openfreemap.org/**')
    let down = true
    let served = 0
    await page.route('https://tiles.openfreemap.org/**', (r) => {
      if (down) return r.abort()
      served++
      return r.fulfill({ json: blank })
    })
    await page.reload()
    await expect(page.getByText('底圖載入失敗', { exact: false })).toBeVisible()
    down = false
    await page.evaluate(() => window.dispatchEvent(new Event('online')))
    await expect(page.getByText('底圖載入失敗', { exact: false })).toHaveCount(0)
    expect(served).toBe(1)
  })
  test('marker images prepared for a replaced base map are not put on the new one', async ({ page }) => {
    await holdFrames(page)
    await page.addInitScript(() => {
      const w = window as unknown as { pictures: (() => void)[] | null; paint: () => void }
      const decode = HTMLImageElement.prototype.decode
      w.pictures = []
      w.paint = () => { const all = w.pictures; w.pictures = null; all?.forEach((go) => go()) }
      HTMLImageElement.prototype.decode = function () {
        return w.pictures ? new Promise<void>((go) => w.pictures?.push(go)).then(() => decode.call(this)) : decode.call(this)
      }
    })
    await open(page)
    await page.unroute('https://tiles.openfreemap.org/**')
    let down = true
    await page.route('https://tiles.openfreemap.org/**', (r) => (down ? r.abort() : r.fulfill({ json: blank })))
    await page.reload()
    await expect(page.getByText('底圖載入失敗', { exact: false })).toBeVisible()
    // The stand-in map has loaded and waits for its images. Now the real one starts to load, and only then do they arrive.
    await page.waitForFunction(() => ((window as unknown as { pictures: unknown[] | null }).pictures?.length ?? 0) > 0)
    down = false
    const answered = page.waitForResponse('https://tiles.openfreemap.org/**')
    await page.evaluate(() => { (window as unknown as { hold: boolean }).hold = true; window.dispatchEvent(new Event('online')) })
    await answered
    await page.waitForTimeout(200)
    await page.evaluate(() => (window as unknown as { paint: () => void }).paint())
    await page.waitForTimeout(500)
    expect(await page.getByTestId('map').getAttribute('data-ready')).toBe('false')
    await page.evaluate(() => (window as unknown as { release: () => void }).release())
    await expect(page.getByText('底圖載入失敗', { exact: false })).toHaveCount(0)
    await mapReady(page)
  })
  test('the map survives a change that arrives while the base map is being replaced', async ({ page }) => {
    await holdFrames(page)
    await open(page)
    await page.unroute('https://tiles.openfreemap.org/**')
    let down = true
    await page.route('https://tiles.openfreemap.org/**', (r) => (down ? r.abort() : r.fulfill({ json: blank })))
    await page.reload()
    await expect(page.getByText('底圖載入失敗', { exact: false })).toBeVisible()
    await mapReady(page)
    down = false
    // MapLibre finishes a new style on the next frame. Holding frames keeps it half loaded.
    const answered = page.waitForResponse('https://tiles.openfreemap.org/**')
    await page.evaluate(() => { (window as unknown as { hold: boolean }).hold = true; window.dispatchEvent(new Event('online')) })
    await answered
    await page.waitForTimeout(200)
    await page.getByRole('combobox', { name: '語言（Language）' }).selectOption('English')
    await page.waitForTimeout(200)
    await page.evaluate(() => (window as unknown as { release: () => void }).release())
    await expect(page.locator('html')).toHaveAttribute('lang', 'en')
    await expect(page.getByTestId('map')).toBeVisible()
    await expect(page.getByText('background map', { exact: false })).toHaveCount(0)
    await mapReady(page)
  })
  test('storage is blocked: notes are not claimed to be saved', async ({ page }) => {
    await page.addInitScript(() => {
      IDBFactory.prototype.open = () => {
        throw new DOMException('blocked', 'SecurityError')
      }
    })
    await open(page, '/?r=fixture-branch-0')
    await page.getByRole('button', { name: '收藏「試験食堂 0号」', exact: true }).last().click()
    await page.getByLabel('筆記').fill('靠窗')
    await expect(page.getByRole('article').getByText('目前無法儲存收藏', { exact: false })).toBeVisible()
    await expect(page.getByText('自動儲存在這個裝置')).toHaveCount(0)
  })
  test('the tile host is down: pins and list still work', async ({ page }) => {
    await open(page)
    await page.unroute('https://tiles.openfreemap.org/**')
    await page.route('https://tiles.openfreemap.org/**', (r) => r.abort())
    await page.reload()
    await expect(page.getByText('底圖載入失敗', { exact: false })).toBeVisible()
    await mapReady(page)
    await expect(rows(page)).toHaveCount(24)
  })
  test('WebGL is missing: the list still works', async ({ page }) => {
    await page.addInitScript(() => {
      HTMLCanvasElement.prototype.getContext = () => null
    })
    await open(page)
    await expect(page.getByText('這個瀏覽器無法顯示地圖')).toBeVisible()
    await page.getByText('試験食堂 0号').click()
    await expect(page.getByRole('article')).toBeVisible()
  })
  test('the dataset is down: retry recovers', async ({ page }) => {
    let down = true
    await page.route('https://tiles.openfreemap.org/**', (r) => r.fulfill({ json: blank }))
    await page.route('**/data/umamap.json', (r) => (down ? r.fulfill({ status: 500 }) : r.fulfill({ json: fixture })))
    await page.goto('/')
    await expect(page.getByText('無法載入餐廳資料')).toBeVisible()
    down = false
    await page.getByRole('button', { name: '重試' }).click()
    await expect(rows(page)).toHaveCount(24)
  })
  test('entries are malformed: they are skipped and counted', async ({ page }) => {
    await open(page, '/', { ...fixture, branches: [...fixture.branches.slice(0, 3), { id: 'fixture-broken' }] })
    await expect(rows(page)).toHaveCount(3)
    await expect(page.getByText('有 1 筆資料格式錯誤', { exact: false })).toBeAttached()
  })
  test('the dataset is empty', async ({ page }) => {
    await open(page, '/', { ...fixture, branches: [] })
    await expect(page.getByText('還沒有已驗證的餐廳')).toBeVisible()
  })
})

test('has no detectable accessibility violations', async ({ page }) => {
  await open(page)
  await expect(rows(page)).toHaveCount(24)
  const check = async (where: string) => {
    await page.waitForTimeout(350)
    const { violations } = await new AxeBuilder({ page }).analyze()
    expect(violations.map((v) => `${where}: ${v.id} ${v.nodes.map((n) => n.target.join(' ')).slice(0, 3).join(' | ')}`)).toEqual([])
  }
  for (const scheme of ['light', 'dark'] as const) {
    await page.emulateMedia({ colorScheme: scheme })
    await check(`${scheme} list`)
    await page.getByRole('button', { name: '篩選', exact: true }).click()
    await check(`${scheme} filters`)
    await page.keyboard.press('Escape')
    await page.getByRole('button', { name: '選單' }).click()
    await check(`${scheme} settings`)
    await page.keyboard.press('Escape')
    await page.getByText('試験食堂 0号').first().click()
    await check(`${scheme} detail`)
    await page.getByRole('button', { name: '返回清單' }).click()
  }
})

test('phone: the sheet moves by drag and by keyboard', async ({ page }) => {
  test.skip(!isPhone(page), 'phone layout only')
  await open(page)
  const sheet = page.locator('section[data-snap]')
  await expect(sheet).toHaveAttribute('data-snap', 'half')
  const handle = sheet.getByRole('button').first()
  await handle.press('ArrowUp')
  await expect(sheet).toHaveAttribute('data-snap', 'full')
  await page.getByRole('button', { name: '看地圖' }).click()
  await expect(sheet).toHaveAttribute('data-snap', 'peek')
  await page.waitForTimeout(400)
  const box = await handle.boundingBox()
  if (!box) throw new Error('no handle')
  await page.mouse.move(195, box.y + 14)
  await page.mouse.down()
  await page.mouse.move(195, box.y - 250, { steps: 8 })
  await page.waitForTimeout(150)
  await page.mouse.up()
  await expect(sheet).toHaveAttribute('data-snap', 'half')
})
