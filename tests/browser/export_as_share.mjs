// `vt serve --as <share>` in a real browser: the real export, measured (PEP 0011 §4, §6; core lane G).
//
//   VT_PORT=4818 node tests/browser/export_as_share.mjs       (VT_PLAYWRIGHT=<playwright/index.mjs>, VT_SHOTS=<dir>)
//
// views_capabilities.mjs measures the page on a share bundle made by hand. This one measures the bundle `vt export`
// itself writes: it copies fixtures/spaces into a temporary folder, writes a config.toml for them, and starts
// `python3 -m vibetracks.views serve --as <share>` (which builds the export with vt export's own allowlist and leak
// scan into <vt home>/preview/), once for home/me and once for work/public, one after the other on one port, each
// stopped by its pid. For each it measures, with getBoundingClientRect (a box on the page, never DOM presence):
//   - every track of the export's state.json has a row, and only those;
//   - no Stop, Processes panel, Rename, Accept, Answer, New track or claude:// link has a box;
//   - t-claim's README renders from evidence/ and its KPI chart draws points (read from the ECharts instance);
//   - the agents and review tabs list exactly what the share's include levels carry (rows / none, items / counts);
//   - the browser never asks for an f/ ref, act/, /processes or /spec/ (network log).
// A missing Playwright or browser is a SKIP (exit 0, said loudly), never a pass.

import { spawn } from 'node:child_process'
import { cpSync, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const NAME = 'export_as_share'
const REPO = fileURLToPath(new URL('../..', import.meta.url))
const PORT = Number(process.env.VT_PORT || 4815)
const HOST = 'b55e9683-7854-4121-a56a-9bae7c3ab1da'
const NOW = '2026-10-09T19:00:00Z'
const PLAYWRIGHT = process.env.VT_PLAYWRIGHT || join(REPO, 'storybook/node_modules/playwright/index.mjs')
if (!existsSync(PLAYWRIGHT)) { console.log(`SKIP ${NAME}: no Playwright at ${PLAYWRIGHT} (set VT_PLAYWRIGHT)`); process.exit(0) }
const { chromium } = await import(pathToFileURL(PLAYWRIGHT).href)

let failures = 0
const check = (ok, message) => { console.log(`${ok ? 'ok  ' : 'FAIL'} ${message}`); if (!ok) failures++ }

const tmp = mkdtempSync(join(tmpdir(), 'vt-export-as-'))
cpSync(join(REPO, 'fixtures/spaces'), join(tmp, 'spaces'), { recursive: true })
const VT_HOME = join(tmp, 'vthome')
mkdirSync(VT_HOME)
writeFileSync(join(VT_HOME, 'config.toml'), `person = "owner@example.com"\nhome = "home"\n` +
  `[spaces.home]\npath = "${join(tmp, 'spaces/home')}"\nwriter = "${HOST}"\n[spaces.work]\npath = "${join(tmp, 'spaces/work')}"\nwriter = "${HOST}"\n`)

async function serve(share) {
  try { await fetch(`http://127.0.0.1:${PORT}/health`); throw new Error(`port ${PORT} already answers: someone else's server (set VT_PORT)`) } catch (e) { if (/already answers/.test(e.message)) throw e }
  const args = ['-m', 'vibetracks.views', 'serve', '--as', share, '--port', String(PORT), '--host-id', HOST, '--now', NOW, '--spool', join(tmp, 'spool')]
  const child = spawn('python3', args, { cwd: tmp, stdio: ['ignore', 'pipe', 'pipe'], env: { ...process.env, PYTHONPATH: REPO, PYTHONDONTWRITEBYTECODE: '1', VT_HOME } })
  let log = ''
  child.stdout.on('data', (b) => { log += b })
  child.stderr.on('data', (b) => { log += b })
  for (let i = 0; i < 150; i++) {
    if (child.exitCode != null) throw new Error(`vt serve --as ${share} exited: ${log}`)
    try {
      const r = await fetch(`http://127.0.0.1:${PORT}/health`)
      if (r.ok && (await r.json()).audience === 'share') { console.log(`-- vt serve --as ${share}: pid ${child.pid}`); return child }
    } catch (e) { /* not up yet */ }
    await new Promise((r) => setTimeout(r, 100))
  }
  child.kill('SIGTERM')
  throw new Error(`vt serve --as ${share} did not answer on ${PORT}: ${log}`)
}
const stop = (child) => new Promise((resolve) => { if (child.exitCode != null) return resolve(); child.once('exit', resolve); child.kill('SIGTERM') })

const boxes = (page, selector) => page.evaluate((sel) => [...document.querySelectorAll(sel)].map((el) => {
  const r = el.getBoundingClientRect(), cs = getComputedStyle(el)
  return { w: r.width, h: r.height, visible: r.width > 0 && r.height > 0 && cs.visibility !== 'hidden' && cs.display !== 'none' }
}).filter((b) => b.visible), selector)
const SHOTS = process.env.VT_SHOTS || null
const shot = async (page, label, name) => { if (SHOTS) { mkdirSync(SHOTS, { recursive: true }); await page.screenshot({ path: join(SHOTS, `${label}-${name}.png`) }) } }

async function measure(page, share, label) {
  const requests = []
  const onRequest = (r) => requests.push(new URL(r.url()).pathname)
  page.on('request', onRequest)
  const exported = JSON.parse(readFileSync(join(VT_HOME, 'preview', share.replace('/', '-'), 'state.json'), 'utf8'))
  const ids = exported.tracks.map((t) => t.id)
  const go = async (hash) => { await page.evaluate((h) => { location.hash = h }, hash); await page.waitForTimeout(1000) }
  await page.goto(`http://127.0.0.1:${PORT}/`, { waitUntil: 'load' })
  await page.waitForSelector('#vt-home[data-ready="1"]', { timeout: 15000 })
  const out = { ids }
  // every row is a vt-side-track row, a top-level track's too (one concept, a track: PEP 0011 §14)
  out.rows = await page.evaluate(() => [...document.querySelectorAll('[data-testid="vt-side-track"]')]
    .filter((el) => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0 && el.dataset.trackId })
    .map((el) => el.dataset.trackId))
  out.newTrack = await boxes(page, '[data-testid="vt-side-newtrack"]')
  await shot(page, label, '1-home')
  await page.keyboard.press('Control+j')
  await page.waitForTimeout(1200)
  out.panel = await boxes(page, 'vt-panel[data-open="1"], vt-panel .vpn-box')
  out.stop = await boxes(page, '[data-testid="vt-panel-stop"]')
  await page.keyboard.press('Escape')
  // the row menu, opened the way a person does: hover a row, click its ··· if the page drew one
  const child = exported.tracks.find((t) => t.parent) || exported.tracks[0]
  await page.locator(`[data-track-id="${child.id}"]`).first().hover()
  await page.waitForTimeout(200)
  const more = page.locator('[data-testid="vt-side-more"]:visible')
  out.moreButtons = await more.count()
  if (out.moreButtons) { await more.first().click(); await page.waitForTimeout(300) }
  out.renameMenu = await boxes(page, '[data-testid="vt-rowmenu-rename"]')
  await page.keyboard.press('Escape')
  await go('#/track/t-claim?tab=overview')
  await page.waitForSelector('[data-testid="vt-readme"][data-state="ready"], [data-testid="vt-readme"][data-state="error"]', { timeout: 8000 }).catch(() => null)
  await page.waitForTimeout(1500)
  out.readme = await page.evaluate(() => { const el = document.querySelector('[data-testid="vt-readme"]'); return el ? el.dataset.state : null })
  // the L0 tile's plot: its series (read from evidence/) drawn as SVG marks, each with a box on the page
  out.chart = await page.evaluate(() => {
    const tile = document.querySelector('[data-testid="vtk-l0"]')
    const svg = tile && tile.querySelector('svg')
    if (!svg) return null
    const r = svg.getBoundingClientRect()
    const marks = [...svg.querySelectorAll('circle, rect, path, polyline, line')]
      .filter((m) => { const b = m.getBoundingClientRect(); return b.width > 0 || b.height > 0 })
    return { w: Math.round(r.width), h: Math.round(r.height), points: marks.length }
  })
  out.renameTitle = await boxes(page, 'main h1[data-rename]')
  out.accept = await boxes(page, '[data-testid="vt-added-accept"], [data-testid="vt-added-reject"]')   // a track an agent added (PEP 0011 §16)
  await shot(page, label, '2-track')
  const agentsTrack = ids.includes('t-openask') ? 't-openask' : 't-claim'
  await go(`#/track/${agentsTrack}?tab=agents`)
  out.claudeLinks = await boxes(page, 'a[href^="claude://"]')
  out.agentRows = (await boxes(page, '[data-testid="vt-track-agent"]')).length
  await shot(page, label, '3-agents')
  // Review is Inbox -> Zen (docs/VIEWS.md, lane E2): the needs are the unfolded inbox's rows, and the answer controls
  // live only in Zen's card, so the absence of answers is measured there (on #/review alone it would hold vacuously)
  await go('#/review?open=all')
  out.reviewItems = (await boxes(page, '[data-testid="vt-review-row"]')).length
  await shot(page, label, '4-review')
  await go('#/review?zen=1')
  out.zen = (await boxes(page, '[data-testid="vt-review-item"]')).length
  out.answer = await boxes(page, '[data-testid="vt-review-answer"], [data-testid="vt-review-answer-other"], [data-testid="vt-review-dismiss"]')
  await shot(page, label, '4b-zen')
  out.freshness = await page.evaluate(() => (window.VT && VT.B && VT.B.freshness) ? VT.B.freshness() : null)
  page.off('request', onRequest)
  out.forbidden = requests.filter((p) => /^\/(f|act|processes|spec)\//.test(p) || p === '/processes')
  console.log(`-- ${label}: ${JSON.stringify(Object.fromEntries(Object.entries(out).map(([k, v]) => [k, Array.isArray(v) && typeof v[0] === 'object' ? v.length : v])))}`)
  return out
}

let browser, server
try {
  browser = await chromium.launch({ headless: true })
  const context = await browser.newContext({ viewport: { width: 1400, height: 900 } })
  const errors = []
  const page = await context.newPage()
  page.on('pageerror', (e) => errors.push(e.message))
  const results = {}
  for (const [share, label] of [['home/me', 'as-me'], ['work/public', 'as-public']]) {
    server = await serve(share)
    results[share] = await measure(page, share, label)
    await stop(server)
    server = null
  }
  for (const [share, r] of Object.entries(results)) {
    check(JSON.stringify([...r.rows].sort()) === JSON.stringify([...r.ids].sort()), `${share}: a row for each exported track and no other (${r.rows.length} rows, ${r.ids.length} tracks)`)
    for (const key of ['newTrack', 'panel', 'stop', 'renameMenu', 'renameTitle', 'accept', 'claudeLinks', 'answer']) {
      check(Array.isArray(r[key]) && r[key].length === 0, `${share}: ${key} is absent (${r[key].length} boxes)`)
    }
    check(r.readme === 'ready', `${share}: t-claim's README renders from evidence/ (${r.readme})`)
    check(r.chart && r.chart.w > 0 && r.chart.h > 0 && r.chart.points > 0, `${share}: t-claim's KPI chart draws points (${JSON.stringify(r.chart)})`)
    check(r.forbidden.length === 0, `${share}: the page asked for no f/, act/, processes or spec/ (${r.forbidden.join(', ') || 'none'})`)
    check(typeof r.freshness === 'string' && /^as of /.test(r.freshness), `${share}: freshness reads "as of", never a machine (${r.freshness})`)
  }
  check(results['home/me'].agentRows > 0, `home/me (sessions: rows): the agents tab lists sessions (${results['home/me'].agentRows})`)
  check(results['work/public'].agentRows === 0, `work/public (sessions: none): the agents tab lists none (${results['work/public'].agentRows})`)
  check(results['home/me'].reviewItems > 0, `home/me (needs: items): review lists the needs (${results['home/me'].reviewItems})`)
  check(results['work/public'].reviewItems === 0, `work/public (needs: counts): review lists no needs (${results['work/public'].reviewItems})`)
  check(results['home/me'].zen === 1, `home/me: Zen shows one decision, read-only (${results['home/me'].zen} cards, ${results['home/me'].answer.length} answer controls)`)
  check(errors.length === 0, `no page errors${errors.length ? ': ' + errors.join(' | ') : ''}`)
} finally {
  if (server) await stop(server)
  if (browser) await browser.close()
  rmSync(tmp, { recursive: true, force: true })
}
console.log(failures ? `${NAME}: FAIL (${failures})` : `${NAME}: PASS`)
process.exit(failures ? 1 : 0)
