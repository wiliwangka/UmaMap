import AxeBuilder from '@axe-core/playwright'
import type { Page } from '@playwright/test'
import { LANGS, type Lang } from '../../src/types'
import { areaFixture, fixture, reelsFixture } from '../fixtures/dataset'
import { OTHER_LINKS } from '../fixtures/links'
import { entry, expect, isPhone, mapReady, open, test, useLang } from './helpers'

/** The reels of the first place, in the order in which they appear to readers of English. No reel is in English. */
const REELS: { id: string; platform: string; by: string; href: string; language?: Lang }[] = [
  { id: 'tt', platform: 'TikTok', by: 'Fixture Creator T', href: 'https://www.tiktok.com/@fixture/video/1234567890123456789' },
  { id: 'reel', platform: 'Instagram', by: 'Fixture Creator I', href: 'https://www.instagram.com/reel/AAAAAAAAAAA/' },
  { id: 'fb', platform: 'Facebook', by: 'Fixture Creator F', href: 'https://www.facebook.com/reel/1234567890123456' },
  { id: 'short', platform: 'YouTube Shorts', by: 'Fixture Creator Y', href: 'https://www.youtube.com/shorts/CCCCCCCCCCC' },
  { id: '0', platform: 'YouTube Shorts', by: 'Fixture Creator A', href: 'https://www.youtube.com/shorts/AAAAAAAAAAA', language: 'zh-Hant' },
  { id: '1', platform: 'Instagram', by: 'Fixture Creator B', href: 'https://www.instagram.com/reel/BBBBBBBBBBB/', language: 'ja' },
  { id: 'tt-2', platform: 'TikTok', by: 'Fixture Creator T', href: 'https://www.tiktok.com/@fixture/video/1234567890123456780' },
]
/** The one in the reader's own language comes first. */
const inOrder = (lang: Lang) => [...REELS.filter((r) => r.language === lang), ...REELS.filter((r) => r.language !== lang)]
/** What the label shows, and what a screen reader says instead. */
const LABEL = { 'zh-Hant': ['中文', '繁體中文內容'], en: [], ja: ['日本語', '日本語'] }
const WATCH = { 'zh-Hant': (p: string) => `在 ${p} 觀看`, en: (p: string) => `Watch on ${p}`, ja: (p: string) => `${p}で見る` }
/** Of the seven. */
const SHOWN = 2
const MORE = { 'zh-Hant': '+5 則短影音，打開「試験食堂 0号」', en: '+5 more reels, open Fixture Diner 0', ja: '+5本のショート動画、「試験食堂 0号」を開く' }

const TITLE = { 'zh-Hant': '推薦這家店的短影音', en: 'Reels recommending this place', ja: 'このお店を紹介しているショート動画' }

const reelList = (page: Page) => page.getByRole('article').locator('section')
  .filter({ has: page.locator('h3', { hasText: new RegExp(Object.values(TITLE).join('|')) }) }).getByRole('listitem')

test.describe('reels in the list', () => {
  for (const lang of LANGS) {
    test(`a line of links and a count of the rest, in ${lang}`, async ({ page }) => {
      await useLang(page, lang)
      await open(page, '/', reelsFixture)
      const links = entry(page, 0).getByRole('list', { name: TITLE[lang] }).getByRole('link')
      await expect(links).toHaveCount(SHOWN)
      for (const [i, { platform, by, href, language }] of inOrder(lang).slice(0, SHOWN).entries()) {
        const [label = '', spoken = ''] = language === lang ? LABEL[lang] : []
        await expect(links.nth(i)).toHaveText(`${platform} ${label}${spoken} ${by}`)
        await expect(links.nth(i)).toHaveAccessibleName([platform, spoken, by].filter(Boolean).join(' '))
        await expect(links.nth(i)).toHaveAttribute('href', href)
        await expect(links.nth(i)).toHaveAttribute('target', '_blank')
        await expect(links.nth(i)).toHaveAttribute('rel', 'noopener noreferrer')
      }
      const more = entry(page, 0).getByRole('button', { name: MORE[lang] })
      await expect(more).toHaveText(`+${REELS.length - SHOWN}`)
      await more.click()
      await expect(page).toHaveURL(/\?r=fixture-branch-0$/)
      await expect(reelList(page)).toHaveCount(REELS.length)
    })
  }

  test('no count when every reel is shown, and no link or button inside another', async ({ page }) => {
    await open(page)
    await expect(entry(page, 0).getByRole('link')).toHaveCount(2)
    await expect(entry(page, 1).getByRole('link')).toHaveCount(1)
    await expect(entry(page, 0).getByText(/^\+\d/)).toHaveCount(0)
    await expect(page.locator(':is(a, button) :is(a, button)')).toHaveCount(0)
  })

  test('a tap opens the reel in a new tab and leaves the list as it was', async ({ page, context }) => {
    await context.route(/tiktok/, (r) => r.fulfill({ contentType: 'text/html', body: 'stub' }))
    await open(page, '/', reelsFixture)
    const tab = context.waitForEvent('page')
    await entry(page, 0).getByRole('link', { name: /TikTok/ }).click()
    await expect(await tab).toHaveURL(REELS[0]?.href ?? '')
    await page.waitForTimeout(200)
    await expect(page.getByRole('article')).toHaveCount(0)
    await expect(page).toHaveURL(/\/$/)
    await expect(entry(page, 0).getByRole('link')).toHaveCount(2)
  })

  test('the keyboard goes from the place to saving, its reels, the rest, and then the next place', async ({ page, browserName }) => {
    await open(page, '/', reelsFixture)
    // Safari only reaches links with Option.
    const next = browserName === 'webkit' ? 'Alt+Tab' : 'Tab'
    const row = entry(page, 0)
    await row.locator('[data-branch]').focus()
    const order = [row.getByRole('button', { name: '收藏「試験食堂 0号」' }), ...[0, 1].map((i) => row.getByRole('link').nth(i)), row.getByRole('button', { name: /^\+5/ }), entry(page, 1).locator('[data-branch]')]
    for (const stop of order) {
      await page.keyboard.press(next)
      await expect(stop).toBeFocused()
    }
  })

  test('are big enough to tap, stay on one line and inside the margins, also with long platform names', async ({ page }) => {
    // Three from YouTube and one from TikTok; four from YouTube; one from YouTube among five; the widest three; three and a count.
    const more = ['s1', 's2', 's3', 's4'].map((id, i) => ({ ...reelsFixture.posts[0], id: `fixture-post-${id}`, url: `https://www.youtube.com/shorts/DDDDDDDDDD${i}` }))
    const sets = [['s1', 's2', 's3', 'tt'], ['s1', 's2', 's3', 's4'], ['tt', 'reel', 'short', 'fb', '1'], null, ['short', 'reel', 'fb'], ['tt', 'reel', 'fb', '1']]
    const data = {
      ...reelsFixture, posts: [...reelsFixture.posts, ...more],
      creators: reelsFixture.creators.map((c) => ({ ...c, name: `${c.name} with a rather long channel name` })),
      branches: reelsFixture.branches.map((b, i) => (sets[i] ? { ...b, mentions: sets[i].map((id) => ({ postId: `fixture-post-${id}`, timestampSeconds: null })) } : b)),
    }
    for (const width of isPhone(page) ? [360, 390, 430] : [1440]) {
      await page.setViewportSize({ width, height: 844 })
      await open(page, '/', data)
      for (const [n, shown, rest] of [[0, 2, '+2'], [1, 2, '+2'], [2, 2, '+3'], [3, 1, null], [4, 2, '+1'], [5, 2, '+2']] as const) {
        const row = entry(page, n)
        await expect(row.getByRole('link')).toHaveCount(shown)
        const targets = rest ? [...await row.getByRole('link').all(), row.getByRole('button', { name: /^\+/ })] : await row.getByRole('link').all()
        if (rest) await expect(targets.at(-1) ?? row).toHaveText(rest)
        const boxes = await Promise.all(targets.map(async (el) => (await el.boundingBox()) ?? { x: 0, y: 0, width: 0, height: 0 }))
        for (const [i, box] of boxes.entries()) {
          expect(box.height, `${width} ${n}`).toBeGreaterThanOrEqual(44)
          expect(box.width, `${width} ${n}`).toBeGreaterThanOrEqual(44)
          expect(box.y, `${width} ${n}: on one line`).toBe(boxes[0]?.y)
          const before = boxes[i - 1]
          if (before) expect(box.x, `${width} ${n}: no overlap`).toBeGreaterThanOrEqual(before.x + before.width)
        }
        // The margin of the text above: 20 px beside the border on desktop, 16 px on phones.
        const right = Math.max(...await row.getByRole('list').evaluate((el) => [...el.querySelectorAll('*')].flatMap((x) => {
          const text = document.createRange()
          text.selectNodeContents(x)
          // Text can be wider than its box, but not where it is cut with an ellipsis.
          return [x.getBoundingClientRect().right, x.childElementCount > 0 || x.classList.contains('truncate') ? 0 : text.getBoundingClientRect().right]
        })))
        expect(right, `${width} ${n}: inside the margin`).toBeLessThanOrEqual((isPhone(page) ? width - 16 : 379) + 0.5)
        // The label leaves room for the name of the creator.
        for (const link of await row.getByRole('link').all()) expect((await link.locator('.truncate').boundingBox())?.width, `${width} ${n}: name`).toBeGreaterThanOrEqual(30)
        // All that the reels add to an entry. Its own height is a guess until it has been on screen.
        expect((await row.getByRole('list').boundingBox())?.height).toBeLessThanOrEqual(52)
      }
    }
  })
})

test.describe('reels of an opened place', () => {
  for (const lang of LANGS) {
    test(`come first, name the platform and contact nobody, in ${lang}`, async ({ page }) => {
      const hosts = new Set<string>()
      page.on('request', (r) => {
        const { protocol, hostname } = new URL(r.url())
        if (protocol.startsWith('http')) hosts.add(hostname)
      })
      await useLang(page, lang)
      await open(page, '/?r=fixture-branch-0', reelsFixture)
      await mapReady(page)
      const items = reelList(page)
      await expect(items).toHaveCount(REELS.length)
      for (const [i, { platform, by, href }] of inOrder(lang).entries()) {
        const button = items.nth(i).locator('a.btn')
        await expect(items.nth(i).getByTestId('platform')).toHaveText(platform)
        await expect(items.nth(i)).toContainText(by)
        await expect(button).toHaveAccessibleName(WATCH[lang](platform))
        await expect(button).toHaveAttribute('href', href)
        await expect(button).toHaveAttribute('target', '_blank')
        await expect(button).toHaveAttribute('rel', 'noopener noreferrer')
      }
      const headings = await page.getByRole('article').locator('h2, h3, .h-sec').allTextContents()
      expect(headings[1]).toBe(TITLE[lang])
      expect(headings[2]).toBe({ 'zh-Hant': '步行路線', en: 'Walking directions', ja: '徒歩ルート' }[lang])
      await page.waitForTimeout(500)
      await expect(page.locator('iframe, video, embed, object, img')).toHaveCount(0)
      expect([...hosts].sort()).toEqual(['localhost', 'tiles.openfreemap.org'])
    })
  }

  test('show title, language and date only when they are known', async ({ page }) => {
    await open(page, '/?r=fixture-branch-0', reelsFixture)
    const items = reelList(page)
    await expect(items.nth(1)).toHaveText('Fixture Creator TTikTok在 TikTok 觀看')
    await expect(items.nth(0)).toHaveText('Fixture Creator AYouTube Shorts繁體中文內容2026年11月1日 發布Fixture reel在 YouTube Shorts 觀看')
    await expect(items.nth(0).getByText('Fixture reel')).toHaveAttribute('lang', 'zh-Hant')
    await expect(items.nth(5)).toHaveText('Fixture Creator BInstagram日文內容在 Instagram 觀看')
    const { violations } = await new AxeBuilder({ page }).include('article').analyze()
    expect(violations).toEqual([])
  })

  test('can be filtered by language, and those come first', async ({ page }) => {
    // The first place has reels in both languages, the second only in Chinese, the third only in Japanese.
    const only = (id: string) => [{ postId: `fixture-post-${id}`, timestampSeconds: null }]
    await open(page, '/', { ...reelsFixture, branches: reelsFixture.branches.map((b, i) => (i === 0 ? b : { ...b, mentions: only(i % 2 ? '0' : '1') })) })
    await page.getByRole('button', { name: /^篩選/ }).first().click()
    const choice = page.getByRole('dialog').getByRole('button', { name: '日文', exact: true })
    await expect(page.getByRole('dialog').getByRole('button', { name: '中文', exact: true })).toBeVisible()
    await choice.click()
    await expect(choice).toHaveAttribute('aria-pressed', 'true')
    await page.getByRole('dialog').getByRole('button', { name: /^顯示/ }).click()
    await expect(entry(page, 0).getByTestId('reel-language').first()).toContainText('日文')
    await expect(entry(page, 1)).toHaveCount(0)
    await expect(entry(page, 2)).toHaveCount(1)
  })

  test('open in a new tab and leave the place where it was', async ({ page, context }) => {
    await context.route(/tiktok/, (r) => r.fulfill({ contentType: 'text/html', body: 'stub' }))
    await open(page, '/?r=fixture-branch-0', reelsFixture)
    const tab = context.waitForEvent('page')
    await reelList(page).nth(6).getByRole('link', { name: '在 TikTok 觀看' }).click()
    await expect(await tab).toHaveURL(REELS[6]?.href ?? '')
    await expect(page).toHaveURL(/\?r=fixture-branch-0$/)
    await expect(page.getByRole('article')).toBeVisible()
  })

  test('are the only links that are shown: anything else in the data is refused', async ({ page }) => {
    const others = OTHER_LINKS.map(([, platform, url], i) => ({ ...reelsFixture.posts[0], id: `fixture-other-${i}`, platform, url, title: null }))
    const mention = (postId: string) => ({ postId, timestampSeconds: null })
    const price = { minJpy: 900, maxJpy: null, note: null, postId: 'fixture-other-0' }
    await page.route('**/data/areas/ueno.json', (r) => {
      const area = areaFixture(4)
      Object.assign(area.places[1] ?? {}, { videos: [...(area.places[1]?.videos ?? []), ...others.map((p) => ({ platform: p.platform, url: p.url, title: null, creator: null, creatorUrl: null, checkedAt: '2026-12-22' }))] })
      return r.fulfill({ json: area })
    })
    await open(page, '/', {
      ...reelsFixture, posts: [...reelsFixture.posts, ...others],
      branches: reelsFixture.branches.slice(0, 3).map((b, i) => (i === 0 ? { ...b, price, mentions: [...others.map((p) => mention(p.id)), ...b.mentions] } : i === 1 ? { ...b, mentions: others.map((p) => mention(p.id)) } : b)),
    })
    // The second place has nothing else, so it is not on the map at all.
    await expect(page.locator('#places [data-branch]')).toHaveCount(2)
    await expect(entry(page, 1)).toHaveCount(0)
    await expect(page.getByText(`有 ${OTHER_LINKS.length + 1} 筆資料格式錯誤，已略過。`)).toBeVisible()
    await expect(entry(page, 0).getByRole('link')).toHaveCount(2)
    await expect(entry(page, 0).getByRole('button', { name: /^\+5/ })).toBeVisible()
    await entry(page, 0).locator('[data-branch]').click()
    await expect(reelList(page).locator('a.btn')).toHaveCount(REELS.length)
    expect(await reelList(page).locator('a.btn').evaluateAll((all) => all.map((a) => a.getAttribute('href')))).toEqual(inOrder('zh-Hant').map((r) => r.href))
    await expect(page.getByRole('article').getByText('提到價格的短影音')).toHaveCount(0)
    await page.goto('/?area=ueno&p=fixture-osm-1')
    await expect(page.getByRole('article').locator('a.btn-main')).toHaveCount(2)
  })

  test('are eight at first when a place has more, and a button shows the rest', async ({ page }) => {
    const more = Array.from({ length: 5 }, (_, i) => ({ ...reelsFixture.posts[0], id: `fixture-more-${i}`, url: `https://www.youtube.com/shorts/DDDDDDDDDD${i}` }))
    await open(page, '/?r=fixture-branch-0', {
      ...reelsFixture, posts: [...reelsFixture.posts, ...more],
      branches: reelsFixture.branches.map((b, i) => (i !== 0 ? b : { ...b, mentions: [...b.mentions, ...more.map((p) => ({ postId: p.id, timestampSeconds: null }))] })),
    })
    await expect(reelList(page)).toHaveCount(8)
    await page.getByRole('button', { name: '顯示全部 12 則短影音' }).press('Enter')
    await expect(reelList(page)).toHaveCount(12)
    await expect(reelList(page).nth(8).getByRole('link').first()).toBeFocused()
    await expect(page.getByRole('button', { name: /顯示全部/ })).toHaveCount(0)
  })

  test('call a link that a visitor sent in by its platform', async ({ page }) => {
    await open(page, '/?r=fixture-branch-1', { ...fixture, posts: fixture.posts.map((p) => ({ ...p, platform: 'user' })) })
    await expect(reelList(page).getByTestId('platform')).toHaveText('YouTube Shorts')
    await expect(reelList(page).getByRole('link', { name: '在 YouTube Shorts 觀看' })).toHaveAttribute('href', 'https://www.youtube.com/shorts/AAAAAAAAAAA')
  })

  test('and the other links of a place are big enough to tap', async ({ page }) => {
    const creators = reelsFixture.creators.map((c) => ({ ...c, ...(c.id === 'fixture-creator-tiktok' && { name: 'T', url: 'https://www.tiktok.com/@fixture' }) }))
    await page.route('**/data/areas/ueno.json', (r) => r.fulfill({ json: areaFixture(4) }))
    await open(page, '/?r=fixture-branch-0', { ...reelsFixture, creators })
    await expect(reelList(page).nth(1).getByRole('link', { name: 'T', exact: true })).toHaveAttribute('href', 'https://www.tiktok.com/@fixture')
    const small = () => page.getByRole('article').locator('a, button').evaluateAll((all) => all.flatMap((el) => {
      const { width, height } = el.getBoundingClientRect()
      return width < 44 || height < 44 ? [`${el.textContent}: ${width} x ${height}`] : []
    }))
    expect(await small()).toEqual([])
    // The hit areas are larger than the text, but none reaches into the next one.
    const overlaps = () => page.getByRole('article').locator('a, button').evaluateAll((all) => all.flatMap((a, i) => all.slice(i + 1).flatMap((b) => {
      const [p, q] = [a.getBoundingClientRect(), b.getBoundingClientRect()]
      const x = Math.min(p.right, q.right) - Math.max(p.left, q.left)
      return x > 1 && Math.min(p.bottom, q.bottom) - Math.max(p.top, q.top) > 1 ? [`${a.textContent} / ${b.textContent}`] : []
    })))
    expect(await overlaps()).toEqual([])
    await page.goto('/?area=ueno&p=fixture-osm-0')
    await expect(page.getByRole('article').getByRole('link', { name: 'instagram.com/fixture_place' })).toBeVisible()
    expect(await small()).toEqual([])
    expect(await overlaps()).toEqual([])
  })

  test('never lead anywhere but to their platform', async ({ page }) => {
    const bad = { 'fixture-post-tt': 'javascript:alert(1)//https://www.tiktok.com/', 'fixture-post-reel': 'https://example.com/reel/x/', 'fixture-post-short': 'not a link' } as Record<string, string>
    await open(page, '/?r=fixture-branch-0', {
      ...reelsFixture,
      creators: reelsFixture.creators.map((c) => (c.id === 'fixture-creator-tiktok' ? { ...c, url: 'javascript:alert(2)' } : c)),
      posts: reelsFixture.posts.map((p) => ({ ...p, url: bad[p.id] ?? p.url })),
    })
    await expect(reelList(page)).toHaveCount(REELS.length - 3)
    await expect(reelList(page).nth(1)).toContainText('Fixture Creator T')
    await expect(reelList(page).nth(1).getByRole('link')).toHaveCount(1)
    const schemes = await page.locator('article a').evaluateAll((all) => all.map((a) => (a as HTMLAnchorElement).protocol))
    expect(schemes.filter((s) => s !== 'https:' && s !== 'http:')).toEqual([])
  })
})

test('the about text says that the data comes from reels, and counts them', async ({ page }) => {
  await open(page)
  await page.getByRole('button', { name: '選單' }).click()
  await page.getByRole('button', { name: '關於 UmaMap' }).click()
  await expect(page.getByRole('dialog')).toContainText(`${fixture.posts.length} 則短影音`)
  await expect(page.getByRole('dialog')).toContainText('整理自創作者公開的短影音')
  await expect(page.getByRole('dialog')).toContainText('不會複製短影音本身或圖片')
})
