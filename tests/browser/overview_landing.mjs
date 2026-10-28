// The track Overview as a landing page (PEP 0014), measured on the real page with a NATIVE drag.
//
//   node tests/browser/overview_landing.mjs        (from anywhere; VT_PORT=4817 by default; VT_SHOTS=<dir> for shots)
//
// It starts `python3 -m vibetracks.views serve --no-tick` from THIS checkout over the owner fixture bundle
// (fixtures/expected/bundle, committed, synthetic) with a spool of its own, and stops it by its pid. On t-claim's
// Overview (no vibe-kpi-layout: the classic head's order), every claim is measured, never DOM presence alone:
//   1. the landing's order: the hero, then the dashboard (the hero KPI large above the first group), then the README;
//   2. the rows: the headline first and marked hero, then its drivers, in one group;
//   3. a native HTML drag (Playwright's dragTo, the browser's own drag and drop) of compute_mean_s by its handle onto
//      success_rate's top edge: the row moves there at once (boxes, top to bottom), "Saving…" shows, and vt serve
//      spooled exactly one edit record: key vibe-kpi-layout, a person's (via page), its value the new order, its base
//      the note's sha256 (the edit goes to the writer host like any other: nothing is written to the note here);
//   4. the ⋯ menu's "Make it the first" (the keyboard and touch path) moves a row to the top, and is spooled too only
//      once the first save lands (one save in flight): with --no-tick it never lands, so exactly one record stays;
//   5. 390 px: no sideways scroll, every row as wide as the page column, the name and the number both drawn.
// Synthetic data only. A missing Playwright is a SKIP (exit 0, said loudly), never a pass.

import { spawn } from 'node:child_process'
import { createHash } from 'node:crypto'
import { existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const NAME = 'overview_landing'
const REPO = fileURLToPath(new URL('../..', import.meta.url))
const PORT = Number(process.env.VT_PORT || 4817)
const HOST = 'b55e9683-7854-4121-a56a-9bae7c3ab1da'
const TRACK = 't-claim'
const PLAYWRIGHT = process.env.VT_PLAYWRIGHT || join(REPO, 'storybook/node_modules/playwright/index.mjs')
if (!existsSync(PLAYWRIGHT)) { console.log(`SKIP ${NAME}: no Playwright at ${PLAYWRIGHT} (set VT_PLAYWRIGHT)`); process.exit(0) }
const { chromium } = await import(pathToFileURL(PLAYWRIGHT).href)

let failures = 0
const check = (ok, message) => { console.log(`${ok ? 'ok  ' : 'FAIL'} ${message}`); if (!ok) failures++ }
const SHOTS = process.env.VT_SHOTS || null
const shot = async (page, name) => { if (SHOTS) { mkdirSync(SHOTS, { recursive: true }); await page.screenshot({ path: join(SHOTS, `${name}.png`) }) } }

const tmp = mkdtempSync(join(tmpdir(), 'vt-landing-'))
const SPOOL = join(tmp, 'spool')
const OWNER = join(REPO, 'fixtures/expected/bundle')
const SPACES = { home: join(REPO, 'fixtures/spaces/home'), work: join(REPO, 'fixtures/spaces/work') }
const NOTE_SHA = createHash('sha256').update(readFileSync(join(SPACES.work, 'tracks', `${TRACK}.md`))).digest('hex')

async function serve() {
  try { await fetch(`http://127.0.0.1:${PORT}/health`); throw new Error(`port ${PORT} already answers: someone else's server (set VT_PORT)`) } catch (e) { if (/already answers/.test(e.message)) throw e }
  const args = ['-m', 'vibetracks.views', 'serve', '--port', String(PORT), '--no-tick', '--bundle', OWNER, '--space', `home=${SPACES.home}`,
    '--space', `work=${SPACES.work}`, '--person', 'owner@example.com', '--host-id', HOST, '--spool', SPOOL]
  const env = { ...process.env, PYTHONPATH: REPO, PYTHONDONTWRITEBYTECODE: '1', VT_HOME: join(tmp, 'vthome'), VIBETRACKS_SPEC_HOME: join(tmp, 'spec') }
  for (const k of ['SPS_CHANNEL', 'SPS_PORT']) delete env[k]
  const child = spawn('python3', args, { cwd: tmp, stdio: ['ignore', 'pipe', 'pipe'], env })
  let log = ''
  child.stdout.on('data', (b) => { log += b })
  child.stderr.on('data', (b) => { log += b })
  for (let i = 0; i < 100; i++) {
    if (child.exitCode != null) throw new Error(`vt serve exited: ${log}`)
    try { if ((await fetch(`http://127.0.0.1:${PORT}/health`)).ok && child.exitCode == null) return child } catch (e) { /* not up yet */ }
    await new Promise((r) => setTimeout(r, 100))
  }
  child.kill('SIGTERM')
  throw new Error(`vt serve did not answer on ${PORT}: ${log}`)
}
const stop = (child) => new Promise((resolve) => { if (child.exitCode != null) return resolve(); child.once('exit', resolve); child.kill('SIGTERM') })
/** Every record vt serve spooled (one line per file). */
const spooled = () => (existsSync(SPOOL) ? readdirSync(SPOOL).filter((f) => f.endsWith('.jsonl')) : [])
  .flatMap((f) => readFileSync(join(SPOOL, f), 'utf8').split('\n').filter(Boolean).map((l) => JSON.parse(l)))
/** The KPI rows top to bottom, with their boxes. */
const rows = (page) => page.evaluate(() => [...document.querySelectorAll('[data-testid="vt-kg-row"], [data-testid="vt-kg-head"]')]
  .map((el) => ({ kpi: el.dataset.kpi || null, head: el.dataset.testid === 'vt-kg-head', r: el.getBoundingClientRect().toJSON(),
    name: (el.querySelector('.vt-kg-nt, .vt-kg-gt') || {}).textContent || '', value: (el.querySelector('.vt-kg-val') || {}).textContent || '',
    hero: !!el.querySelector('.vt-kg-hero') }))
  .filter((x) => x.r.height > 0).sort((a, b) => a.r.top - b.r.top))
const order = async (page) => (await rows(page)).filter((x) => !x.head).map((x) => x.kpi)
const waitFor = async (page, fn, arg, what, ms = 15000) => { try { await page.waitForFunction(fn, arg, { timeout: ms }) } catch (e) { throw new Error(`timed out waiting for ${what}`) } }

let browser, server
try {
  server = await serve()
  browser = await chromium.launch({ headless: true })
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } })
  const page = await context.newPage()
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await page.goto(`http://127.0.0.1:${PORT}/#/track/${TRACK}`, { waitUntil: 'load' })
  await waitFor(page, () => document.querySelectorAll('[data-testid="vt-kg-row"]').length >= 4 && document.querySelector('[data-testid="vt-ov-hero-kpi"]'), null, 'the dashboard')
  await page.waitForTimeout(800)
  await shot(page, '1-landing')

  // 1. the landing's order
  const layout = await page.evaluate(() => {
    const b = (s) => { const el = document.querySelector(s); return el ? el.getBoundingClientRect().toJSON() : null }
    return { sections: [...document.querySelectorAll('.pg-body [data-section]')].map((s) => s.dataset.section),
      hero: b('[data-testid="vt-ov-hero"]'), heroKpi: b('[data-testid="vt-ov-hero-kpi"]'), firstGroup: b('[data-testid="vt-kg-head"]'),
      slot: b('[data-testid="vt-ov-slot"]'), readme: b('[data-testid="vt-readme"]'), dash: b('[data-testid="vt-ov-dashboard"]') }
  })
  check(layout.sections.slice(0, 3).join() === 'hero,kpis,readme', `the landing's order: ${layout.sections.join(', ')}`)
  check(!!layout.heroKpi && layout.heroKpi.bottom <= layout.firstGroup.top && layout.heroKpi.width > layout.dash.width / 2,
    `the hero KPI is large (${layout.heroKpi && Math.round(layout.heroKpi.width)} of ${Math.round(layout.dash.width)} px) and above the first group`)
  check(!!layout.readme && layout.readme.top >= layout.slot.bottom - 1, `the README comes after the dashboard (${layout.readme && Math.round(layout.readme.top)} >= ${Math.round(layout.slot.bottom)})`)

  // 2. the classic head's order, the headline marked hero
  const before = await rows(page)
  check(JSON.stringify(await order(page)) === JSON.stringify(['sppm', 'success_rate', 'compute_mean_s', 'compute_p95_s']), `the rows: ${(await order(page)).join(', ')}`)
  check(before.find((x) => x.kpi === 'sppm').hero, 'the headline row is marked hero')

  // 3. a native drag by the handle, onto success_rate's top edge
  const handle = page.locator('[data-testid="vt-kg-row"][data-kpi="compute_mean_s"] .vt-kg-handle')
  const target = page.locator('[data-testid="vt-kg-row"][data-kpi="success_rate"]')
  await handle.dragTo(target, { targetPosition: { x: 80, y: 4 } })
  await waitFor(page, () => [...document.querySelectorAll('[data-testid="vt-kg-row"]')].filter((e) => e.getBoundingClientRect().height > 0)
    .sort((a, b) => a.getBoundingClientRect().top - b.getBoundingClientRect().top).map((e) => e.dataset.kpi)[1] === 'compute_mean_s', null, 'the new order drawn')
  await shot(page, '2-dragged')
  const after = await order(page)
  check(JSON.stringify(after) === JSON.stringify(['sppm', 'compute_mean_s', 'success_rate', 'compute_p95_s']), `after the drag: ${after.join(', ')}`)
  const state = await page.evaluate(() => { const s = document.querySelector('[data-testid="vt-ov-state"]'); return s ? s.dataset.state : null })
  check(state === 'saving', `the page says the order is being saved (${state})`)
  await page.waitForTimeout(1200)
  let recs = spooled().filter((r) => r.type === 'edit')
  check(recs.length === 1, `vt serve spooled one edit (${recs.length})`)
  const rec = recs[0] || {}
  check(rec.key === 'vibe-kpi-layout' && rec.track === TRACK && rec.by && rec.by.via === 'page' && !rec.by.agent, `a person's vibe-kpi-layout edit, from the page (${rec.key}, ${JSON.stringify(rec.by)})`)
  check(JSON.stringify(rec.value) === JSON.stringify({ groups: [{ title: 'KPIs', kpis: ['sppm', 'compute_mean_s', 'success_rate', 'compute_p95_s'] }] }),
    `its value is the new order (${JSON.stringify(rec.value)})`)
  check(rec.base === NOTE_SHA, `its base is the note's sha256 (${String(rec.base).slice(0, 12)}…)`)

  // 4. the menu (the keyboard and touch path): one save in flight, so the second change waits
  await page.click('[data-testid="vt-kg-row"][data-kpi="compute_p95_s"] .vt-kg-menu')
  await page.click('[data-testid="vt-kg-menu"] button:has-text("Make it the first")')
  await waitFor(page, () => [...document.querySelectorAll('[data-testid="vt-kg-row"]')].filter((e) => e.getBoundingClientRect().height > 0)
    .sort((a, b) => a.getBoundingClientRect().top - b.getBoundingClientRect().top).map((e) => e.dataset.kpi)[0] === 'compute_p95_s', null, 'the menu move drawn')
  check((await order(page))[0] === 'compute_p95_s', `"Make it the first" put compute_p95_s first (${(await order(page)).join(', ')})`)
  await page.waitForFunction(() => [...document.querySelectorAll('[data-testid="vt-ov-hero-kpi"]')].map((b) => b.dataset.heroKpi).join() === 'compute_p95_s', null, { timeout: 15000 }).catch(() => {})
  check(await page.evaluate(() => [...document.querySelectorAll('[data-testid="vt-ov-hero-kpi"]')].map((b) => b.dataset.heroKpi).join()) === 'compute_p95_s', 'the hero follows the new first KPI')
  await page.waitForTimeout(1200)
  recs = spooled().filter((r) => r.type === 'edit')
  check(recs.length === 1, `the second change waits for the first to land (still ${recs.length} spooled)`)

  // 5. a phone
  const phone = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })
  const p2 = await phone.newPage()
  p2.on('pageerror', (e) => errors.push(e.message))
  await p2.goto(`http://127.0.0.1:${PORT}/#/track/${TRACK}`, { waitUntil: 'load' })
  await waitFor(p2, () => document.querySelectorAll('[data-testid="vt-kg-row"]').length >= 4, null, 'the rows at 390 px')
  await p2.waitForTimeout(800)
  await shot(p2, '3-phone')
  const m = await p2.evaluate(() => ({ over: document.documentElement.scrollWidth - document.documentElement.clientWidth,
    col: (document.querySelector('[data-testid="vt-kg-group"]') || document.body).getBoundingClientRect().width,
    rows: [...document.querySelectorAll('[data-testid="vt-kg-row"]')].map((e) => ({ w: e.getBoundingClientRect().width,
      name: e.querySelector('.vt-kg-nt').getBoundingClientRect().width, val: e.querySelector('.vt-kg-val').getBoundingClientRect().width })) }))
  check(m.over <= 0, `no sideways scroll at 390 px (${m.over} px over)`)
  check(m.rows.every((r) => r.w >= m.col - 20 && r.name > 40 && r.val > 20), `every row spans the column with its name and number drawn (${m.rows.map((r) => `${Math.round(r.w)}/${Math.round(r.name)}/${Math.round(r.val)}`).join(' ')})`)
  await phone.close()
  check(errors.length === 0, `no page errors${errors.length ? ': ' + errors.join(' | ') : ''}`)
} finally {
  if (browser) await browser.close()
  if (server) await stop(server)
  rmSync(tmp, { recursive: true, force: true })
}
console.log(failures ? `${NAME}: FAIL (${failures})` : `${NAME}: PASS`)
process.exit(failures ? 1 : 0)
