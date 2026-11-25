// Still while read (vibetracks.1, Zach's feedback fb-b64dda95: "The dashboard randomly shifts and moves while I'm reading
// it"), on the LIVE page: a ticking `vt serve` on a throwaway machine (a HOME, its host.json, a VT_HOME whose config.toml
// names copies of the fixture spaces, no adapter), t-claim's Overview open in three readers at 1400x900, each scrolled to
// a different place: the top, the KPI rows, the README. For DURATION (60 s) live data keeps arriving the way it does on
// Zach's machine: a KPI point every 2 s (the headline, sppm; success_rate every 6 s), an agent's session beating every
// 5 s (it starts, so the hero's Moving answer and the sessions change), a claim note every 10 s (vt claim, applied by the
// tick) and a rule of the road every 20 s (vt remember). Every claim is MEASURED in the page, never DOM presence:
//   - the browser's own layout-shift entries (PerformanceObserver 'layout-shift', none with recent input) sum to 0;
//   - per animation frame, every heading, section, KPI row and the dashboard that was on screen when the minute began
//     stays where it was in the viewport (within half a pixel). The one move allowed is the push of a NEW row that
//     appears on screen above it (a claim or a rule landing in a list the reader sees): it lands in place, where the
//     reader sees it, and is reported apart ("pushed by a new row on screen"). Anything else that moves, a line that
//     wrapped, a part above the reader that grew, a re-render that lost the reader's place, fails;
//   - the updates reached the pixels: the headline's number changed at least 10 times in each reader.
// WHY per frame and not CLS alone: the page re-renders whole, and the browser counts a layout shift only for a node
// that was there in the frame before, so a whole re-render that moved everything can read CLS 0.
//
//   node tests/browser/still_while_read.mjs                          the checks (60 s)
//   VT_DURATION_S=20 node tests/browser/still_while_read.mjs        a shorter minute
//   VT_REPO=<another checkout> node tests/browser/still_while_read.mjs   serve and draw that checkout's code (a "before")
//   VT_PORT=4801 / VT_SHOTS=<dir>                                     the port (default: the first free one from 4800) / shots
//
// It starts the server itself and stops it by its pid; nothing outside a temporary folder is written. A missing
// Playwright is a SKIP (exit 0, said loudly).

import { spawn } from 'node:child_process'
import { appendFileSync, cpSync, existsSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { createServer } from 'node:net'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const NAME = 'still_while_read'
const HERE = fileURLToPath(new URL('../..', import.meta.url))
const REPO = process.env.VT_REPO || HERE
const HOST = 'b55e9683-7854-4121-a56a-9bae7c3ab1da'
const TRACK = 't-claim'
const DURATION_MS = Number(process.env.VT_DURATION_S || 60) * 1000
const VIEW = { width: 1400, height: 900 }
const SHOTS = process.env.VT_SHOTS || null
const PLAYWRIGHT = process.env.VT_PLAYWRIGHT || join(HERE, 'storybook/node_modules/playwright/index.mjs')
if (!existsSync(PLAYWRIGHT)) { console.log(`SKIP ${NAME}: no Playwright at ${PLAYWRIGHT} (set VT_PLAYWRIGHT)`); process.exit(0) }
const { chromium } = await import(pathToFileURL(PLAYWRIGHT).href)

let failures = 0
const check = (ok, message) => { console.log(`${ok ? 'ok  ' : 'FAIL'} ${message}`); if (!ok) failures++ }
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
const freeAt = (port) => new Promise((resolve) => { const s = createServer(); s.once('error', () => resolve(false)); s.listen(port, '127.0.0.1', () => s.close(() => resolve(true))) })
async function pickPort() {
  if (process.env.VT_PORT) return Number(process.env.VT_PORT)
  // WHY from 4800: 4390-4397 are the release channels and their lanes (CLAUDE.md); never start anything there
  for (let p = 4800; p < 4900; p++) if (await freeAt(p)) return p
  throw new Error('no free port in 4800-4899')
}

const tmp = mkdtempSync(join(process.env.TMPDIR || tmpdir(), 'vt-still-'))

// ------------------------------------------------------------------ the throwaway machine (live_push.mjs's)
function machine() {
  const home = join(tmp, 'machine'), vtHome = join(home, '.vibetracks')
  for (const d of [join(home, '.folder-sync'), vtHome, join(tmp, 'tmp')]) mkdirSync(d, { recursive: true })
  writeFileSync(join(home, '.folder-sync/host.json'), JSON.stringify({ schema: 'folder-sync-host/1', id: HOST, name: 'ws', created_at: '2026-10-01T00:00:00Z' }))
  const spaces = {}
  for (const name of ['home', 'work']) { spaces[name] = join(tmp, 'vt', name); cpSync(join(HERE, 'fixtures/spaces', name), spaces[name], { recursive: true }) }
  // WHY adapters = ["none"]: a real adapter would read this machine's real agent logs
  writeFileSync(join(vtHome, 'config.toml'), 'person = "owner@example.com"\nhome = "home"\n'
    + Object.entries(spaces).map(([n, p]) => `\n[spaces.${n}]\npath = ${JSON.stringify(p)}\nwriter = "${HOST}"\n`).join('') + '\n[ingest]\nadapters = ["none"]\n')
  // WHY the agent session variables cleared: a claim from this harness is a person's, whatever shell runs it
  const env = { HOME: home, USERPROFILE: home, VT_HOME: vtHome, TMPDIR: join(tmp, 'tmp'), PYTHONPATH: REPO, PYTHONDONTWRITEBYTECODE: '1',
    CLAUDECODE: '', CLAUDE_CODE_SESSION_ID: '', CLAUDE_SESSION_ID: '', CODEX_SESSION_ID: '' }
  return { vtHome, spaces, env, series: join(spaces.work, 'producers/syn/kpi_series.jsonl') }
}
const iso = (d = new Date()) => d.toISOString().replace(/\.\d+Z$/, 'Z')
const point = (kpi, value) => JSON.stringify({ schema: 'vt-kpi-point/1', t: iso(), status: 'measured', kpi, value,
  labels: { model: 'M9.live', role: 'champion', lane: 'models', tier: 'full' }, source: { code_sha: 'still001', bench_version: 'v2' }, n: null }) + '\n'
const SID = 'claude-code:11111111-0000-4000-8000-0000000000ee'
let eventN = 0
/** One vt-event/1 line of a live agent session on t-claim's branch, in today's file of the fixture host. */
function event(m, fields) {
  const dir = join(m.spaces.home, 'events', HOST)
  mkdirSync(dir, { recursive: true })
  const line = { schema: 'vt-event/1', id: `still${String(++eventN).padStart(11, '0')}`, ts: iso(), host: HOST, src: 'claude-code/log', sid: SID, ...fields }
  appendFileSync(join(dir, `${iso().slice(0, 10)}.jsonl`), JSON.stringify(line) + '\n')
}
/** A vt verb from this checkout on the throwaway machine (claim, remember): spooled, then applied by the server's tick. */
const verb = (m, argv) => new Promise((resolve) => {
  const child = spawn('python3', ['-m', 'vibetracks', ...argv], { cwd: tmp, stdio: ['ignore', 'pipe', 'pipe'], env: { ...process.env, ...m.env } })
  let out = ''
  child.stdout.on('data', (b) => { out += b })
  child.stderr.on('data', (b) => { out += b })
  child.on('exit', (code) => resolve({ code, out }))
})

// ------------------------------------------------------------------ vt serve, started and stopped by pid
async function serve(m, port) {
  const child = spawn('python3', ['-m', 'vibetracks.views', 'serve', '--port', String(port)], { cwd: tmp, stdio: ['ignore', 'pipe', 'pipe'],
    env: { ...process.env, ...m.env } })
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

// ------------------------------------------------------------------ in the page: the reader's view, measured per frame
/** Installed once the reader is in place: what is on screen now (each element's key and viewport top), then per frame
 *  how far each of them moved, the scroll, and the browser's layout shifts. Keys are what a reader recognises: a
 *  section, a heading's words, a KPI row's KPI; a key seen twice gets #2. */
function startWatch(headSel) {
  let SEL = '[data-section], h1, h2, h3, [data-testid="vt-kg-row"], [data-testid="vt-kg-head"], [data-testid="vt-kg-subhead"], '
    + '[data-testid="vt-ov-head"], [data-testid="vt-ov-slot"], [data-testid="vt-ov-foot"], [data-testid="vt-ov-hero"], [data-testid="vt-tabs"], .pg-tr'
  const keyed = () => {
    const out = new Map()
    for (const el of document.querySelectorAll(SEL)) {
      const r = el.getBoundingClientRect()
      if (r.height <= 0) continue
      const base = el.dataset.section ? `section:${el.dataset.section}`
        : el.dataset.kpi ? `${el.dataset.testid || 'kpi'}:${el.dataset.kpi}`
          : el.dataset.testid ? `${el.dataset.testid}:${(el.textContent || '').trim().slice(0, 30)}`
            : `${el.tagName.toLowerCase()}${el.className ? '.' + String(el.className).split(' ')[0] : ''}:${(el.textContent || '').trim().slice(0, 40)}`
      let k = base, n = 1
      while (out.has(k)) k = `${base}#${++n}`
      out.set(k, { top: r.top, h: r.height })
    }
    return out
  }
  const W = (window.__still = { start: new Map(), moved: 0, worst: '', why: [], pushed: 0, pushes: [], frames: 0, shifts: [], heads: new Set(), stop: false })
  for (const [k, b] of keyed()) if (b.top >= 0 && b.top < innerHeight) W.start.set(k, b.top)
  W.inView = W.start.size
  const drift = new Map([...W.start.keys()].map((k) => [k, 0]))
  const po = new PerformanceObserver((list) => { for (const e of list.getEntries()) if (!e.hadRecentInput) W.shifts.push({ value: e.value, sources: (e.sources || []).map((s) => `${s.node ? (s.node.dataset && (s.node.dataset.testid || s.node.dataset.section)) || s.node.className || s.node.nodeName : '?'} ${Math.round(s.previousRect.top)}->${Math.round(s.currentRect.top)}`).join('; ') }) })
  po.observe({ type: 'layout-shift' })
  W.po = po
  // the why's wider net: every paragraph and every named part, so a line that wraps is found too
  const SEL_WHY = `${SEL}, #vt-home p, #vt-home [data-testid], #vt-home header, #vt-home .pg-callout`
  const wide = () => { const keep = SEL; SEL = SEL_WHY; try { return keyed() } finally { SEL = keep } }
  let prev = wide()
  const frame = () => {
    if (W.stop) return
    W.frames++
    const now = wide()
    // the rows new on screen this frame: a key that was not there before. A part whose words changed (the hero, the
    // state line) is the same kind of part going and coming, so a new key of a kind that also went is not a new row
    const kind = (k) => k.slice(0, k.indexOf(':'))
    const went = new Map()
    for (const [k] of prev) if (!now.has(k)) went.set(kind(k), (went.get(kind(k)) || 0) + 1)
    const fresh = [...now].filter(([k, b]) => {
      if (prev.has(k) || b.top < 0 || b.top >= innerHeight) return false
      const n = went.get(kind(k)) || 0
      if (n) { went.set(kind(k), n - 1); return false }
      return true
    })
    for (const [k] of W.start) {
      const a = prev.get(k), b = now.get(k)
      if (a == null || b == null) continue          // gone for this frame: counted by the shift entries, if it moved anything
      const d = b.top - a.top
      if (Math.abs(d) <= 0.5) continue
      // WHY <= : a row inserted right above it starts exactly where it was
      const by = fresh.find(([, f]) => f.top <= a.top + 0.5)
      if (by && d > 0) { W.pushed = Math.max(W.pushed, Math.abs(drift.get(k) + d)); if (W.pushes.length < 6) W.pushes.push(`${k} pushed ${Math.round(d)} px by the new ${by[0].slice(0, 50)}`); continue }
      drift.set(k, drift.get(k) + d)
      const total = Math.abs(drift.get(k))
      if (total > W.moved + 0.5) {
        W.moved = total
        W.worst = `${k} ${Math.round(W.start.get(k))} -> ${Math.round(W.start.get(k) + drift.get(k))} (frame ${W.frames})`
        // the why: what above it changed height, appeared or went since the last frame
        if (W.why.length < 12) {
          const changed = []
          for (const [j, nb] of now) { const pa = prev.get(j); if (nb.top > b.top) continue; if (!pa) changed.push(`+${j} (${Math.round(nb.h)} px)`); else if (Math.abs(pa.h - nb.h) > 0.5) changed.push(`${j} ${Math.round(pa.h)}->${Math.round(nb.h)} px`) }
          for (const [j, pa] of prev) if (!now.has(j) && pa.top <= a.top) changed.push(`-${j} (${Math.round(pa.h)} px)`)
          W.why.push(`frame ${W.frames}, ${k}: ${changed.slice(0, 6).join(', ') || 'nothing keyed above it changed height'}`)
        }
      }
    }
    prev = now
    const h = document.querySelector(headSel)
    if (h) W.heads.add(h.textContent.trim())
    requestAnimationFrame(frame)
  }
  requestAnimationFrame(frame)
  return W.inView
}
function endWatch() {
  const W = window.__still
  W.stop = true
  W.po.disconnect()
  return { why: W.why, inView: W.inView, frames: W.frames, moved: Math.round(W.moved * 10) / 10, worst: W.worst, pushed: Math.round(W.pushed), pushes: W.pushes,
    cls: Math.round(W.shifts.reduce((a, s) => a + s.value, 0) * 10000) / 10000, shifts: W.shifts.length,
    sources: [...new Set(W.shifts.map((s) => s.sources))].slice(0, 6), heads: W.heads.size }
}

// the hero KPI's number in the dashboard (PEP 0014), or the classic head's when the dashboard is not drawn
const HEAD = '[data-keep="ov:t-claim"] .dv-kpi-headline .dv-kpi-value, [data-testid="vt-ov-host"] .dv-kpi-value, .vtk-l0 .vtk-l0-val'
const READERS = [
  { name: 'top', place: () => 0 },
  { name: 'KPI rows', place: () => { const el = document.querySelector('[data-testid="vt-kg-row"]'); return el ? el.getBoundingClientRect().top + scrollY - 260 : 700 } },
  { name: 'README', place: () => { const el = document.querySelector('[data-section="readme"]'); return el ? el.getBoundingClientRect().top + scrollY - 120 : 1600 } },
]

let browser, server
try {
  const m = machine()
  const port = await pickPort()
  server = await serve(m, port)
  console.log(`vt serve from ${REPO} on http://127.0.0.1:${port}/ (pid ${server.pid})`)
  browser = await chromium.launch({ headless: true })
  const errors = []
  const pages = []
  for (const r of READERS) {
    const context = await browser.newContext({ viewport: VIEW })
    const page = await context.newPage()
    page.on('pageerror', (e) => errors.push(`${r.name}: ${e.message}`))
    await page.goto(`http://127.0.0.1:${port}/#/track/${TRACK}`, { waitUntil: 'load' })
    await page.waitForSelector('#vt-home[data-ready="1"]', { timeout: 30000 })
    await page.waitForFunction((sel) => document.querySelector(sel), HEAD, { timeout: 30000 })
    pages.push({ ...r, page, context })
  }
  // the agent's session starts before the minute: its first beat is the change from "no one" to "someone"
  event(m, { type: 'session.start', agent: 'claude-code', account: 'fixa', kind: 'interactive', parent: null, cwd: '/home/fix/claim', branch: 'claude/t-claim-live', title: 'still while read', model: 'claude-opus-5-5' })
  await sleep(4000)   // the first passes, the README and every lazy part drawn
  for (const p of pages) {
    const y = await p.page.evaluate(READERS.find((r) => r.name === p.name).place)
    await p.page.evaluate((top) => window.scrollTo(0, Math.max(0, top)), y)
  }
  await sleep(1500)
  if (SHOTS) { mkdirSync(SHOTS, { recursive: true }); for (const p of pages) await p.page.screenshot({ path: join(SHOTS, `still-${p.name.replace(/\W+/g, '-').toLowerCase()}-0.png`) }) }
  const inView = []
  for (const p of pages) inView.push(await p.page.evaluate(startWatch, HEAD))
  console.log(`readers in place: ${pages.map((p, i) => `${p.name} (y ${''}${inView[i]} marks in view)`).join(', ')}; ${DURATION_MS / 1000} s of live data now`)

  const t0 = Date.now()
  let n = 0, said = { points: 0, beats: 0, claims: 0, rules: 0 }
  const work = []
  while (Date.now() - t0 < DURATION_MS) {
    const s = Math.floor((Date.now() - t0) / 1000)
    appendFileSync(m.series, point('sppm', 600 + n)); said.points++
    if (n % 3 === 0) { appendFileSync(m.series, point('success_rate', 0.80 + (n % 7) / 100)); said.points++ }
    if (s % 5 < 2) { event(m, { type: 'beat', t0: iso(new Date(Date.now() - 2000)), t1: iso(), n: 3 }); said.beats++ }
    if (n % 5 === 0) { work.push(verb(m, ['claim', TRACK, 'note', `live note ${n}: still while read`])); said.claims++ }
    if (n % 10 === 5) { work.push(verb(m, ['remember', TRACK, 'convention', `Live rule ${n}: nothing above the reader moves`])); said.rules++ }
    n++
    await sleep(2000)
  }
  const verbs = await Promise.all(work)
  const refused = verbs.filter((v) => v.code !== 0)
  await sleep(3000)   // the last pass lands
  const results = []
  for (const p of pages) results.push({ name: p.name, ...(await p.page.evaluate(endWatch)) })
  if (SHOTS) for (const p of pages) await p.page.screenshot({ path: join(SHOTS, `still-${p.name.replace(/\W+/g, '-').toLowerCase()}-1.png`) })
  console.log(`said: ${JSON.stringify(said)}${refused.length ? `; ${refused.length} verbs refused: ${refused[0].out.trim().split('\n').pop()}` : ''}`)
  for (const r of results) { const { why, ...rest } = r; console.log(`MEASURED ${JSON.stringify(rest)}`); for (const w of why) console.log(`  moved at ${w}`) }
  check(refused.length === 0, `every claim and rule was spooled (${verbs.length})`)
  for (const r of results) {
    check(r.inView >= 3 && r.frames > DURATION_MS / 1000 * 5, `${r.name}: ${r.inView} marks on screen, watched over ${r.frames} frames`)
    check(r.heads >= 10, `${r.name}: the live updates reached the pixels (the headline showed ${r.heads} values)`)
    check(r.cls === 0, `${r.name}: no layout shift (CLS ${r.cls}, ${r.shifts} shifts${r.shifts ? ': ' + r.sources.join(' | ') : ''})`)
    check(r.moved <= 0.5, `${r.name}: nothing on screen moved but for a new row landing above it (${r.moved <= 0.5 ? `at most ${r.moved} px` : r.worst}${r.pushed ? `; pushed by new rows on screen: up to ${r.pushed} px` : ''})`)
  }
  check(errors.length === 0, `no page errors${errors.length ? ': ' + errors.slice(0, 3).join(' | ') : ''}`)
  for (const p of pages) await p.context.close()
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
