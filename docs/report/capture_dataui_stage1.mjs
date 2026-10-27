// Captures for the PEP 0013 stage-1 report (docs/report/build_dataui_stage1_report.py builds the page from them).
//
//   node docs/report/capture_dataui_stage1.mjs <before url> <after url> <out dir>
//
// <before url>: a vt serve of main's code (the classic head); <after url>: this lane's; both over the same frozen
// snapshot (tools/snapshot_dataui_fixture.py), so the two pages show the same numbers. Writes the KPI section of each
// track as an element screenshot (before / after, light and dark, and after at 390 px), and a hero video of the real
// page: open data-ui's track, the cards, a card's click opening the drill-down, then objectdb's percent and Tests heads.
import { mkdirSync, renameSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const REPO = fileURLToPath(new URL('../..', import.meta.url))
const { chromium } = await import(pathToFileURL(join(REPO, 'storybook/node_modules/playwright/index.mjs')).href)
const [before, after, out] = process.argv.slice(2)
mkdirSync(out, { recursive: true })
const browser = await chromium.launch()

async function section(base, id, name, { scheme = 'light', width = 1400 } = {}) {
  const page = await browser.newPage({ viewport: { width, height: 1000 }, colorScheme: scheme, deviceScaleFactor: 1 })
  await page.goto(`${base}/#/track/${id}`)
  await page.waitForTimeout(5000)
  const sec = page.locator('[data-section="kpis"]')
  await sec.scrollIntoViewIfNeeded()
  await page.waitForTimeout(600)
  // the kept hosts live on <body>, laid over the section's slots: a clip of the section's box shows them
  const box = await sec.boundingBox()
  await page.evaluate((y) => window.scrollTo(0, y), box.y + (await page.evaluate(() => window.scrollY)) - 8)
  await page.waitForTimeout(300)
  const b2 = await sec.boundingBox()
  await page.setViewportSize({ width, height: Math.min(4000, Math.ceil(b2.y + b2.height + 16)) })
  await page.waitForTimeout(500)
  const b3 = await sec.boundingBox()
  await page.screenshot({ path: join(out, `${name}.jpg`), type: 'jpeg', quality: 82, clip: { x: Math.max(0, b3.x - 12), y: Math.max(0, b3.y - 8), width: Math.min(width - Math.max(0, b3.x - 12), b3.width + 24), height: b3.height + 16 } })
  await page.close()
  console.log(`shot ${name}`)
}

for (const [base, tag] of [[before, 'before'], [after, 'after']]) {
  await section(base, 'data-ui', `${tag}-data-ui-light`)
  await section(base, 'objectdb', `${tag}-objectdb-dark`, { scheme: 'dark' })
}
await section(after, 'data-ui', 'after-data-ui-dark', { scheme: 'dark' })
await section(after, 'objectdb', 'after-objectdb-light')
await section(after, 'data-ui', 'after-data-ui-390', { width: 390 })

// ---- hero: the real page, ~15 s
const ctx = await browser.newContext({ viewport: { width: 1280, height: 800 }, recordVideo: { dir: out, size: { width: 1280, height: 800 } } })
const page = await ctx.newPage()
await page.goto(`${after}/#/track/data-ui`)
await page.waitForTimeout(3500)
await page.evaluate(() => document.querySelector('[data-section="kpis"]').scrollIntoView({ behavior: 'smooth', block: 'start' }))
await page.waitForTimeout(1800)
const cards = page.locator('.vt-keep[data-entity-track="data-ui"]:not([hidden]) data-kpi')
for (const i of [0, 1, 5]) { await cards.nth(i).hover(); await page.waitForTimeout(700) }
await cards.nth(0).click()
await page.waitForTimeout(3000)
await page.keyboard.press('Escape')
await page.waitForTimeout(800)
await page.evaluate(() => window.scrollTo({ top: document.body.scrollHeight * 0.35, behavior: 'smooth' }))
await page.waitForTimeout(1500)
await page.goto(`${after}/#/track/objectdb`)
await page.waitForTimeout(2500)
await page.evaluate(() => document.querySelector('[data-section="kpis"]').scrollIntoView({ behavior: 'smooth', block: 'start' }))
await page.waitForTimeout(2500)
// WHY the recording's own path: picking "a .webm that is not hero.webm" from the folder once took a previous run's
// hero-small.webm instead of this recording (2026-10-27)
const video = await page.video().path()
await ctx.close()
renameSync(video, join(out, 'hero.webm'))
await browser.close()
console.log('hero.webm')
