// Review layer browser check (report_templates/review-layer.js), against a kit page and an inject.py'd plain page
// built fresh by review_layer_fixture.py into a temp directory, opened as file:// (how Zach opens reports; no server,
// no port). With real mouse and keyboard, measured with getBoundingClientRect (never DOM presence alone):
//   1. clicking an image opens the lightbox; +, the wheel and a double-click change the image's rendered size; a drag
//      pans it; → steps to the next image; Esc closes; a click on the backdrop closes;
//   2. selecting text and commenting creates a highlight over exactly that text, with a margin marker beside it;
//      an image comment draws a ring; the panel lists the comments in document order; Edit changes one;
//   3. "Copy feedback for AI" writes (to a stubbed navigator.clipboard.writeText) a packet with the title, path,
//      report-meta essentials, each quote and comment in order, and the overall note;
//   4. a reload keeps the comments; a re-render that shifts every text offset still finds them;
//   5. the panel's drag handle changes its width, the width survives a reload, and fold survives a reload;
//   6. light and dark both style the panel; inject.py run twice leaves one layer, nothing else changed, and it works.
// A missing Playwright is a SKIP (exit 0, said loudly), never a pass.
//
//   node tests/browser/review_layer.mjs            (VT_PLAYWRIGHT=<playwright/index.mjs> if storybook has none)

import { spawnSync } from 'node:child_process'
import { existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const NAME = 'review_layer'
const REPO = fileURLToPath(new URL('../..', import.meta.url))
const PLAYWRIGHT = process.env.VT_PLAYWRIGHT || join(REPO, 'storybook/node_modules/playwright/index.mjs')
if (!existsSync(PLAYWRIGHT)) { console.log(`SKIP ${NAME}: no Playwright at ${PLAYWRIGHT} (set VT_PLAYWRIGHT)`); process.exit(0) }
const { chromium } = await import(pathToFileURL(PLAYWRIGHT).href)

let failures = 0
const check = (ok, message) => { console.log(`${ok ? 'ok  ' : 'FAIL'} ${message}`); if (!ok) failures++ }

const dir = mkdtempSync(join(tmpdir(), 'review-layer-'))
const py = (args) => spawnSync('python3', args, { cwd: REPO, encoding: 'utf8' })
const built = py(['tests/browser/review_layer_fixture.py', dir])
if (built.status !== 0) { console.log(`FAIL ${NAME}: fixture build failed\n${built.stderr}`); process.exit(1) }
const KIT = join(dir, 'kit.html')

const STUB = () => {
  Object.defineProperty(navigator, 'clipboard', { configurable: true,
    value: { writeText: (text) => { window.__copied = text; return Promise.resolve() } } })
}
const browser = await chromium.launch(process.env.CHROME ? { executablePath: process.env.CHROME } : {})
try {
  const context = await browser.newContext({ viewport: { width: 1280, height: 800 }, colorScheme: 'light' })
  await context.addInitScript(STUB)
  const page = await context.newPage()
  const errors = []
  page.on('pageerror', (e) => errors.push(String(e)))
  await page.goto(pathToFileURL(KIT).href)
  await page.waitForTimeout(300)

  const layer = (sel) => page.locator(`report-review-layer >> ${sel}`)
  const rect = (sel) => page.evaluate((s) => {
    const el = document.querySelector('report-review-layer').shadowRoot.querySelector(s)
    if (!el) return null
    const r = el.getBoundingClientRect()
    return r.width || r.height ? { x: r.x, y: r.y, w: r.width, h: r.height } : null
  }, sel)

  check(await page.evaluate(() => document.querySelectorAll('report-review-layer').length === 1 &&
    document.querySelectorAll('script#report-review-layer').length === 1), 'the kit page carries exactly one review layer')

  // ---------------------------------------------------------------- 1. lightbox
  const figures = page.locator('main figure img')
  const url0 = page.url()
  await figures.nth(1).click()
  await page.waitForTimeout(400)
  let img = await rect('.viewer-canvas img')
  check(!!img && img.w > 640, `clicking an image opens the lightbox, fit up to the viewport (rendered ${img && Math.round(img.w)} px wide; natural 640)`)
  check(page.url() === url0, 'opening it does not navigate')
  const title = async () => page.evaluate(() => document.querySelector('report-review-layer').shadowRoot.querySelector('.viewer-title').textContent)
  check((await title()).includes('First figure: warm grid'), `the caption is shown (${JSON.stringify(await title())})`)
  const w0 = img.w
  await page.keyboard.press('+')
  await page.waitForTimeout(150)
  img = await rect('.viewer-canvas img')
  check(img.w > w0 * 1.15, `+ zooms in: ${Math.round(w0)} → ${Math.round(img.w)} px`)
  const w1 = img.w
  await page.mouse.move(640, 400)
  await page.mouse.wheel(0, -400)
  await page.waitForTimeout(200)
  img = await rect('.viewer-canvas img')
  check(img.w > w1 * 1.05, `the wheel zooms in: ${Math.round(w1)} → ${Math.round(img.w)} px`)
  const w2 = img.w
  await page.keyboard.press('-')
  await page.waitForTimeout(150)
  img = await rect('.viewer-canvas img')
  check(img.w < w2 * 0.95, `- zooms out: ${Math.round(w2)} → ${Math.round(img.w)} px`)
  const before = img
  await page.mouse.move(640, 400)
  await page.mouse.down()
  await page.mouse.move(700, 430, { steps: 6 })
  await page.mouse.move(760, 460, { steps: 6 })
  await page.mouse.up()
  await page.waitForTimeout(150)
  img = await rect('.viewer-canvas img')
  check(Math.abs(img.x - before.x - 120) < 6 && Math.abs(img.y - before.y - 60) < 6 && Math.abs(img.w - before.w) < 1,
    `a drag pans the image by the drag (moved ${Math.round(img.x - before.x)}, ${Math.round(img.y - before.y)}; dragged 120, 60)`)
  const wd = img.w
  await page.mouse.dblclick(img.x + img.w / 2, img.y + img.h / 2)
  await page.waitForTimeout(250)
  img = await rect('.viewer-canvas img')
  check(Math.abs(img.w - wd) > 20, `a double-click toggles the zoom: ${Math.round(wd)} → ${Math.round(img.w)} px`)
  await page.keyboard.press('ArrowRight')
  await page.waitForTimeout(300)
  check((await title()).includes('Second figure: green grid'), `→ steps to the next image (${JSON.stringify(await title())})`)
  await page.keyboard.press('Escape')
  await page.waitForTimeout(300)
  check(!(await rect('.viewer-canvas img')), 'Esc closes the lightbox')
  await figures.nth(0).click()
  await page.waitForTimeout(400)
  check(!!(await rect('.viewer-canvas img')), 'the hero image opens it too')
  await page.mouse.click(30, 300)
  await page.waitForTimeout(300)
  check(!(await rect('.viewer-canvas img')), 'a click on the dimmed backdrop closes it')

  // ---------------------------------------------------------------- 2. comments
  const select = async (id, from, to) => {
    await page.locator(`#${id}`).scrollIntoViewIfNeeded()
    const pts = await page.evaluate(([id, from, to]) => {
      const node = document.getElementById(id).firstChild
      const at = (i) => { const r = document.createRange(); r.setStart(node, i); r.setEnd(node, i + 1); return r.getBoundingClientRect() }
      const a = at(node.data.indexOf(from)), b = at(node.data.indexOf(to) + to.length - 1)
      return { x0: a.left + 1, y0: a.top + a.height / 2, x1: b.right - 1, y1: b.top + b.height / 2 }
    }, [id, from, to])
    await page.mouse.move(pts.x0, pts.y0)
    await page.mouse.down()
    await page.mouse.move(pts.x1, pts.y1, { steps: 8 })
    await page.mouse.up()
    await page.waitForTimeout(100)
    return page.evaluate(() => window.getSelection().toString())
  }
  const comment = async (text) => {
    await layer('[data-testid=rv-composer] textarea').fill(text)
    await page.keyboard.press('Control+Enter')
    await page.waitForTimeout(150)
  }
  const quote1 = await select('prose', 'it stores', 'never a DOM path')
  check(quote1 === 'it stores the quoted words with the text before and after them, never a DOM path', `a mouse drag selects text (${JSON.stringify(quote1)})`)
  check(!!(await rect('[data-testid=rv-select-chip] button')), 'a "Comment" chip appears by the selection')
  await layer('[data-testid=rv-select-chip] button').click()
  check(!!(await rect('[data-testid=rv-composer]')), 'the chip opens the composer')
  await comment('Say which library does the anchoring.')
  const highlight = await page.evaluate(() => {
    const h = CSS.highlights.get('report-review'), a = CSS.highlights.get('report-review-active')
    return [...(h || []), ...(a || [])].map((r) => r.toString())
  })
  check(highlight.length === 1 && highlight[0] === quote1, `the passage is highlighted, exactly that text (${JSON.stringify(highlight)})`)
  const marker = await rect('[data-testid=rv-marker]')
  const prose = await page.locator('#prose').boundingBox()
  check(!!marker && marker.y >= prose.y - 4 && marker.y <= prose.y + prose.height && marker.x >= prose.x + prose.width - 4,
    `a margin marker sits beside the passage (marker ${marker && Math.round(marker.x)},${marker && Math.round(marker.y)}; paragraph right edge ${Math.round(prose.x + prose.width)}, top ${Math.round(prose.y)})`)

  // an image comment, made from the hover chip
  await figures.nth(2).hover()
  await page.waitForTimeout(100)
  check(!!(await rect('[data-testid=rv-media-chip]')), 'hovering an image shows the Zoom / Comment chips')
  await layer('[data-testid=rv-media-chip] [data-act=comment]').click()
  await comment('The green grid needs a scale bar.')
  const ring = await rect('.ring')
  const fig2 = await figures.nth(2).boundingBox()
  check(!!ring && Math.abs(ring.x - (fig2.x - 4)) < 2 && Math.abs(ring.w - (fig2.width + 8)) < 2, 'the commented image gets a ring around it')

  // a second text comment, before the image in the document but made after it
  await page.locator('#second-prose').click({ clickCount: 3 })
  await page.waitForTimeout(100)
  await layer('[data-testid=rv-select-chip] button').click()
  await comment('Fine as is.')
  const cards = async () => page.evaluate(() => [...document.querySelector('report-review-layer').shadowRoot.querySelectorAll('[data-testid=rv-card]')]
    .map((c) => (c.querySelector('.quote') || c.querySelector('.thumb span')).textContent.slice(0, 30) + ' | ' + c.querySelector('.text').textContent))
  let list = await cards()
  check(list.length === 3 && list[0].startsWith('it stores') && list[1].startsWith('A second paragraph') && list[2].startsWith('Second figure'),
    `the panel lists the 3 comments in document order (${JSON.stringify(list)})`)

  // Edit
  await layer('[data-testid=rv-card]').nth(1).locator('[data-act=edit]').click()
  await layer('[data-testid=rv-card]').nth(1).locator('textarea').fill('Fine as is; keep it short.')
  await layer('[data-testid=rv-card]').nth(1).locator('[data-act=save-edit]').click()
  list = await cards()
  check(list[1].endsWith('Fine as is; keep it short.'), 'Edit changes a comment')

  await layer('[data-testid=rv-overall]').fill('Good report; ship it after the scale bar.')

  // ---------------------------------------------------------------- 3. the packet
  await layer('[data-testid=rv-copy]').click()
  await page.waitForTimeout(100)
  const packet = await page.evaluate(() => window.__copied || '')
  writeFileSync(join(dir, 'packet.md'), packet)
  const want = ['# Review feedback: Review layer fixture', `Report: ${KIT}`, 'Type: handoff · Repo: vibetracks · Branch: claude/report-kit · Where: not merged',
    'Verdict: Comments anchor by quote and survive a re-render.', '## Comments (3)', `> ${quote1}`, 'Say which library does the anchoring.',
    '> A second paragraph, so two comments sit in document order.', 'Fine as is; keep it short.',
    '> [image] green grid (inline image/png,', 'The green grid needs a scale bar.', '## Overall note', 'Good report; ship it after the scale bar.']
  const missing = want.filter((line) => !packet.includes(line))
  check(!missing.length, `Copy feedback for AI writes the packet (missing: ${JSON.stringify(missing)})`)
  const order = ['Say which library', 'Fine as is', 'scale bar.\n', '## Overall note'].map((s) => packet.indexOf(s))
  check(order.every((v, i) => v > 0 && (i === 0 || v > order[i - 1])), `…in document order, the overall note last (${order})`)

  // ---------------------------------------------------------------- 4. persistence and re-render
  await page.reload()
  await page.waitForTimeout(400)
  list = await cards()
  const marks = async () => page.evaluate(() => [...(CSS.highlights.get('report-review') || []), ...(CSS.highlights.get('report-review-active') || [])].map((r) => r.toString()).sort())
  check(list.length === 3 && list[1].endsWith('keep it short.'), `a reload keeps the comments (${list.length})`)
  check((await marks()).length === 2, 'a reload re-draws both text highlights')
  check((await layer('[data-testid=rv-overall]').inputValue()) === 'Good report; ship it after the scale bar.', 'a reload keeps the overall note')
  const original = readFileSync(KIT, 'utf8')
  writeFileSync(KIT, original.replace('<main>', '<main>\n<p>An inserted paragraph that shifts every text offset after it, as a re-render would.</p>'))
  await page.reload()
  await page.waitForTimeout(400)
  const after = await marks()
  check(after.length === 2 && after.includes(quote1), `after a re-render that shifts every offset, the quotes still anchor (${JSON.stringify(after)})`)
  check(await page.evaluate(() => !document.querySelector('report-review-layer').shadowRoot.querySelector('.orphan')), '…and none reads "not found on the page"')
  writeFileSync(KIT, original)
  await page.reload()
  await page.waitForTimeout(300)

  // ---------------------------------------------------------------- 5. the panel: drag, remember, fold
  const panel0 = await rect('[data-testid=rv-panel]')
  const handle = await rect('[data-testid=rv-resizer]')
  await page.mouse.move(handle.x + handle.w / 2, 400)
  await page.mouse.down()
  await page.mouse.move(handle.x + handle.w / 2 - 60, 400, { steps: 5 })
  await page.mouse.move(handle.x + handle.w / 2 - 120, 400, { steps: 5 })
  await page.mouse.up()
  const panel1 = await rect('[data-testid=rv-panel]')
  check(Math.abs(panel1.w - panel0.w - 120) <= 2, `dragging the panel's edge 120 px widens it: ${Math.round(panel0.w)} → ${Math.round(panel1.w)} px`)
  const pad = await page.evaluate(() => parseFloat(document.documentElement.style.paddingRight))
  check(Math.abs(pad - panel1.w - 32) <= 2, `the page makes room for it and a marker gutter, so it covers no text (padding ${pad} px)`)
  await page.reload()
  await page.waitForTimeout(300)
  const panel2 = await rect('[data-testid=rv-panel]')
  check(!!panel2 && Math.abs(panel2.w - panel1.w) <= 1, `the width survives a reload (${panel2 && Math.round(panel2.w)} px)`)
  await layer('[data-act=fold]').click()
  check(!(await rect('[data-testid=rv-panel]')) && !!(await rect('[data-testid=rv-tab]')), 'Fold hides the panel behind a tab')
  await page.reload()
  await page.waitForTimeout(300)
  check(!(await rect('[data-testid=rv-panel]')) && !!(await rect('[data-testid=rv-tab]')), 'fold survives a reload')
  await layer('[data-testid=rv-tab]').click()
  check(!!(await rect('[data-testid=rv-panel]')), 'the tab opens it again')
  await layer('[data-testid=rv-card]').nth(1).locator('[data-act=delete]').click()
  await page.reload()
  await page.waitForTimeout(300)
  check((await cards()).length === 2, 'Delete removes a comment, for good')

  // ---------------------------------------------------------------- 6. themes and inject.py
  const panelColour = async (p) => p.evaluate(() => {
    const [r, g, b] = getComputedStyle(document.querySelector('report-review-layer').shadowRoot.querySelector('.panel')).backgroundColor.match(/\d+/g).map(Number)
    return (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255
  })
  check(await panelColour(page) > 0.9, 'light mode: a light panel')
  const dark = await browser.newContext({ viewport: { width: 1280, height: 800 }, colorScheme: 'dark' })
  await dark.addInitScript(STUB)
  const darkPage = await dark.newPage()
  await darkPage.goto(pathToFileURL(KIT).href)
  await darkPage.evaluate(() => localStorage.setItem('report-review:panel', JSON.stringify({ width: 360, open: true })))
  await darkPage.reload()
  await darkPage.waitForTimeout(300)
  check(await panelColour(darkPage) < 0.2, 'dark mode: a dark panel')
  await dark.close()

  const plain = join(dir, 'plain.html'), injected = join(dir, 'injected.html')
  const run1 = py(['report_templates/inject.py', plain, '-o', injected])
  const run2 = py(['report_templates/inject.py', injected])
  const text = readFileSync(injected, 'utf8')
  const plainText = readFileSync(plain, 'utf8')
  check(run1.status === 0 && run2.status === 0, `inject.py runs (twice) cleanly ${run1.stderr}${run2.stderr}`)
  check((text.match(/report-review-layer:begin/g) || []).length === 1, 'inject.py run twice leaves exactly one layer')
  check(text.replace(/<!-- report-review-layer:begin v\d+ -->[\s\S]*?<!-- report-review-layer:end -->\n?/, '') === plainText, '…and the report is otherwise byte-for-byte unchanged')
  check(text.indexOf('report-review-layer:end') < text.lastIndexOf('</body>'), '…inserted before </body>')
  const p2 = await context.newPage()
  await p2.goto(pathToFileURL(injected).href)
  await p2.waitForTimeout(300)
  await p2.locator('img').first().click()
  await p2.waitForTimeout(400)
  const injectedBox = await p2.evaluate(() => { const i = document.querySelector('report-review-layer').shadowRoot.querySelector('.viewer-canvas img'); return i && i.getBoundingClientRect().width })
  check(injectedBox > 320, `on the injected page an image opens the lightbox (${Math.round(injectedBox)} px wide)`)
  await p2.keyboard.press('Escape')
  await p2.locator('#plain-prose').click({ clickCount: 3 })
  await p2.locator('report-review-layer >> [data-testid=rv-select-chip] button').click()
  await p2.locator('report-review-layer >> [data-testid=rv-composer] textarea').fill('Old report, new comment.')
  await p2.keyboard.press('Control+Enter')
  await p2.locator('report-review-layer >> [data-testid=rv-copy]').click()
  const packet2 = await p2.evaluate(() => window.__copied || '')
  check(packet2.includes('Report meta: none (an untyped report)') && packet2.includes('> A hand-written report') && packet2.includes('Old report, new comment.'),
    'on the injected page a text comment and its packet work (no report-meta: says so)')
  check(!errors.length, `no page errors (${JSON.stringify(errors)})`)
  console.log(`packet: ${join(dir, 'packet.md')}`)
  console.log('---- packet ----\n' + packet + '---- end ----')
} finally {
  await browser.close()
  if (!process.env.KEEP) rmSync(dir, { recursive: true, force: true })
}
console.log(failures ? `FAIL ${NAME}: ${failures} check(s) failed` : `ok   ${NAME}: all checks passed`)
process.exit(failures ? 1 : 0)
