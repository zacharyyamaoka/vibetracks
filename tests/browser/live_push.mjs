// Live push (PEP 0017) on the LIVE page: a point a producer appends reaches the pixel without a timer, and the page that
// redraws keeps what the reader had. A ticking `vt serve` on a throwaway machine (a HOME, its host.json, a VT_HOME
// whose config.toml names copies of the fixture spaces, no adapter), on a free port; the page in headless Chromium on
// t-claim's Overview, whose headline is sppm from producers/syn. Every claim is MEASURED on the page:
//   - "live" is shown while the stream is up (data-live="true"), and the headline card shows a new point's value
//     within PUSH_MS of the write, with no reload;
//   - across that update the window's scroll, the open side peek (the headline's drill-down) and the run panel stay as
//     they were, and the live chart is the same ECharts instance with one reading more in its range (it appended);
//   - with api/events refused, the page says "updated N ago" (data-live="false") and the 10 s poll still brings the
//     next point in.
//
//   node tests/browser/live_push.mjs                       the checks above
//   node tests/browser/live_push.mjs --measure 10          the write -> pixel time, 10 trials: per hop and the median
//                                    [--jitter 60000]      a random pause of up to 60 s before each trial
//   node tests/browser/live_push.mjs --record <file.webm>  a short clip of a value updating live
//   VT_REPO=<another checkout> ...                         serve and draw that checkout's code (a "before" figure)
//
// It starts the server itself and stops it by its pid; nothing outside a temporary folder is written. A missing
// Playwright is a SKIP (exit 0, said loudly).

import { spawn } from 'node:child_process'
import { appendFileSync, cpSync, existsSync, mkdirSync, mkdtempSync, readFileSync, renameSync, rmSync, writeFileSync } from 'node:fs'
import { createServer } from 'node:net'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const NAME = 'live_push'
const HERE = fileURLToPath(new URL('../..', import.meta.url))
const REPO = process.env.VT_REPO || HERE
const HOST = 'b55e9683-7854-4121-a56a-9bae7c3ab1da'
const PUSH_MS = 3000
const POLL_MS = 10000
const PLAYWRIGHT = process.env.VT_PLAYWRIGHT || join(HERE, 'storybook/node_modules/playwright/index.mjs')
if (!existsSync(PLAYWRIGHT)) { console.log(`SKIP ${NAME}: no Playwright at ${PLAYWRIGHT} (set VT_PLAYWRIGHT)`); process.exit(0) }
const { chromium } = await import(pathToFileURL(PLAYWRIGHT).href)

const args = process.argv.slice(2)
const MEASURE = args.includes('--measure') ? Number(args[args.indexOf('--measure') + 1] || 10) : 0
const RECORD = args.includes('--record') ? args[args.indexOf('--record') + 1] : null
// a random pause before each trial, up to this many ms: a timer-driven server (a 60 s state pass) is otherwise met at the
// same phase every trial, and the median measures the phase, not the wait
const JITTER = args.includes('--jitter') ? Number(args[args.indexOf('--jitter') + 1] || 0) : 0

let failures = 0
const check = (ok, message) => { console.log(`${ok ? 'ok  ' : 'FAIL'} ${message}`); if (!ok) failures++ }
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
const free = () => new Promise((resolve) => { const s = createServer(); s.listen(0, '127.0.0.1', () => { const p = s.address().port; s.close(() => resolve(p)) }) })

const tmp = mkdtempSync(join(process.env.TMPDIR || tmpdir(), 'vt-live-'))

// ------------------------------------------------------------------ the throwaway machine
function machine() {
  const home = join(tmp, 'machine'), vtHome = join(home, '.vibetracks')
  for (const d of [join(home, '.folder-sync'), vtHome, join(tmp, 'tmp')]) mkdirSync(d, { recursive: true })
  writeFileSync(join(home, '.folder-sync/host.json'), JSON.stringify({ schema: 'folder-sync-host/1', id: HOST, name: 'ws', created_at: '2026-10-01T00:00:00Z' }))
  const spaces = {}
  for (const name of ['home', 'work']) { spaces[name] = join(tmp, 'vt', name); cpSync(join(HERE, 'fixtures/spaces', name), spaces[name], { recursive: true }) }
  // WHY adapters = ["none"]: a real adapter would read this machine's real agent logs
  writeFileSync(join(vtHome, 'config.toml'), 'person = "owner@example.com"\nhome = "home"\n'
    + Object.entries(spaces).map(([n, p]) => `\n[spaces.${n}]\npath = ${JSON.stringify(p)}\nwriter = "${HOST}"\n`).join('') + '\n[ingest]\nadapters = ["none"]\n')
  return { vtHome, series: join(spaces.work, 'producers/syn/kpi_series.jsonl'),
    env: { HOME: home, USERPROFILE: home, VT_HOME: vtHome, TMPDIR: join(tmp, 'tmp') } }
}
const point = (value) => JSON.stringify({ schema: 'vt-kpi-point/1', t: new Date().toISOString().replace(/\.\d+Z$/, 'Z'), status: 'measured', kpi: 'sppm', value,
  labels: { model: 'M9.live', role: 'champion', lane: 'models', tier: 'full' }, source: { code_sha: 'live0017', bench_version: 'v2' }, n: null }) + '\n'

// ------------------------------------------------------------------ vt serve, started and stopped by pid
async function serve(m, port) {
  const child = spawn('python3', ['-m', 'vibetracks.views', 'serve', '--port', String(port)], { cwd: tmp, stdio: ['ignore', 'pipe', 'pipe'],
    env: { ...process.env, ...m.env, PYTHONPATH: REPO, PYTHONDONTWRITEBYTECODE: '1' } })
  let log = ''
  child.stdout.on('data', (b) => { log += b })
  child.stderr.on('data', (b) => { log += b })
  child.log = () => log
  for (let i = 0; i < 600; i++) {
    if (child.exitCode != null) throw new Error(`vt serve exited: ${log}`)
    try { const r = await fetch(`http://127.0.0.1:${port}/bundle.json`); if (r.ok) return child } catch (e) { /* not up yet */ }
    await sleep(100)
  }
  child.kill('SIGTERM')
  throw new Error(`vt serve wrote no bundle on ${port}: ${log}`)
}
const stop = (child) => new Promise((resolve) => { if (child.exitCode != null) return resolve(); child.once('exit', resolve); child.kill('SIGTERM') })

const HEAD = '[data-keep="ov:t-claim"] .dv-kpi-headline .dv-kpi-value'
const shown = (page) => page.evaluate((sel) => { const el = document.querySelector(sel); return el ? el.textContent.trim() : null }, HEAD)
/** Write a point, then time each hop: the track file vt state wrote (polled here every 20 ms) and the headline drawn. */
async function trial(page, m, value, label) {
  const track = join(m.vtHome, 'bundle/tracks/t-claim.json')
  const wrote = performance.now()
  appendFileSync(m.series, point(value))
  let bundled = null
  const watch = (async () => {
    while (bundled == null && performance.now() - wrote < 120000) {
      try { if (readFileSync(track, 'utf-8').includes(`"value": ${value}`)) bundled = performance.now() } catch (e) { /* mid-rename */ }
      await sleep(20)
    }
  })()
  await page.waitForFunction(([sel, want]) => { const el = document.querySelector(sel); return el && el.textContent.replace(/,/g, '').includes(want) },
    [HEAD, String(value)], { timeout: 120000, polling: 'raf' })
  const drawn = performance.now()
  await watch
  const row = { value, state_ms: Math.round(bundled - wrote), page_ms: Math.round(drawn - bundled), total_ms: Math.round(drawn - wrote) }
  console.log(`${label} ${JSON.stringify(row)}`)
  return row
}
const median = (xs) => { const s = [...xs].sort((a, b) => a - b); return s.length % 2 ? s[(s.length - 1) / 2] : (s[s.length / 2 - 1] + s[s.length / 2]) / 2 }

let browser, server
try {
  const m = machine()
  const port = await free()
  server = await serve(m, port)
  browser = await chromium.launch({ headless: true })
  const errors = []
  const context = await browser.newContext({ viewport: { width: 1280, height: 720 }, ...(RECORD ? { recordVideo: { dir: join(tmp, 'video'), size: { width: 1280, height: 720 } } } : {}) })
  const page = await context.newPage()
  page.on('pageerror', (e) => errors.push(e.message))
  await page.goto(`http://127.0.0.1:${port}/#/track/t-claim`, { waitUntil: 'load' })
  await page.waitForSelector('#vt-home[data-ready="1"]', { timeout: 30000 })
  await page.waitForFunction((sel) => document.querySelector(sel), HEAD, { timeout: 30000 })
  const pushing = await page.waitForSelector('[data-testid="vt-fresh"][data-live="true"]', { timeout: 15000 }).then(() => true, () => false)
  if (!MEASURE) check(pushing, 'the page says "live" while the stream is up')
  else console.log(`page: ${pushing ? 'live (pushed)' : 'never live: this checkout only polls'}`)

  if (MEASURE) {
    await sleep(3000)   // past the first pass's own writes
    const rows = []
    for (let i = 0; i < MEASURE; i++) { await sleep(1500 + Math.round(Math.random() * JITTER)); rows.push(await trial(page, m, 501 + i, `trial ${i + 1}/${MEASURE}`)) }
    const pick = (k) => rows.map((r) => r[k])
    console.log(`MEDIAN ${JSON.stringify({ repo: REPO, trials: rows.length, state_ms: median(pick('state_ms')), page_ms: median(pick('page_ms')), total_ms: median(pick('total_ms')),
      min_ms: Math.min(...pick('total_ms')), max_ms: Math.max(...pick('total_ms')) })}`)
  } else if (RECORD) {
    await page.waitForSelector('vt-kpi-live[data-testid="vt-ov-hero-live"][data-state]', { timeout: 15000 })
    await sleep(1500)
    for (const [i, value] of [612, 648, 701].entries()) { await trial(page, m, value, `clip ${i + 1}/3`); await sleep(1800) }
  } else {
    const live = page.locator('vt-kpi-live[data-testid="vt-ov-hero-live"]')
    await page.waitForFunction(() => { const el = document.querySelector('vt-kpi-live[data-testid="vt-ov-hero-live"]'); return el && el.chart && el.dataset.state }, null, { timeout: 15000 })
    // the reader's state before the update: scrolled, the headline's drill-down open in the side peek, the run panel open
    await page.locator('[data-keep="ov:t-claim"] .dv-kpi-headline').click()
    await page.waitForFunction(() => /[?&]peek=/.test(location.hash) || document.querySelector('vt-peek[open], vt-peek:not([hidden])'), null, { timeout: 10000 }).catch(() => null)
    await page.keyboard.press('Control+j')
    await page.evaluate(() => { const el = document.querySelector('vt-kpi-live[data-testid="vt-ov-hero-live"]'); el.chart.__vtMark = 'kept'; window.scrollTo(0, 240) })
    await sleep(500)
    const before = await page.evaluate(() => {
      const el = document.querySelector('vt-kpi-live[data-testid="vt-ov-hero-live"]')
      const panel = document.querySelector('vt-panel')
      return { y: window.scrollY, hash: location.hash, points: Number(el.dataset.points), panel: panel ? panel.getAttribute('data-open') || String(!panel.hidden) : null,
        peek: !!document.querySelector('vt-peek') && getComputedStyle(document.querySelector('vt-peek')).display !== 'none' }
    })
    check(before.y === 240, `the window is scrolled to ${before.y} before the update`)
    check(/peek/.test(before.hash) && before.peek, `the side peek is open on the headline's drill-down (${before.hash})`)
    // every frame from the write to the redraw: is the headline's number on screen (no flash of an empty card)?
    await page.evaluate((sel) => {
      window.__vtFrames = { seen: 0, blank: 0, chart: 0 }
      const tick = () => {
        const f = window.__vtFrames
        if (f.stop) return
        const el = document.querySelector(sel), live = document.querySelector('vt-kpi-live[data-testid="vt-ov-hero-live"]')
        f.seen++
        if (!el || !el.textContent.trim() || !el.getBoundingClientRect().height) f.blank++
        if (!live || !live.isConnected || !live.getBoundingClientRect().height) f.chart++
        requestAnimationFrame(tick)
      }
      requestAnimationFrame(tick)
    }, HEAD)
    const row = await trial(page, m, 777, 'push')
    check(row.total_ms < PUSH_MS, `the headline shows the new point ${row.total_ms} ms after the write (vt state ${row.state_ms} ms, then the page ${row.page_ms} ms), under ${PUSH_MS}`)
    await sleep(800)
    const frames = await page.evaluate(() => { window.__vtFrames.stop = true; return window.__vtFrames })
    check(frames.blank === 0 && frames.chart === 0, `no frame without the headline's number or the chart while it updated (${frames.seen} frames: ${frames.blank} without the number, ${frames.chart} without the chart)`)
    const after = await page.evaluate(() => {
      const el = document.querySelector('vt-kpi-live[data-testid="vt-ov-hero-live"]')
      const panel = document.querySelector('vt-panel')
      const data = (el.option && el.option.series || []).flatMap((s) => (s.data || []).map((d) => (Array.isArray(d) ? d[1] : d && d.value && d.value[1])))
      return { y: window.scrollY, hash: location.hash, points: Number(el.dataset.points), kept: el.chart && el.chart.__vtMark, last: data.includes(777),
        panel: panel ? panel.getAttribute('data-open') || String(!panel.hidden) : null,
        peek: !!document.querySelector('vt-peek') && getComputedStyle(document.querySelector('vt-peek')).display !== 'none',
        fresh: document.querySelector('[data-testid="vt-fresh"]') && document.querySelector('[data-testid="vt-fresh"]').dataset.live }
    })
    check(after.y === before.y, `the scroll stayed at ${after.y}`)
    check(after.hash === before.hash && after.peek, `the side peek stayed open (${after.hash})`)
    check(after.panel === before.panel, `the run panel stayed as it was (${after.panel})`)
    check(after.kept === 'kept', 'the live chart is the same ECharts instance (redrawn in place, not rebuilt)')
    check(after.points === before.points + 1 && after.last, `the chart appended the point: ${before.points} -> ${after.points} readings in range, 777 among its data`)
    check(after.fresh === 'true', 'the page still says "live"')

    // the fallback: no stream at all, the poll brings the next point
    await page.route('**/api/events', (route) => route.fulfill({ status: 403, contentType: 'application/json', body: '{"error":"refused by the test"}' }))
    await page.reload({ waitUntil: 'load' })
    await page.waitForFunction((sel) => document.querySelector(sel), HEAD, { timeout: 30000 })
    await page.waitForSelector('[data-testid="vt-fresh"][data-live="false"]', { timeout: 15000 })
    const words = await page.locator('[data-testid="vt-fresh"]').evaluate((el) => ({ text: el.textContent, title: el.title }))
    check(/^updated /.test(words.text) && /refused by the test/.test(words.title), `with the stream refused it says "${words.text}" (${words.title.split(' · ')[0]})`)
    const polled = await trial(page, m, 888, 'poll')
    check(polled.total_ms < POLL_MS + PUSH_MS, `the 10 s poll still shows the next point (${polled.total_ms} ms)`)
  }
  check(errors.length === 0, `no page errors${errors.length ? ': ' + errors.join(' | ') : ''}`)
  const video = page.video()
  await context.close()
  if (RECORD && video) { renameSync(await video.path(), RECORD); console.log(`clip: ${RECORD}`) }
} catch (e) {
  failures++
  console.log(`FAIL ${e.message}${server ? `\n${server.log().split('\n').filter((l) => !l.includes('"GET')).slice(-15).join('\n')}` : ''}`)
} finally {
  if (server) await stop(server)
  if (browser) await browser.close()
  rmSync(tmp, { recursive: true, force: true })
}
console.log(failures ? `${NAME}: FAIL (${failures})` : `${NAME}: PASS`)
process.exit(failures ? 1 : 0)
