import type { Page } from '@playwright/test'
import { MESSAGES, translator } from '../../src/i18n'
import { LANGS, type Lang } from '../../src/types'
import { areaFixture, reelsFixture } from '../fixtures/dataset'
import { expect, isPhone, open, test, useLang } from './helpers'

const OWN_NAMES = { 'zh-Hant': '繁體中文', en: 'English', ja: '日本語' }
const languageSelect = (page: Page) => page.getByRole('combobox', { name: /Language/ })

test.describe('the first visit follows the browser', () => {
  for (const [locale, lang] of [['zh-TW', 'zh-Hant'], ['zh-CN', 'zh-Hant'], ['ja-JP', 'ja'], ['en-GB', 'en'], ['fr-FR', 'en']] as const) {
    test.describe(locale, () => {
      test.use({ locale })
      test(`shows ${lang}, from the first frame on`, async ({ page }) => {
        // Notes every state of the page while it loads.
        await page.addInitScript(() => {
          const seen = new Set<string>()
          ;(window as unknown as { seen: Set<string> }).seen = seen
          new MutationObserver(() => {
            seen.add(`title ${document.title}`)
            const root = document.getElementById('root')
            if (root?.firstChild) seen.add(`lang ${document.documentElement.lang}`).add(`list ${root.querySelector('[role=tab]')?.textContent}`)
          }).observe(document, { subtree: true, childList: true, characterData: true, attributes: true })
        })
        await open(page)
        const m = MESSAGES[lang]
        await expect(page.getByRole('tab', { selected: true })).toHaveText(m.tabDiscover)
        await expect(page.locator('html')).toHaveAttribute('lang', lang)
        await expect(page).toHaveTitle(m.docTitle)
        await expect(page.locator('meta[name="description"]')).toHaveAttribute('content', m.docDescription)
        await expect(languageSelect(page)).toHaveValue(lang)
        const seen = await page.evaluate(() => [...(window as unknown as { seen: Set<string> }).seen])
        expect(seen.filter((s) => !s.startsWith('title')).sort()).toEqual([`lang ${lang}`, `list ${m.tabDiscover}`])
        expect(seen.filter((s) => s.startsWith('title') && !['title ', 'title UmaMap', `title ${m.docTitle}`].includes(s))).toEqual([])
      })
    })
  }

  test.describe('several languages', () => {
    test('takes the first one we have', async ({ page }) => {
      await page.addInitScript(() => Object.defineProperty(navigator, 'languages', { value: ['fr-CA', 'ja', 'en-US', 'zh-TW'] }))
      await open(page)
      await expect(page.locator('html')).toHaveAttribute('lang', 'ja')
    })
  })

  test.describe('after a choice', () => {
    test.use({ locale: 'ja-JP' })
    test('the choice wins, and changing something else is not a choice of language', async ({ page }) => {
      await open(page)
      await page.getByRole('button', { name: 'メニュー' }).click()
      await page.getByRole('radio', { name: 'ダーク' }).click()
      await page.keyboard.press('Escape')
      expect(await page.evaluate(() => (JSON.parse(localStorage.getItem('umamap.prefs') ?? '{}') as { lang: string | null }).lang)).toBeNull()
      await languageSelect(page).selectOption('繁體中文')
      await page.reload()
      await expect(page.locator('html')).toHaveAttribute('lang', 'zh-Hant')
      await expect(page.getByRole('tab', { selected: true })).toHaveText('推薦餐廳')
    })
  })
})

test('the header always shows the language and offers all three by their own names', async ({ page }) => {
  await open(page)
  const shown = async (lang: Lang) => {
    await expect(languageSelect(page)).toBeInViewport()
    // Nothing lies over it.
    await languageSelect(page).click({ trial: true })
    await expect(page.locator('[lang][aria-hidden]', { hasText: OWN_NAMES[lang] })).toBeInViewport()
  }
  await expect(languageSelect(page)).toHaveCount(1)
  expect(await languageSelect(page).getByRole('option').allTextContents()).toEqual(['繁體中文', 'English', '日本語'])
  await shown('zh-Hant')
  await languageSelect(page).selectOption('日本語')
  await shown('ja')
  await expect(page.getByRole('tab', { selected: true })).toHaveText('おすすめ')
  await expect(page).toHaveTitle('UmaMap 日本グルメマップ')
  await languageSelect(page).selectOption('English')
  await shown('en')

  // It stays there with the list pulled up, with a place open, and on narrow desktops.
  if (isPhone(page)) await page.locator('section[data-snap]').getByRole('button').first().press('ArrowUp')
  await shown('en')
  await page.getByText('Fixture Diner 0').click()
  await expect(page.getByRole('article')).toBeVisible()
  await page.waitForTimeout(400)
  await shown('en')
  if (!isPhone(page)) {
    await page.setViewportSize({ width: 920, height: 700 })
    await shown('en')
  }
  await languageSelect(page).selectOption('繁體中文')
  await expect(page).toHaveTitle('試験食堂 0号 | UmaMap')
})

test('the language can be reached and changed by keyboard', async ({ page, browserName }) => {
  test.skip(browserName === 'webkit', 'Safari opens the system menu, which a test cannot reach')
  await open(page)
  await page.getByRole('combobox', { name: /搜尋/ }).focus()
  if (isPhone(page)) {
    await page.keyboard.press('Tab')
  } else {
    await page.keyboard.press('Shift+Tab')
    await page.keyboard.press('Shift+Tab')
  }
  await expect(languageSelect(page)).toBeFocused()
  await page.keyboard.type('E')
  await expect(page.locator('html')).toHaveAttribute('lang', 'en')
  await expect(languageSelect(page)).toBeFocused()
})

test('English puts the English name first everywhere, with the Japanese one below', async ({ page }) => {
  await useLang(page, 'en')
  await page.addInitScript(() => {
    const w = window as unknown as { shared: unknown }
    navigator.share = (data) => { w.shared = data; return Promise.resolve() }
  })
  await page.route('**/data/areas/ueno.json', (r) => r.fulfill({ json: areaFixture(10) }))
  await open(page)
  const row = page.locator('[data-branch="fixture-branch-0"]')
  await expect(row).toContainText('Fixture Diner 0試験食堂 0号 試験店')
  await expect(row.locator('[lang=ja]')).toHaveText('試験食堂 0号 試験店')

  const box = page.getByRole('combobox', { name: 'Search restaurants' })
  await box.fill('試験食堂 0号')
  await expect(page.getByRole('option', { name: 'Fixture Diner 0 試験食堂 0号 試験店' })).toBeVisible()
  await box.fill('bowl 1')
  await page.getByRole('option', { name: 'Fixture bowl 1' }).click()
  await expect(box).toHaveValue('Fixture bowl 1')
  await expect(page.locator('#places [data-branch]')).toHaveCount(4)
  await page.getByRole('button', { name: 'Clear search' }).click()

  await page.getByRole('button', { name: 'Save Fixture Diner 0', exact: true }).click()
  await page.getByRole('button', { name: 'Remove Fixture Diner 0 from saved' }).click()
  await expect(page.getByText('Removed Fixture Diner 0 from saved')).toBeVisible()
  await page.getByRole('button', { name: 'Undo' }).click()
  await page.getByRole('tab', { name: 'Saved 1' }).click()
  await expect(row).toContainText('Fixture Diner 0試験食堂 0号')
  await row.click()

  const detail = page.getByRole('article')
  await expect(detail.getByRole('heading', { level: 2 })).toHaveText('Fixture Diner 0')
  await expect(detail.getByText('試験食堂 0号 試験店', { exact: true }).first()).toHaveAttribute('lang', 'ja')
  await expect(page).toHaveTitle('Fixture Diner 0 | UmaMap')
  if (!isPhone(page)) await expect(page.getByRole('complementary', { name: 'Fixture Diner 0' })).toBeVisible()
  else {
    await page.getByRole('button', { name: 'Share' }).click()
    expect(await page.evaluate(() => (window as unknown as { shared: { title: string } }).shared.title)).toBe('Fixture Diner 0 | UmaMap')
  }

  await page.goto('/?area=ueno&p=fixture-osm-3')
  await expect(detail.getByRole('heading', { level: 2 })).toHaveText('Sample Bar 3')
  await expect(detail.getByText('見本酒場 3番', { exact: true })).toHaveAttribute('lang', 'ja')
  // Without an English name the Japanese one is the main one, and is marked as Japanese.
  await page.goto('/?area=ueno&p=fixture-osm-4')
  await expect(detail.getByRole('heading', { level: 2 })).toHaveText('見本酒場 4番')
  await expect(detail.getByRole('heading', { level: 2 })).toHaveAttribute('lang', 'ja')
})

/** A place with more to say than most: a price note in Chinese, long names, and seven reels. */
const full = {
  ...reelsFixture,
  branches: reelsFixture.branches.map((b, i) => (i !== 0 ? b : {
    ...b, nameEn: 'Fixture Traditional Charcoal Grill and Seafood House', secondaryCategories: ['gyoza', 'izakaya'],
    price: { minJpy: 900, maxJpy: null, note: '早餐套餐起價', postId: 'fixture-post-0' },
  })),
}

/** Opens every kind of screen in turn. */
async function walk(page: Page, lang: Lang, look: (where: string) => Promise<void>) {
  const t = translator(lang)
  await useLang(page, lang)
  await page.route('**/data/areas/ueno.json', (r) => r.fulfill({ json: areaFixture(60) }))
  await open(page, '/', full)
  const settle = () => page.waitForTimeout(350)
  const closeDialog = async () => { await page.keyboard.press('Escape'); await expect(page.getByRole('dialog')).toHaveCount(0) }
  const pullUp = async () => { if (isPhone(page)) await page.locator('section[data-snap]').getByRole('button').first().press('ArrowUp') }
  await expect(page.locator('#places [data-branch]')).toHaveCount(24)
  await settle()
  await look('list')

  await page.getByRole('button', { name: t('filters'), exact: true }).click()
  await settle()
  await look('filters')
  await page.getByRole('dialog').getByRole('button', { name: t('openNow') }).click()
  await page.getByRole('dialog').locator('div[tabindex]').evaluate((el) => el.scrollTo(0, el.scrollHeight))
  await look('filters, lower part')
  await page.getByRole('dialog').getByRole('button', { name: t('clearAll') }).click()
  await closeDialog()

  await page.getByRole('button', { name: t('menu'), exact: true }).click()
  await settle()
  await look('settings')
  await page.getByRole('button', { name: t('about') }).click()
  await settle()
  await look('about')
  await page.getByRole('dialog').locator('div[tabindex]').evaluate((el) => el.scrollTo(0, el.scrollHeight))
  await look('about, lower part')
  await closeDialog()

  const box = page.getByRole('combobox', { name: t('searchLabel') })
  await box.fill('0')
  await look('search')
  await box.fill('Osaka')
  await look('search without a match')
  await box.fill('Shibuya')
  await box.press('Enter')
  await settle()
  await look('near a place')
  await page.getByRole('radio', { name: '500 m' }).click()
  await page.getByRole('button', { name: new RegExp(`^${t('clear')} (?!${t('filterHere')})`) }).click()

  await pullUp()
  await page.getByRole('switch').click()
  await expect(page.locator('#places [data-place]').first()).toBeAttached()
  await settle()
  await look('list with other places')
  await page.locator('[role=status] button').click()
  await look('other places')

  await page.locator('[data-branch="fixture-branch-0"]').click()
  await page.getByRole('button', { name: t('savePlace', { name: lang === 'en' ? full.branches[0]?.nameEn ?? '' : '試験食堂 0号' }), exact: true }).last().click()
  await pullUp()
  await settle()
  const panel = page.locator('[data-scroller]').filter({ has: page.getByRole('article') })
  for (let part = 1; ; part++) {
    await look(`place, part ${part}`)
    if (await panel.evaluate((el) => { const before = el.scrollTop; el.scrollTop += el.clientHeight - 60; return el.scrollTop === before })) break
  }
  await page.getByRole('button', { name: t('back') }).click()
  await page.getByRole('tab', { name: `${t('tabSaved')} 1` }).click()
  await look('saved')
  await page.goto('/?area=ueno&p=fixture-osm-1')
  await expect(page.getByRole('article')).toBeVisible()
  await pullUp()
  await settle()
  await look('other place')
}

for (const [lang, label] of [['zh-Hant', '價格條件：'], ['en', 'Condition (in Chinese): '], ['ja', '価格の条件（中国語）：']] as const) {
  test(`a price that has a condition says so, in ${lang}`, async ({ page }) => {
    await useLang(page, lang)
    await open(page, '/?r=fixture-branch-0', full)
    const note = page.getByRole('article').getByText('早餐套餐起價')
    await expect(note).toBeVisible()
    await expect(note).toHaveAttribute('lang', 'zh-Hant')
    await expect(note.locator('..')).toHaveText(`${label}早餐套餐起價`)
  })
}

test('the station sign puts the name first that the reader can say', async ({ page }) => {
  await open(page, '/?r=fixture-branch-0')
  const sign = (lang: Lang) => page.getByRole('region', { name: MESSAGES[lang].nearestStation }).locator('span[lang]')
  await expect(sign('zh-Hant')).toHaveText(['渋谷', 'Shibuya'])
  await languageSelect(page).selectOption('English')
  await expect(sign('en')).toHaveText(['Shibuya', '渋谷'])
  expect(await sign('en').evaluateAll((all) => all.map((s) => s.getAttribute('lang')))).toEqual(['en', 'ja'])
  await expect(page.getByText('120 m away (straight line)')).toBeVisible()
  await languageSelect(page).selectOption('日本語')
  await expect(sign('ja')).toHaveText(['渋谷', 'Shibuya'])
})

for (const lang of ['en', 'ja'] as const) {
  test(`no Chinese is left in ${lang}, and other languages are marked`, async ({ page }) => {
    test.setTimeout(60_000)
    const japanese = new Set<string>(Object.values(MESSAGES.ja))
    const chinese = Object.values(MESSAGES['zh-Hant']).filter((s) => !japanese.has(s) && /[\u3400-\u9fff]/.test(s))
      .map((s) => new RegExp(`^${s.split(/\{[^}]+\}/).map((part) => part.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('.+')}$`))
    const found: string[] = []
    let read = 0
    await walk(page, lang, async (where) => {
      const all = await page.evaluate(() => {
        const out: { text: string; lang: string }[] = []
        const add = (text: string | null | undefined, el: Element | null) => { if (text?.trim()) out.push({ text: text.trim(), lang: el?.closest('[lang]')?.getAttribute('lang') ?? '' }) }
        const nodes = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT)
        while (nodes.nextNode()) if (!nodes.currentNode.parentElement?.closest('script, style, noscript')) add(nodes.currentNode.textContent, nodes.currentNode.parentElement)
        for (const el of document.querySelectorAll('[aria-label], [title], [placeholder]')) for (const a of ['aria-label', 'title', 'placeholder']) add(el.getAttribute(a), el)
        add(document.title, document.documentElement)
        add(document.querySelector('meta[name=description]')?.getAttribute('content'), document.documentElement)
        return out
      })
      read += all.length
      for (const { text, lang: marked } of all) {
        // The own name of each language stands in the language list, a price note is only there in Chinese and says so, and a place without an English name keeps its own in the window title.
        if ((['繁體中文', '早餐套餐起價'].includes(text) && marked === 'zh-Hant') || (where === 'other place' && text === '見本酒場 1番 | UmaMap')) continue
        const wrong = lang === 'en' ? marked !== 'ja' && /[\u3040-\u30ff\u3400-\u9fff]/.test(text) : chinese.some((c) => c.test(text))
        if (wrong) found.push(`${where}: ${text} (${marked})`)
      }
    })
    expect([...new Set(found)]).toEqual([])
    expect(read).toBeGreaterThan(1000)
  })
}

/** Text that is cut off, runs out of the window or lies over other text. Names that end in "…" on purpose do not count. */
const layoutProblems = (page: Page) => page.evaluate(() => {
  const out: string[] = []
  if (document.documentElement.scrollWidth > innerWidth) out.push('the page scrolls sideways')
  for (const el of document.querySelectorAll('[data-scroller], dialog, dialog > div')) if (el.scrollWidth > el.clientWidth + 1) out.push(`a panel scrolls sideways: ${el.className.slice(0, 40)}`)
  const seen: { text: string; box: DOMRect; el: Element }[] = []
  const nodes = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT)
  while (nodes.nextNode()) {
    const el = nodes.currentNode.parentElement
    const text = nodes.currentNode.textContent?.trim()
    if (!el || !text || el.closest('.sr-only, .truncate, .line-clamp-3, option, .no-bar, .maplibregl-map, script, style, noscript')) continue
    const range = document.createRange()
    range.selectNodeContents(nodes.currentNode)
    for (const box of range.getClientRects()) {
      const top = document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2)
      if (!top || !(el.contains(top) || top.contains(el) || (top.matches('select') && top.parentElement?.contains(el)))) continue
      if (box.left < 0 || box.right > innerWidth + 0.5) out.push(`outside the window: ${text}`)
      for (let up: Element | null = el; up; up = up.parentElement) {
        const { overflowX } = getComputedStyle(up)
        const frame = up.getBoundingClientRect()
        if (overflowX !== 'visible' && (box.right > frame.right + 1 || box.left < frame.left - 1)) out.push(`cut off: ${text}`)
      }
      const button = el.closest('button, a.btn, .chip')?.getBoundingClientRect()
      if (button && (box.right > button.right + 1 || box.left < button.left - 1 || box.bottom > button.bottom + 3 || box.top < button.top - 3)) out.push(`larger than its button: ${text}`)
      seen.push({ text, box, el })
    }
  }
  for (const [i, a] of seen.entries()) for (const b of seen.slice(i + 1)) {
    if (a.el === b.el || a.el.contains(b.el) || b.el.contains(a.el)) continue
    const x = Math.min(a.box.right, b.box.right) - Math.max(a.box.left, b.box.left)
    const y = Math.min(a.box.bottom, b.box.bottom) - Math.max(a.box.top, b.box.top)
    if (x > 2 && y > 6) out.push(`overlap: ${a.text} / ${b.text}`)
  }
  for (const input of document.querySelectorAll<HTMLInputElement>('input[placeholder]')) {
    const probe = document.createElement('span')
    probe.textContent = input.placeholder
    probe.style.cssText = `position:absolute;visibility:hidden;white-space:nowrap;font:${getComputedStyle(input, '::placeholder').font}`
    document.body.append(probe)
    const { paddingLeft, paddingRight } = getComputedStyle(input)
    if (probe.getBoundingClientRect().width > input.clientWidth - parseFloat(paddingLeft) - parseFloat(paddingRight) && input.value === '') out.push(`placeholder cut off: ${input.placeholder}`)
    probe.remove()
  }
  return out
})

for (const lang of LANGS) for (const width of [360, 920, 1440]) {
  test(`every screen fits in ${lang} at ${width} px`, async ({ page }) => {
    test.skip(isPhone(page) !== width < 900, 'belongs to the other layout')
    test.setTimeout(60_000)
    await page.setViewportSize({ width, height: width === 1440 ? 900 : 740 })
    const problems: string[] = []
    await walk(page, lang, async (where) => { problems.push(...(await layoutProblems(page)).map((p) => `${where}: ${p}`)) })
    expect([...new Set(problems)]).toEqual([])
  })
}
