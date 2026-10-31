// Captures for the report-templates proposal (docs/report/build_report_templates_proposal.py embeds the thumbs).
//
//   node docs/report/capture_report_templates.mjs thumbs <media dir>
//   node docs/report/capture_report_templates.mjs shots <shots dir> <page.html>...
//
// thumbs: the first screen (1280x800, light) of each rendered template example and of the Proposal-report session's
// variant-pick page, as JPEGs into <media dir>. shots: every page light and dark at 1280 and 390 px wide, first screen
// and full page, and a line per page saying whether anything scrolls sideways.
import { mkdirSync } from 'node:fs'
import { basename, join } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const REPO = fileURLToPath(new URL('../..', import.meta.url))
const { chromium } = await import(pathToFileURL(join(REPO, 'storybook/node_modules/playwright/index.mjs')).href)
const [mode, out, ...pages] = process.argv.slice(2)
mkdirSync(out, { recursive: true })
const browser = await chromium.launch()

if (mode === 'thumbs') {
  const sources = {
    handoff: join(out, 'handoff.html'),
    memo: join(out, 'memo.html'),
    ledger: join(out, 'ledger.html'),
    variants: '/home/bam/bam_ws/reports/media/babble-report-general-2026-10-25.html',
  }
  for (const [name, file] of Object.entries(sources)) {
    const page = await browser.newPage({ viewport: { width: 1280, height: 800 }, colorScheme: 'light' })
    await page.goto(pathToFileURL(file).href)
    await page.waitForTimeout(1200)
    await page.screenshot({ path: join(out, `thumb-${name}.jpg`), type: 'jpeg', quality: 78 })
    await page.close()
  }
} else {
  for (const file of pages) {
    const stem = basename(file, '.html')
    for (const scheme of ['light', 'dark']) {
      for (const width of [1280, 390]) {
        const page = await browser.newPage({ viewport: { width, height: width === 390 ? 844 : 800 }, colorScheme: scheme })
        const errors = []
        page.on('pageerror', (e) => errors.push(String(e)))
        page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()) })
        await page.goto(pathToFileURL(file).href)
        await page.waitForTimeout(900)
        const tag = `${stem}-${scheme}-${width}`
        await page.screenshot({ path: join(out, `${tag}.jpg`), type: 'jpeg', quality: 72 })
        await page.screenshot({ path: join(out, `${tag}-full.jpg`), type: 'jpeg', quality: 60, fullPage: true })
        const m = await page.evaluate(() => {
          const de = document.documentElement
          const wide = [...document.querySelectorAll('body *')].filter((el) => {
            const r = el.getBoundingClientRect()
            return r.right > de.clientWidth + 1 && !el.closest('.tablewrap, pre, .fence')
          }).slice(0, 5).map((el) => `${el.tagName.toLowerCase()}.${el.className}`)
          return { sideways: de.scrollWidth > de.clientWidth, scrollWidth: de.scrollWidth, height: de.scrollHeight, wide }
        })
        console.log(JSON.stringify({ tag, ...m, errors }))
        await page.close()
      }
    }
  }
}
await browser.close()
console.log('captured', out)
