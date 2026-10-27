// Captures for the Decisions tab report (docs/report/build_decisions_report.py builds the page from them).
//
//   node docs/report/capture_decisions.mjs <vt serve url> <out dir>
//
// <vt serve url>: tools/demo_decisions.py's page (this checkout's own PEPs 0001-0014 in a scratch machine). Writes
// stills of the real page (table, Tree, Map, the peek, dark mode, 390 px) and a hero video of the primary flow: open
// the track, the Decisions tab, newest first, the React Flow tree, the Mermaid map, a node's click opening its record.
import { mkdirSync, readdirSync, renameSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const REPO = fileURLToPath(new URL('../..', import.meta.url))
const { chromium } = await import(pathToFileURL(join(REPO, 'storybook/node_modules/playwright/index.mjs')).href)
const [base, out] = process.argv.slice(2)
mkdirSync(out, { recursive: true })
const browser = await chromium.launch()
const VIEWS = 'data-views.vt-dec-views'
const NODE = { Tree: '.react-flow__node', Map: '.dv-graph-mermaid svg g.node' }

async function open(page) {
  await page.goto(`${base}/#/track/vibetracks`)
  await page.waitForSelector('.pg-tabs [role="tab"]:has-text("Decisions")', { timeout: 20000 })
  await page.locator('.pg-tabs [role="tab"]', { hasText: 'Decisions' }).first().click()
  await page.waitForSelector(`${VIEWS} tr.dv-row[data-i="0"]`, { timeout: 20000 })
  await page.waitForTimeout(600)
}

async function view(page, name) {
  await page.click(`${VIEWS} .dv-tab[data-name="${name}"]`)
  if (NODE[name]) await page.waitForSelector(`${VIEWS} ${NODE[name]}`, { timeout: 20000 })
  await page.waitForTimeout(900)
}

async function shot(page, name) {
  await page.screenshot({ path: join(out, `${name}.jpg`), type: 'jpeg', quality: 78 })
  console.log(`shot ${name}`)
}

for (const scheme of ['light', 'dark']) {
  const page = await browser.newPage({ viewport: { width: 1400, height: 900 }, colorScheme: scheme, deviceScaleFactor: 1 })
  await open(page)
  await shot(page, `table-${scheme}`)
  await view(page, 'Tree')
  await shot(page, `tree-${scheme}`)
  await view(page, 'Map')
  await shot(page, `map-${scheme}`)
  if (scheme === 'light') {
    await page.click(`${VIEWS} .dv-graph-mermaid g.node[data-row="vibetracks:0011"]`)
    await page.waitForFunction((sel) => { const p = document.querySelector(`${sel} .dv-peek`); return p && !p.hidden }, VIEWS)
    await page.waitForTimeout(700)
    await shot(page, 'peek-0011')
  }
  await page.close()
}

{
  const page = await browser.newPage({ viewport: { width: 390, height: 844 }, colorScheme: 'light', deviceScaleFactor: 2 })
  await open(page)
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
  console.log(`390 px: horizontal overflow ${overflow} px`)
  await shot(page, 'table-390')
  await page.close()
}

// ---- hero: the real page, ~18 s
const ctx = await browser.newContext({ viewport: { width: 1280, height: 800 }, recordVideo: { dir: out, size: { width: 1280, height: 800 } } })
const page = await ctx.newPage()
await page.goto(`${base}/#/track/vibetracks`)
await page.waitForSelector('.pg-tabs [role="tab"]:has-text("Decisions")', { timeout: 20000 })
await page.waitForTimeout(1200)
const tab = page.locator('.pg-tabs [role="tab"]', { hasText: 'Decisions' }).first()
await tab.hover()
await page.waitForTimeout(400)
await tab.click()
await page.waitForSelector(`${VIEWS} tr.dv-row[data-i="0"]`, { timeout: 20000 })
await page.waitForTimeout(1600)
for (const i of [0, 3, 6]) { await page.hover(`${VIEWS} tr.dv-row[data-i="${i}"]`); await page.waitForTimeout(450) }
await view(page, 'Tree')
await page.waitForTimeout(1200)
const flow = await page.locator(`${VIEWS} .react-flow`).boundingBox()
await page.mouse.move(flow.x + flow.width / 2, flow.y + flow.height / 2)
for (let i = 0; i < 4; i++) { await page.mouse.wheel(0, -120); await page.waitForTimeout(250) }
await page.waitForTimeout(900)
await view(page, 'Map')
await page.waitForTimeout(1600)
const node = page.locator(`${VIEWS} .dv-graph-mermaid g.node[data-row="vibetracks:0011"]`)
await node.scrollIntoViewIfNeeded()
await node.hover()
await page.waitForTimeout(600)
await node.click()
await page.waitForFunction((sel) => { const p = document.querySelector(`${sel} .dv-peek`); return p && !p.hidden }, VIEWS)
await page.waitForTimeout(2600)
await page.keyboard.press('Escape')
await page.waitForTimeout(900)
await ctx.close()
const video = readdirSync(out).find((f) => f.endsWith('.webm') && f !== 'hero.webm')
renameSync(join(out, video), join(out, 'hero.webm'))
await browser.close()
console.log('hero.webm')
