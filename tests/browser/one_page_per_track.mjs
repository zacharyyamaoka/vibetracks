// One page per track on the LIVE page (PEP 0011 §14; Zach, Oct 25: "lets just have one concept. that of a track"), with
// app.js's own boot and hashchange, which Storybook's harness only mirrors. Every claim is MEASURED (a box on the page,
// the address bar, history.length), never DOM presence alone:
//   - a link written before Oct 25, "#/project/<id>", is rewritten to "#/track/<id>" in place: on load, and on a hash
//     change in the page (Back then skips the old link), its query kept (an open side peek too);
//   - a top-level track with KPIs of its own and a sub-track (the coordinator's re-check, Oct 25: on the old route its
//     KPI tiles opened no drill-down), opened from its sidebar row, opens its drill-down from a real click on its tile;
//   - the headline a parent reads in a sub-track opens that KPI's drill-down, on the sub-track's page.
//
//   node tests/browser/one_page_per_track.mjs            (from anywhere; VT_PORT=4815 by default)
//
// It starts `python3 -m vibetracks.views serve` itself, twice on one port, one after the other: over the owner fixture
// bundle (fixtures/expected/bundle), then over a copy of it in which t-claim (KPIs of its own) is top-level with
// t-needs under it, as `vibe-parent` in the two notes would put them. Every server it starts is stopped by its pid;
// nothing outside a temporary folder is written. A missing Playwright or browser is a SKIP (exit 0, said loudly).

import { spawn } from 'node:child_process'
import { cpSync, existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const NAME = 'one_page_per_track'
const REPO = fileURLToPath(new URL('../..', import.meta.url))
const PORT = Number(process.env.VT_PORT || 4815)
const HOST = 'b55e9683-7854-4121-a56a-9bae7c3ab1da'
const PLAYWRIGHT = process.env.VT_PLAYWRIGHT || join(REPO, 'storybook/node_modules/playwright/index.mjs')
if (!existsSync(PLAYWRIGHT)) { console.log(`SKIP ${NAME}: no Playwright at ${PLAYWRIGHT} (set VT_PLAYWRIGHT)`); process.exit(0) }
const { chromium } = await import(pathToFileURL(PLAYWRIGHT).href)

let failures = 0
const check = (ok, message) => { console.log(`${ok ? 'ok  ' : 'FAIL'} ${message}`); if (!ok) failures++ }

// ------------------------------------------------------------------ the two bundles
const tmp = mkdtempSync(join(tmpdir(), 'vt-one-page-'))
const OWNER = join(REPO, 'fixtures/expected/bundle')
const SPACES = { home: join(REPO, 'fixtures/spaces/home'), work: join(REPO, 'fixtures/spaces/work') }
const OWN = 't-claim', KID = 't-needs', PARENT = 'fixture-robotics'
/** The owner bundle with OWN top-level and KID under it; the two trees' roll-ups recomputed as vt state's rollup()
 *  does (the worst word, a count per word, what waits, the newest activity), PARENT reading no headline in OWN. */
function topParentBundle() {
  const out = join(tmp, 'top-parent')
  cpSync(OWNER, out, { recursive: true })
  const path = join(out, 'state.json')
  const state = JSON.parse(readFileSync(path, 'utf8'))
  const by = Object.fromEntries(state.tracks.map((t) => [t.id, t]))
  by[PARENT].children = by[PARENT].children.filter((c) => c !== OWN && c !== KID)
  Object.assign(by[OWN], { parent: null, children: [KID] })
  by[KID].parent = OWN
  if (by[PARENT].headline && by[PARENT].headline.track === OWN) {
    by[PARENT].headline = null
    by[PARENT].answer.improving = { word: null, kpi: null, from: null, to: null, window_d: 7, why: 'no headline KPI' }
  }
  const ORDER = ['needs_you', 'error', 'stale', 'working', 'idle']
  const WORDS = ['needs_you', 'error', 'stale', 'working', 'idle', 'paused', 'done', 'archived', 'ended', 'unknown']
  for (const id of [OWN, PARENT]) {
    const members = []
    ;(function walk(x) { members.push(x); for (const t of state.tracks) if (t.parent === x.id) walk(t) })(by[id])
    const tally = {}
    for (const m of members) tally[m.state.word] = (tally[m.state.word] || 0) + 1
    const sum = (f) => members.map(f).filter((n) => typeof n === 'number').reduce((a, b) => a + b, 0)
    by[id].rollup = Object.assign({}, by[id].rollup || {}, {
      word: ORDER.find((w) => tally[w]) || by[id].state.word,
      counts: Object.fromEntries(WORDS.filter((w) => tally[w]).map((w) => [w, tally[w]])),
      waiting: { count: sum((m) => m.answer.waiting.count), blocking: sum((m) => m.answer.waiting.blocking) },
      last_activity: members.map((m) => m.answer.moving.last_activity).filter(Boolean).sort().pop() || null,
    })
  }
  writeFileSync(path, JSON.stringify(state, null, 1))
  return out
}

// ------------------------------------------------------------------ vt serve, started and stopped by pid
async function serve(bundle) {
  // the port must be free: an answer from a server this script did not start would be measured instead of ours
  try { await fetch(`http://127.0.0.1:${PORT}/health`); throw new Error(`port ${PORT} already answers: someone else's server (set VT_PORT)`) } catch (e) { if (/already answers/.test(e.message)) throw e }
  const args = ['-m', 'vibetracks.views', 'serve', '--port', String(PORT), '--bundle', bundle, '--space', `home=${SPACES.home}`,
    '--space', `work=${SPACES.work}`, '--person', 'owner@example.com', '--host-id', HOST, '--spool', join(tmp, 'spool'), '--no-tick']
  const child = spawn('python3', args, { cwd: tmp, stdio: ['ignore', 'pipe', 'pipe'],
    env: { ...process.env, PYTHONPATH: REPO, PYTHONDONTWRITEBYTECODE: '1', VT_HOME: join(tmp, 'vthome') } })
  let log = ''
  child.stdout.on('data', (b) => { log += b })
  child.stderr.on('data', (b) => { log += b })
  for (let i = 0; i < 100; i++) {
    if (child.exitCode != null) throw new Error(`vt serve exited: ${log}`)
    try { const r = await fetch(`http://127.0.0.1:${PORT}/health`); if (r.ok && child.exitCode == null) return child } catch (e) { /* not up yet */ }
    await new Promise((r) => setTimeout(r, 100))
  }
  child.kill('SIGTERM')
  throw new Error(`vt serve did not answer on ${PORT}: ${log}`)
}
const stop = (child) => new Promise((resolve) => { if (child.exitCode != null) return resolve(); child.once('exit', resolve); child.kill('SIGTERM') })

// ------------------------------------------------------------------ what the page shows
const BASE = () => `http://127.0.0.1:${PORT}/`
/** The track page of `id` once drawn (its Overview's sections are on the page). */
const trackPage = (page, id) => page.waitForSelector(`[data-testid="vt-track-page"][data-track-id="${id}"] .pg-body [data-section]`, { timeout: 15000 })
/** The side peek's KPI drill-down once its chart is drawn: the peek's box and its crumbs. */
async function drilldown(page) {
  await page.waitForFunction(() => {
    const c = document.querySelector('vt-peek:not([hidden]) vt-kpi-drilldown vt-kpi-progress')
    return c && c.dataset.state === 'ready'
  }, null, { timeout: 15000 })
  return page.evaluate(() => {
    const peek = document.querySelector('vt-peek:not([hidden])'), r = peek.getBoundingClientRect()
    return { w: r.width, h: r.height, vw: innerWidth, crumbs: [...peek.querySelectorAll('[data-testid="vtp-crumbs"] .vtp-crumb')].map((c) => c.textContent.trim()) }
  })
}
const titleOf = (page, id) => page.evaluate((x) => (window.VT.findTrack(x) || {}).title || null, id)
/** A real click on the element `selector` names once the page has not re-rendered for 300 ms (a click on an element
 *  a re-render has just replaced reaches no handler). */
async function press(page, selector) {
  await page.evaluate(() => new Promise((resolve) => {
    let timer = setTimeout(done, 300)
    const obs = new MutationObserver(() => { clearTimeout(timer); timer = setTimeout(done, 300) })
    const cap = setTimeout(done, 5000)
    function done() { obs.disconnect(); clearTimeout(cap); resolve() }
    obs.observe(document.getElementById('vt-home'), { childList: true, subtree: true })
  }))
  await page.locator(selector).first().click()
}

let browser, server
try {
  browser = await chromium.launch({ headless: true })
  const errors = []
  const fresh = async () => {
    const context = await browser.newContext({ viewport: { width: 1400, height: 900 } })
    const page = await context.newPage()
    page.on('pageerror', (e) => errors.push(e.message))
    return { context, page }
  }

  // ---------------------------------------------------------------- 1. the owner bundle
  server = await serve(OWNER)
  {
    const { context, page } = await fresh()
    await page.goto(`${BASE()}#/project/${PARENT}`, { waitUntil: 'load' })
    await page.waitForSelector('#vt-home[data-ready="1"]', { timeout: 15000 })
    await trackPage(page, PARENT)
    const loaded = await page.evaluate(() => ({ hash: location.hash, n: history.length, route: window.VT.route }))
    check(loaded.hash === `#/track/${PARENT}` && loaded.route.name === 'track' && loaded.route.id === PARENT,
      `an old link opened on load is rewritten: ${loaded.hash}, route ${loaded.route.name}/${loaded.route.id}`)
    const sub = await page.evaluate(() => { const s = document.querySelector('[data-section="subtracks"]'); const r = s && s.getBoundingClientRect(); return r ? [r.width, r.height] : null })
    check(!!sub && sub[0] > 0 && sub[1] > 0, `it is the track page every track has, Sub-tracks drawn (${sub ? sub.map(Math.round).join('×') : 'none'})`)
    // a hash change in the page to an old link: rewritten before anything reads it; Back skips it
    await page.evaluate((id) => { location.hash = `#/project/${id}?tab=overview` }, OWN)
    await trackPage(page, OWN)
    const moved = await page.evaluate(() => ({ hash: location.hash, n: history.length, route: window.VT.route }))
    check(moved.hash === `#/track/${OWN}?tab=overview` && moved.route.id === OWN, `an old link followed in the page is rewritten: ${moved.hash}`)
    check(moved.n === loaded.n + 1, `one history entry for it, the rewritten one (${loaded.n} → ${moved.n})`)
    await page.goBack()
    await trackPage(page, PARENT)
    check(await page.evaluate(() => location.hash) === `#/track/${PARENT}`, 'Back returns to the page before it, never to the old link')
    // the headline PARENT reads in a sub-track: a real click opens that KPI's drill-down on the sub-track's page
    const h = await page.evaluate((id) => window.VT.findTrack(id).headline, PARENT)
    await press(page, '[data-testid="vt-headline-readin-tile"]')
    const read = await drilldown(page)
    const at = await page.evaluate(() => ({ hash: location.hash, route: window.VT.route }))
    check(at.route.id === h.track && at.hash.startsWith(`#/track/${h.track}?peek=`), `the headline tile opens ${h.track}'s page with the peek: ${at.hash}`)
    check(read.w > read.vw * 0.3 && read.h > 300 && read.crumbs[0] === await titleOf(page, h.track) && read.crumbs.length === 2,
      `its drill-down is drawn beside that page (${Math.round(read.w)}×${Math.round(read.h)}; ${read.crumbs.join(' › ')})`)
    // an old link with a peek in it keeps the peek
    await page.evaluate((id) => { location.hash = `#/project/${id}?peek=${encodeURIComponent('kpi:sppm')}` }, OWN)
    const kept = await drilldown(page)
    check(await page.evaluate(() => location.hash) === `#/track/${OWN}?peek=${encodeURIComponent('kpi:sppm')}` && kept.crumbs.length === 2,
      `an old link with a side peek keeps it: ${kept.crumbs.join(' › ')}`)
    // nothing on the page links to the old route
    const old = await page.evaluate(() => [...document.querySelectorAll('a[href]')].map((a) => a.getAttribute('href')).filter((x) => /^#\/(?!track\/|review|$|\?)/.test(x)))
    check(old.length === 0, `no link on the page names another route (${old.join(', ') || 'none'})`)
    await context.close()
  }
  await stop(server)

  // ---------------------------------------------------------------- 2. a top-level track with KPIs and a sub-track
  server = await serve(topParentBundle())
  {
    const { context, page } = await fresh()
    await page.goto(BASE(), { waitUntil: 'load' })
    await page.waitForSelector('#vt-home[data-ready="1"]', { timeout: 15000 })
    const row = `[data-testid="vt-side-track"][data-track-id="${OWN}"]`
    const shape = await page.evaluate(([id, sel]) => ({ t: window.VT.findTrack(id), href: (document.querySelector(sel) || { getAttribute: () => null }).getAttribute('href') }), [OWN, row])
    check(shape.t.parent === null && shape.t.children.join() === KID, `${OWN} is top-level with ${KID} under it`)
    check(shape.href === `#/track/${OWN}`, `its sidebar row links to its track page (${shape.href})`)
    await press(page, `${row} .t`)
    await trackPage(page, OWN)
    await page.waitForSelector(`[data-testid="vt-track-page"][data-track-id="${OWN}"] [data-testid="vtk-l0"]`, { timeout: 15000 })
    await press(page, `[data-testid="vt-track-page"][data-track-id="${OWN}"] [data-testid="vtk-l0"]`)
    const dd = await drilldown(page)
    const at = await page.evaluate(() => ({ hash: location.hash, route: window.VT.route }))
    check(at.route.id === OWN && /[?&]peek=kpi/.test(at.hash), `a real click on its L0 tile opens the drill-down beside its page (${at.hash})`)
    check(dd.w > dd.vw * 0.3 && dd.h > 300 && dd.crumbs[0] === await titleOf(page, OWN) && dd.crumbs.length === 2,
      `the drill-down is drawn (${Math.round(dd.w)}×${Math.round(dd.h)}; ${dd.crumbs.join(' › ')})`)
    await context.close()
  }
  await stop(server)
  server = null
  check(errors.length === 0, `no page errors${errors.length ? ': ' + errors.join(' | ') : ''}`)
} finally {
  if (server) await stop(server)
  if (browser) await browser.close()
  rmSync(tmp, { recursive: true, force: true })
}
console.log(failures ? `${NAME}: FAIL (${failures})` : `${NAME}: PASS`)
process.exit(failures ? 1 : 0)
