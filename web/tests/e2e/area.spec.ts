import AxeBuilder from '@axe-core/playwright'
import type { Page, Route } from '@playwright/test'
import { areaFixture } from '../fixtures/dataset'
import { expect, isPhone, mapReady, open, test } from './helpers'

const COUNT = 800
const FILE = '**/data/areas/ueno.json'

/** Serves the synthetic area and notes every host the page talks to. */
async function openArea(page: Page, { path = '/', count = COUNT, answer }: { path?: string; count?: number; answer?: (r: Route) => Promise<void> } = {}) {
  const asked: string[] = []
  const hosts = new Set<string>()
  page.on('request', (r) => {
    const { protocol, hostname, pathname } = new URL(r.url())
    if (protocol.startsWith('http')) hosts.add(hostname)
    if (pathname.startsWith('/data/areas/')) asked.push(pathname)
  })
  await page.route(FILE, answer ?? ((r) => r.fulfill({ json: areaFixture(count) })))
  await open(page, path)
  return { asked, hosts: () => [...hosts].sort() }
}
const theSwitch = (page: Page) => page.getByRole('switch')
const places = (page: Page) => page.locator('#places [data-place]')
const place = (page: Page, n: number) => page.locator(`#places [data-place="fixture-osm-${n}"]`)
const recommended = (page: Page) => page.locator('#places [data-branch]')
const others = (page: Page) => page.getByRole('region', { name: /上野站周邊其他店家/ })
/** The middle of the map that is left visible beside the panels. */
async function middle(page: Page, detailOpen: boolean) {
  const box = await page.getByTestId('map').boundingBox()
  const wide = (page.viewportSize()?.width ?? 0) >= 1200
  if (!box) throw new Error('no map')
  const pad = isPhone(page) ? { top: 132, bottom: 450, left: 28, right: 28 } : { top: 72, bottom: 48, left: detailOpen && wide ? 448 : 48, right: 64 }
  return [box.x + (pad.left + box.width - pad.right) / 2, box.y + (pad.top + box.height - pad.bottom) / 2] as const
}
const switchOn = async (page: Page) => {
  await theSwitch(page).click()
  await expect(others(page)).toBeVisible()
}

test('the area stays off, and its file unloaded, until it is switched on', async ({ page }) => {
  const { asked } = await openArea(page)
  await mapReady(page)
  await expect(recommended(page)).toHaveCount(24)
  await expect(theSwitch(page)).not.toBeChecked()
  await expect(places(page)).toHaveCount(0)
  await expect(others(page)).toHaveCount(0)
  await page.waitForTimeout(500)
  expect(asked).toEqual([])

  await switchOn(page)
  await expect(theSwitch(page)).toBeChecked()
  // One entry is the same place as a recommended one, so it is not repeated.
  await expect(page.getByText('推薦 24 間，其他 799 間')).toBeVisible()
  await expect(place(page, 2)).toHaveCount(0)
  await expect(recommended(page)).toHaveCount(24)
  await expect(others(page)).toContainText('我們沒有查證')
  await expect(places(page)).toHaveCount(50)
  await others(page).getByRole('button', { name: '再顯示 50 間（還有 749 間）' }).click()
  await expect(places(page)).toHaveCount(100)

  await theSwitch(page).click()
  await expect(others(page)).toHaveCount(0)
  await expect(page.getByText('24 間餐廳').first()).toBeVisible()
  await theSwitch(page).click()
  await expect(others(page)).toBeVisible()
  expect(asked).toHaveLength(1)
})

for (const [what, answer] of [
  ['missing', (r: Route) => r.fulfill({ status: 404 })],
  ['a web page instead of data', (r: Route) => r.fulfill({ contentType: 'text/html', body: '<!doctype html>' })],
  ['broken', (r: Route) => r.fulfill({ json: { schemaVersion: 1, id: 'ueno', places: 'none' } })],
  ['unreachable', (r: Route) => r.abort()],
] as const) {
  test(`says so when the area file is ${what}, and the rest still works`, async ({ page }) => {
    let bad = true
    await openArea(page, { answer: (r) => (bad ? answer(r) : r.fulfill({ json: areaFixture(40) })) })
    await theSwitch(page).click()
    const problem = page.getByRole('alert').filter({ hasText: '無法載入上野站周邊的店家，推薦餐廳不受影響' })
    await expect(problem).toBeVisible()
    await expect(recommended(page)).toHaveCount(24)
    await expect(page.getByText('24 間餐廳').first()).toBeVisible()
    bad = false
    await problem.getByRole('button', { name: '重試' }).click()
    await expect(page.getByText('推薦 24 間，其他 39 間')).toBeVisible()
    await expect(problem).toHaveCount(0)
  })
}

test('bad entries are left out and counted', async ({ page }) => {
  const raw = areaFixture(10)
  await openArea(page, { answer: (r) => r.fulfill({ json: { ...raw, places: [...raw.places, { id: 'fixture-osm-x' }, null] } }) })
  await switchOn(page)
  await expect(places(page)).toHaveCount(9)
  await expect(others(page)).toContainText('有 2 筆資料格式錯誤')
})

test('a place page shows known facts, says it is unchecked and offers no ranking or saving', async ({ page }) => {
  const { hosts } = await openArea(page)
  await switchOn(page)
  await page.getByRole('button', { name: '看其他 799 間' }).click()
  await place(page, 0).click()
  const detail = page.getByRole('article')
  await expect(page).toHaveURL(/\?area=ueno&p=fixture-osm-0$/)
  await expect(detail.getByRole('heading', { level: 2 })).toHaveText('見本酒場 0番')
  await expect(detail.getByRole('heading', { level: 2 })).toBeFocused()
  await expect(detail.getByRole('note')).toContainText('這家店來自 OpenStreetMap，我們沒有查證。目前的資料中沒有創作者推薦這家店。')
  for (const text of ['樣品酒場 0號', '上野店', '居酒屋', '離上野站直線 10 m', '24 小時營業', '東京都試験区上野1-1']) await expect(detail.getByText(text, { exact: true })).toBeVisible()
  await expect(detail.getByText('地圖資料日期 2026年12月22日', { exact: false })).toHaveCount(2)
  await expect(detail.getByText('為什麼推薦')).toHaveCount(0)
  await expect(detail.getByText('推薦這家店的短影音')).toHaveCount(0)
  await expect(detail.getByText('查證', { exact: true })).toHaveCount(0)
  await expect(page.locator('button[aria-label^="收藏「見本"]')).toHaveCount(0)
  for (const [name, href] of [
    ['Google 地圖', /travelmode=walking/], ['Apple 地圖', /dirflg=w/], ['example.com', 'https://example.com/fixture-place'],
    ['instagram.com/fixture_place', 'https://www.instagram.com/fixture_place/'], ['facebook.com/fixture.place', 'https://www.facebook.com/fixture.place'],
  ] as const) {
    const link = detail.getByRole('link', { name, exact: true })
    await expect(link).toHaveAttribute('href', href)
    await expect(link).toHaveAttribute('rel', 'noopener noreferrer')
  }
  expect(hosts()).toEqual(['localhost', 'tiles.openfreemap.org'])

  await page.goBack()
  await expect(detail).toHaveCount(0)
  await expect(place(page, 0)).toBeFocused()

  // Nearly everything about this one is unknown, and the page says so.
  await page.goto('/?area=ueno&p=fixture-osm-41')
  await expect(detail.getByText('尚無資料')).toBeVisible()
  for (const fact of ['地址', '營業時間', '官方網站']) await expect(detail.locator('dt', { hasText: fact }).locator('xpath=following-sibling::dd').first()).toHaveText('未知')
})

test('reels found for a place are links, with no claim beyond them', async ({ page }) => {
  await openArea(page, { path: '/?area=ueno&p=fixture-osm-1' })
  const detail = page.getByRole('article')
  await expect(detail.getByRole('heading', { level: 2 })).toHaveText('見本酒場 1番')
  await expect(detail.getByRole('note')).toContainText('除了下方列出的短影音')
  await expect(detail.getByRole('link', { name: '在 TikTok 觀看' })).toHaveAttribute('href', 'https://www.tiktok.com/@fixture/video/1234567890123456789')
  await expect(detail.getByRole('link', { name: '在 Instagram 觀看' })).toHaveAttribute('href', 'https://www.instagram.com/reel/AAAAAAAAAAA/')
  await expect(detail.getByText('Instagram 創作者')).toBeVisible()
  await page.getByRole('button', { name: '返回清單' }).click()
  await expect(place(page, 1)).toContainText('2 則短影音')
})

test('reel searches are built from the name, open safely and contact nobody before a tap', async ({ page, context }) => {
  const { hosts } = await openArea(page, { path: '/?area=ueno&p=fixture-osm-40' })
  const check = async (query: string) => {
    const q = encodeURIComponent(query)
    for (const [name, href] of [
      ['搜尋 TikTok', `https://www.tiktok.com/search?q=${q}`], ['搜尋 Instagram', `https://www.instagram.com/explore/search/keyword/?q=${q}`],
      ['搜尋 YouTube', `https://www.youtube.com/results?search_query=${q}%20shorts`], ['搜尋 Facebook', `https://www.facebook.com/search/videos/?q=${q}`],
    ] as const) {
      const link = page.getByRole('article').getByRole('link', { name, exact: true })
      await expect(link).toHaveAttribute('href', href)
      await expect(link).toHaveAttribute('target', '_blank')
      await expect(link).toHaveAttribute('rel', 'noopener noreferrer')
    }
    await expect(page.getByText(`會以「${query}」搜尋。這是各平台的搜尋結果，不是查證過的推薦`, { exact: false })).toContainText('TikTok、Instagram 和 Facebook 會要求登入')
  }
  await check('見本酒場 40番 上野')
  await page.waitForTimeout(500)
  expect(hosts()).toEqual(['localhost', 'tiles.openfreemap.org'])

  await context.route(/tiktok/, (r) => r.fulfill({ contentType: 'text/html', body: 'stub' }))
  const tab = context.waitForEvent('page')
  await page.getByRole('link', { name: '搜尋 TikTok' }).click()
  await expect(await tab).toHaveURL(/^https:\/\/www\.tiktok\.com\/search\?q=/)

  // Recommended places have the same searches: with the branch if known, otherwise with the area.
  await page.goto('/?r=fixture-branch-0')
  await check('試験食堂 0号 試験店')
  await page.goto('/?r=fixture-branch-1')
  await check('試験食堂 1号 新宿')
})

test('search lists other places in their own group, only while the area is on', async ({ page }) => {
  await openArea(page)
  const box = page.getByRole('combobox', { name: /搜尋/ })
  await box.fill('見本酒場 77')
  await expect(page.getByText('找不到「見本酒場 77」')).toBeVisible()
  await box.press('Escape')
  await switchOn(page)
  await box.fill('食堂 0号')
  await expect(page.getByRole('listbox').getByRole('group', { name: '餐廳' }).getByRole('option')).not.toHaveCount(0)
  await expect(page.getByRole('listbox').getByRole('group', { name: '上野站周邊其他店家' })).toHaveCount(0)
  await box.fill('見本酒場 77')
  const group = page.getByRole('listbox').getByRole('group', { name: '上野站周邊其他店家' })
  await expect(group.getByRole('option').first()).toContainText('見本酒場 77番')
  await box.press('Enter')
  await expect(page.getByRole('article').getByRole('heading', { level: 2 })).toHaveText('見本酒場 77番')
})

test('filters apply where the data allows and say what they had to leave out', async ({ page }) => {
  await openArea(page, { count: 80 })
  await switchOn(page)
  await page.getByRole('button', { name: '篩選', exact: true }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByRole('button', { name: '蕎麥麵' }).click()
  await page.keyboard.press('Escape')
  await expect(others(page).locator('[data-place]').first()).toContainText('蕎麥麵')
  await expect(others(page)).toContainText('間料理種類未知，未列出')
  await expect(page.getByText('沒有符合條件的餐廳')).toBeVisible()
  await page.getByRole('button', { name: /^篩選，已套用/ }).click()
  await dialog.getByRole('button', { name: '全部清除' }).click()
  await dialog.getByRole('button', { name: '營業中' }).click()
  await page.keyboard.press('Escape')
  await expect(others(page)).toContainText('間符合條件但營業時間未知')
  await expect(place(page, 0)).toContainText('營業中')
  await page.getByRole('button', { name: /^篩選，已套用/ }).click()
  await dialog.getByRole('button', { name: '全部清除' }).click()
  await dialog.getByRole('radio', { name: '¥2,000 以內' }).click()
  await page.keyboard.press('Escape')
  await expect(others(page)).toContainText('預算、觀眾、短影音語言和探索方式需要創作者的資料，有 79 間沒有這些資料，未列出')
  await expect(places(page)).toHaveCount(0)
})

test('dots open a place, come closer first, and list the ones that stand too close together', async ({ page }) => {
  // One lone place in the middle, and three on nearly the same spot elsewhere.
  const raw = areaFixture(5)
  const [lone, a, , b, c] = raw.places
  if (!lone || !a || !b || !c) throw new Error('fixture')
  Object.assign(lone, raw.center)
  for (const [i, p] of [a, b, c].entries()) Object.assign(p, { lat: raw.center.lat + 0.004, lng: raw.center.lng + i * 0.000005 })
  await openArea(page, { answer: (r) => r.fulfill({ json: raw }) })
  await mapReady(page)
  await switchOn(page)
  await page.waitForTimeout(1500)
  await page.mouse.click(...await middle(page, false))
  await expect(page.getByRole('article')).toHaveCount(0)
  await page.waitForTimeout(1200)
  await page.mouse.click(...await middle(page, false))
  await expect(page.getByRole('article').getByRole('heading', { level: 2 })).toHaveText('見本酒場 0番')

  // Opening one of the three centres the map on them.
  await page.getByRole('button', { name: '返回清單' }).click()
  await place(page, 3).click()
  await page.waitForTimeout(1500)
  await page.getByRole('button', { name: '返回清單' }).click()
  await page.waitForTimeout(500)
  await page.mouse.click(...await middle(page, true))
  await expect(places(page)).toHaveCount(3)
  await expect(page.getByRole('button', { name: '清除 地圖範圍內' })).toBeAttached()
  await expect(others(page).getByRole('heading')).toBeFocused()
})

test('a tap on close dots replaces the open place with their list', async ({ page }) => {
  // Below 1200 px the open place covers the list, just as it does on a phone.
  if (!isPhone(page)) await page.setViewportSize({ width: 1000, height: 900 })
  const raw = areaFixture(5)
  const [lone, a, , b, c] = raw.places
  if (!lone || !a || !b || !c) throw new Error('fixture')
  Object.assign(lone, raw.center)
  for (const [i, p] of [a, b, c].entries()) Object.assign(p, { lat: raw.center.lat - 0.000225, lng: raw.center.lng + i * 0.000005 })
  await openArea(page, { answer: (r) => r.fulfill({ json: raw }) })
  await mapReady(page)
  await switchOn(page)
  await place(page, 0).click()
  await expect(page.getByRole('article')).toBeVisible()
  await page.waitForTimeout(1500)
  // 25 metres south of the open place, at zoom 17.5.
  const [x, y] = await middle(page, true)
  await page.mouse.click(x, y + 73)
  await expect(page.getByRole('article')).toHaveCount(0)
  await expect(places(page)).toHaveCount(3)
  await expect(others(page).getByRole('heading')).toBeInViewport()
  await expect(others(page).getByRole('heading')).toBeFocused()
  await expect(page).toHaveURL(/\/$/)
  await page.getByRole('button', { name: '清除 地圖範圍內' }).click()
  await expect(places(page)).toHaveCount(4)
})

test('the tab stops saying recommended while it also lists other places', async ({ page }) => {
  await openArea(page, { count: 80 })
  await expect(page.getByRole('tab', { selected: true })).toHaveText('推薦餐廳')
  await switchOn(page)
  await expect(page.getByRole('tab', { selected: true })).toHaveText('店家')
  await theSwitch(page).click()
  await expect(page.getByRole('tab', { selected: true })).toHaveText('推薦餐廳')
})

test('the switch says that the list may be incomplete', async ({ page }) => {
  await openArea(page, { count: 5 })
  await expect(page.locator('label', { has: theSwitch(page) })).toContainText('可能不完整')
  await expect(page.locator('label', { has: theSwitch(page) })).not.toContainText('所有')
})

test('switching off with one of its places open keeps focus on the switch', async ({ page }) => {
  test.skip(isPhone(page), 'on phones an open place covers the switch')
  await openArea(page, { count: 8 })
  await switchOn(page)
  await page.locator('[data-place="fixture-osm-1"]').click()
  await expect(page.getByRole('article').getByRole('heading', { level: 2 })).toBeFocused()
  await theSwitch(page).click()
  await expect(page.getByRole('article')).toHaveCount(0)
  await expect(theSwitch(page)).toBeFocused()
  // With the keyboard too, and closing in the usual way still leads back to the row.
  await page.keyboard.press('Space')
  await page.locator('[data-place="fixture-osm-1"]').click()
  await theSwitch(page).focus()
  await page.keyboard.press('Space')
  await expect(page.getByRole('article')).toHaveCount(0)
  await expect(theSwitch(page)).toBeFocused()
  await page.keyboard.press('Space')
  await page.locator('[data-place="fixture-osm-1"]').click()
  await page.getByRole('button', { name: '返回清單' }).click()
  await expect(page.locator('[data-place="fixture-osm-1"]')).toBeFocused()
})

test('switching off takes away a category that only the other places have', async ({ page }) => {
  await openArea(page, { count: 80 })
  await switchOn(page)
  const filters = page.getByRole('group', { name: '篩選' })
  await filters.getByRole('button', { name: '蕎麥麵' }).click()
  await filters.getByRole('button', { name: '拉麵' }).click()
  await expect(page.getByRole('button', { name: '篩選，已套用 2 項' })).toBeVisible()
  await theSwitch(page).click()
  await expect(filters.getByRole('button', { name: '蕎麥麵' })).toHaveCount(0)
  await expect(filters.getByRole('button', { name: '拉麵' })).toHaveAttribute('aria-pressed', 'true')
  await expect(page.getByRole('button', { name: '篩選，已套用 1 項' })).toBeVisible()
  await filters.getByRole('button', { name: '拉麵' }).click()
  await expect(recommended(page)).toHaveCount(24)
})

test('the filter dialog counts unknown hours in both lists', async ({ page }) => {
  await openArea(page, { count: 80 })
  await switchOn(page)
  await page.getByRole('button', { name: '篩選', exact: true }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByRole('button', { name: '營業中' }).click()
  // Of 24 recommended places 6 have no hours. Of the 79 others, only every tenth has any.
  await expect(dialog.getByText('另有 77 間符合條件但營業時間未知', { exact: false })).toBeVisible()
})

test('showing more by keyboard continues at the first new row', async ({ page }) => {
  await openArea(page, { count: 120 })
  await switchOn(page)
  for (const first of [50, 100]) {
    await others(page).getByRole('button', { name: /^再顯示/ }).press('Enter')
    await expect(places(page).nth(first)).toBeFocused()
    await expect(places(page).nth(first)).toBeInViewport()
  }
  await expect(others(page).getByRole('button', { name: /^再顯示/ })).toHaveCount(0)
})

test('reels filed under a recommended place are shown there as extras', async ({ page }) => {
  const video = { platform: 'tiktok', url: 'https://www.tiktok.com/@fixture/video/1234567890123456789', title: null, creator: null, creatorUrl: null, checkedAt: '2026-12-20' }
  const raw = areaFixture(10)
  // Two entries for the same place. One reel is already there, one is listed twice, and one is not where it says.
  Object.assign(raw.places[2] ?? {}, { videos: [video, { ...video, platform: 'youtube', url: 'https://youtu.be/AAAAAAAAAAA?si=x' }] })
  Object.assign(raw.places[5] ?? {}, {
    branchId: 'fixture-branch-0',
    videos: [{ ...video, url: 'https://m.tiktok.com/@fixture/video/1234567890123456789?lang=ja' }, { ...video, platform: 'instagram', url: 'https://www.instagram.com/reel/AAAAAAAAAAA/' }, { ...video, platform: 'instagram', url: 'https://example.com/reel/BBBBBBBBBBB/' }],
  })
  await openArea(page, { path: '/?r=fixture-branch-0', answer: (r) => r.fulfill({ json: raw }) })
  const extras = page.getByRole('article').locator('section', { has: page.getByRole('heading', { name: '其他短影音（不計入推薦）' }) })
  await expect(page.getByRole('article')).toBeVisible()
  await expect(extras).toHaveCount(0)
  await page.getByRole('button', { name: '返回清單' }).click()
  await switchOn(page)
  await expect(page.getByText('推薦 24 間，其他 8 間')).toBeVisible()
  await page.locator('#places [data-branch="fixture-branch-0"]').click()
  await expect(extras.getByRole('listitem')).toHaveCount(2)
  await expect(extras.getByRole('link', { name: '在 TikTok 觀看' })).toHaveAttribute('href', video.url)
  await expect(extras.getByRole('link', { name: '在 Instagram 觀看' })).toHaveAttribute('href', 'https://www.instagram.com/reel/AAAAAAAAAAA/')
  await expect(extras).toContainText('不代表我們查證過店家資訊')
  await expect(page.getByRole('article').getByText('2 位不同的創作者推薦')).toBeVisible()
})

test('a shared address opens the place, or explains that it is gone', async ({ page }) => {
  await openArea(page, { path: '/?area=ueno&p=fixture-osm-7' })
  await expect(page.getByRole('heading', { level: 2, name: '見本酒場 7番' })).toBeVisible()
  await page.goto('/?area=ueno&p=fixture-osm-2')
  await expect(page.getByRole('article').getByRole('heading', { level: 2 })).toHaveText('試験食堂 0号')
  await expect(page).toHaveURL(/\?r=fixture-branch-0$/)
  await page.goto('/?area=ueno&p=fixture-gone')
  await expect(page.getByText('找不到連結中的餐廳', { exact: false })).toBeVisible()
  await expect(page).toHaveURL(/\/$/)
})

for (const [lang, on, incomplete, note, kind] of [
  ['en', 'Show other food places near Ueno Station', 'may be incomplete', 'No creator in our data recommends it.', 'Izakaya'],
  ['ja', '上野駅周辺のその他のお店を表示', '載っていないお店もあり', '当サイトで確認した情報ではありません', '居酒屋'],
] as const) {
  test(`reads well in ${lang}`, async ({ page }) => {
    await page.addInitScript((l) => localStorage.setItem('umamap.prefs', JSON.stringify({ lang: l })), lang)
    await openArea(page, { count: 40 })
    await expect(page.locator('label', { has: page.getByRole('switch', { name: on }) })).toContainText(incomplete)
    await page.getByRole('switch', { name: on }).click()
    await place(page, 0).click()
    await expect(page.getByRole('note')).toContainText(note)
    await expect(page.getByRole('article').getByText(kind, { exact: true })).toBeVisible()
    await expect(page.locator('body')).not.toContainText(/\{\w+[|}]/)
  })
}

test('fits small phones and has no detectable accessibility violations', async ({ page }) => {
  await openArea(page, { count: 120 })
  await switchOn(page)
  const sideways = () => page.evaluate(() => [
    document.documentElement.scrollWidth - innerWidth, document.documentElement.scrollHeight - innerHeight,
    ...[...document.querySelectorAll('[data-scroller]')].map((el) => el.scrollWidth - el.clientWidth),
  ].filter((n) => n > 0))
  const check = async (where: string) => {
    await page.waitForTimeout(350)
    const { violations } = await new AxeBuilder({ page }).analyze()
    expect(violations.map((v) => `${where}: ${v.id} ${v.nodes.map((n) => n.target.join(' ')).slice(0, 3).join(' | ')}`)).toEqual([])
    if (!isPhone(page)) return
    for (const width of [320, 375]) {
      await page.setViewportSize({ width, height: 640 })
      expect(await sideways(), `${where} ${width}`).toEqual([])
    }
  }
  for (const scheme of ['light', 'dark'] as const) {
    await page.emulateMedia({ colorScheme: scheme })
    await check(`${scheme} list`)
    for (const n of [0, 1, 40]) {
      await place(page, n).click()
      await check(`${scheme} place ${n}`)
      await page.getByRole('button', { name: '返回清單' }).click()
    }
  }
})
