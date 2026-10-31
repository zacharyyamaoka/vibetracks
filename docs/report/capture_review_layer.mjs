// Captures of the review layer on the real rebuilt report pages, for its write-up and the handoff:
//
//   node docs/report/capture_review_layer.mjs <shots dir> <handoff.html> <injected-demo.html>
//
// lightbox-zoomed.jpg: a screenshot figure on the handoff example, opened in the lightbox and zoomed in twice.
// comments-panel-{light,dark}.jpg: three comments (two passages, one image) with the panel open.
// packet.md + packet.jpg: the exact "Copy feedback for AI" text (from a stubbed navigator.clipboard.writeText),
// and that text rendered as a page so it can be looked at. injected-lightbox.jpg: a historical report run through
// inject.py, its first image open in the lightbox. Each page runs in a fresh browser context, so no saved comments
// leak between captures; nothing is written into the pages.
import { mkdirSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const REPO = fileURLToPath(new URL('../..', import.meta.url))
const PLAYWRIGHT = process.env.VT_PLAYWRIGHT || join(REPO, 'storybook/node_modules/playwright/index.mjs')
const { chromium } = await import(pathToFileURL(PLAYWRIGHT).href)
const [out, handoff, injected] = process.argv.slice(2)
mkdirSync(out, { recursive: true })
const browser = await chromium.launch()
const STUB = () => Object.defineProperty(navigator, 'clipboard', { configurable: true,
  value: { writeText: (text) => { window.__copied = text; return Promise.resolve() } } })

async function open(file, scheme = 'light') {
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, colorScheme: scheme })
  await context.addInitScript(STUB)
  const page = await context.newPage()
  const errors = []
  page.on('pageerror', (e) => errors.push(String(e)))
  await page.goto(pathToFileURL(file).href)
  await page.waitForTimeout(800)
  return { page, context, errors }
}
const layer = (page, sel) => page.locator(`report-review-layer >> ${sel}`)

// Select `phrase` (from its first to its last character) with the mouse, the way a reader would.
async function selectPhrase(page, phrase) {
  const found = await page.evaluate((phrase) => {
    const walker = document.createTreeWalker(document.querySelector('main') || document.body, NodeFilter.SHOW_TEXT)
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      const at = node.data.indexOf(phrase)
      if (at < 0) continue
      node.parentElement.scrollIntoView({ block: 'center' })
      const rect = (i) => { const r = document.createRange(); r.setStart(node, i); r.setEnd(node, i + 1); return r.getBoundingClientRect() }
      const a = rect(at), b = rect(at + phrase.length - 1)
      return { x0: a.left + 1, y0: a.top + a.height / 2, x1: b.right - 1, y1: b.top + b.height / 2 }
    }
    return null
  }, phrase)
  if (!found) throw new Error(`phrase not on the page: ${phrase}`)
  await page.mouse.move(found.x0, found.y0)
  await page.mouse.down()
  await page.mouse.move(found.x1, found.y1, { steps: 10 })
  await page.mouse.up()
  await page.waitForTimeout(120)
}
async function comment(page, text) {
  await layer(page, '[data-testid=rv-composer] textarea').fill(text)
  await page.keyboard.press('Control+Enter')
  await page.waitForTimeout(150)
}

// ---- the lightbox, zoomed in on a real screenshot
{
  const { page, context, errors } = await open(handoff)
  const figure = page.locator('main .figs img').first()
  await figure.scrollIntoViewIfNeeded()
  await figure.click()
  await page.waitForTimeout(500)
  await page.keyboard.press('+')
  await page.keyboard.press('+')
  await page.waitForTimeout(1300)  // let the zoom % tooltip fade
  await page.screenshot({ path: join(out, 'lightbox-zoomed.jpg'), type: 'jpeg', quality: 80 })
  console.log(JSON.stringify({ shot: 'lightbox-zoomed', errors }))
  await context.close()
}

// ---- three comments with the panel open, light and dark; the packet from the light run
for (const scheme of ['light', 'dark']) {
  const { page, context, errors } = await open(handoff, scheme)
  await selectPhrase(page, 'its decision records newest-first')
  await layer(page, '[data-testid=rv-select-chip] button').click()
  await comment(page, 'Say what "newest" sorts on: the record\'s date header or the file\'s mtime?')
  const figure = page.locator('main .figs img').nth(1)
  await figure.scrollIntoViewIfNeeded()
  await figure.hover()
  await page.waitForTimeout(150)
  await layer(page, '[data-testid=rv-media-chip] [data-act=comment]').click()
  await comment(page, 'This screenshot is too small to read the edge labels; crop to the tree.')
  await selectPhrase(page, 'No invented edges')
  await layer(page, '[data-testid=rv-select-chip] button').click()
  await comment(page, 'Good: keep the answer key committed before the build.')
  await layer(page, '[data-testid=rv-overall]').fill('Looks right. Fix the screenshot, then merge.')
  // put the first comment's passage and the panel on the first screen together
  await layer(page, '[data-testid=rv-card]').nth(0).click()
  await page.waitForTimeout(700)
  await page.screenshot({ path: join(out, `comments-panel-${scheme}.jpg`), type: 'jpeg', quality: 80 })
  if (scheme === 'light') {
    await layer(page, '[data-testid=rv-copy]').click()
    await page.waitForTimeout(150)
    const packet = await page.evaluate(() => window.__copied || '')
    writeFileSync(join(out, 'packet.md'), packet)
    const view = await context.newPage()
    await view.setViewportSize({ width: 1000, height: 900 })
    await view.setContent(`<!doctype html><meta charset="utf-8"><title>Copied packet</title><body style="margin:0;background:#fbfbfa;font:14px/1.5 ui-sans-serif,system-ui,sans-serif">
      <div style="padding:18px 24px"><b>Clipboard after "Copy feedback for AI"</b> <span style="color:#6b6b68">(navigator.clipboard.writeText, captured)</span>
      <pre style="white-space:pre-wrap;background:#fff;border:1px solid #e6e6e2;border-radius:8px;padding:14px 16px;font:13px/1.5 ui-monospace,Menlo,monospace"></pre></div></body>`)
    await view.evaluate((text) => { document.querySelector('pre').textContent = text }, packet)
    await view.screenshot({ path: join(out, 'packet.jpg'), type: 'jpeg', quality: 85, fullPage: true })
    console.log(packet)
  }
  console.log(JSON.stringify({ shot: `comments-panel-${scheme}`, errors }))
  await context.close()
}

// ---- a historical report, injected
{
  const { page, context, errors } = await open(injected)
  const image = page.locator('img').first()
  await image.scrollIntoViewIfNeeded()
  await image.click()
  await page.waitForTimeout(700)
  await page.screenshot({ path: join(out, 'injected-lightbox.jpg'), type: 'jpeg', quality: 80 })
  const shown = await page.evaluate(() => { const i = document.querySelector('report-review-layer').shadowRoot.querySelector('.viewer-canvas img'); return i ? Math.round(i.getBoundingClientRect().width) : 0 })
  console.log(JSON.stringify({ shot: 'injected-lightbox', lightboxImageWidth: shown, errors }))
  await context.close()
}
await browser.close()
console.log('captured', out)
