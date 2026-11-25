// Box discovery (PEP 0032), on the LIVE page: a ticking `vt serve` on a throwaway machine (a HOME, its host.json, a
// VT_HOME whose config.toml names copies of the fixture spaces, no adapter, no [boxes]: the default root ~/*), with one
// box listed (`vt add`) and one already on disk, unlisted, before vt serve starts. Then, measured in the page:
//   1. Home says "1 box found on this machine, not in the tree: ~/old_agent · Add all", and the sidebar does not list it
//      (a box already there at vt serve's first look is offered, never listed unasked);
//   2. a box made with `blackbox new` while vt serve runs (never `vt add`) is a sidebar row within DISCOVER_EVERY_S + a
//      few seconds, at the top level (its left edge is the listed box's);
//   3. Home's Add all lists the offered box: its row appears, the line goes;
//   4. the tree file holds the three at the top level, and no `removed`.
//
//   node tests/browser/box_discovery.mjs                               the checks (~40 s)
//   VT_PLAYWRIGHT=<…/playwright/index.mjs> / VT_PORT=4801 / VT_SHOTS=<dir>
//
// It starts the server itself and stops it by its pid; nothing outside a temporary folder is written, and that folder
// is removed when every check passes. A missing Playwright is a SKIP (exit 0, said loudly).

import { spawn, spawnSync } from 'node:child_process'
import { cpSync, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { createServer } from 'node:net'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const NAME = 'box_discovery'
const HERE = fileURLToPath(new URL('../..', import.meta.url))
const REPO = process.env.VT_REPO || HERE
const HOST = 'b55e9683-7854-4121-a56a-9bae7c3ab1da'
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
async function until(fn, ms, every = 250) {
  const end = Date.now() + ms
  while (Date.now() < end) { const v = await fn(); if (v) return v; await sleep(every) }
  return null
}

const tmp = mkdtempSync(join(process.env.TMPDIR || tmpdir(), 'vt-discovery-'))

// ------------------------------------------------------------------ the throwaway machine (still_while_read.mjs's)
function machine() {
  const home = join(tmp, 'machine'), vtHome = join(home, '.vibetracks')
  for (const d of [join(home, '.folder-sync'), vtHome, join(tmp, 'tmp')]) mkdirSync(d, { recursive: true })
  writeFileSync(join(home, '.folder-sync/host.json'), JSON.stringify({ schema: 'folder-sync-host/1', id: HOST, name: 'ws', created_at: '2026-10-01T00:00:00Z' }))
  writeFileSync(join(home, '.gitconfig'), '[user]\n\tname = Box Person\n\temail = owner@example.com\n[init]\n\tdefaultBranch = main\n')
  const spaces = {}
  for (const name of ['home', 'work']) { spaces[name] = join(tmp, 'vt', name); cpSync(join(HERE, 'fixtures/spaces', name), spaces[name], { recursive: true }) }
  // WHY adapters = ["none"]: a real adapter would read this machine's real agent logs. WHY no [boxes]: the default root
  // (~/*, this HOME) is what is measured
  writeFileSync(join(vtHome, 'config.toml'), 'person = "owner@example.com"\nhome = "home"\n'
    + Object.entries(spaces).map(([n, p]) => `\n[spaces.${n}]\npath = ${JSON.stringify(p)}\nwriter = "${HOST}"\n`).join('') + '\n[ingest]\nadapters = ["none"]\n')
  const env = { HOME: home, USERPROFILE: home, VT_HOME: vtHome, TMPDIR: join(tmp, 'tmp'), PYTHONPATH: REPO, PYTHONDONTWRITEBYTECODE: '1',
    GIT_CONFIG_NOSYSTEM: '1', CLAUDECODE: '', CLAUDE_CODE_SESSION_ID: '', CLAUDE_SESSION_ID: '', CODEX_SESSION_ID: '' }
  return { home, vtHome, env }
}
/** `blackbox new <folder> --name <title>`, the starter vt new uses (PEP 0026), run outside Vibe Tracks' tree. */
function blackboxNew(m, slug, title) {
  const code = 'import subprocess, sys\nfrom vibetracks.core import boxes\nrun = boxes.starter()\n'
    + 'sys.exit(subprocess.run([*run["argv"], "new", sys.argv[1], "--name", sys.argv[2]], cwd=sys.argv[3]).returncode)'
  const out = spawnSync('python3', ['-c', code, join(m.home, slug), title, m.home], { env: { ...process.env, ...m.env }, encoding: 'utf-8' })
  if (out.status !== 0) throw new Error(`blackbox new ${slug}: ${out.stderr || out.stdout}`)
}
function vt(m, args) {
  const out = spawnSync('python3', ['-m', 'vibetracks', ...args], { cwd: tmp, env: { ...process.env, ...m.env }, encoding: 'utf-8' })
  if (out.status !== 0) throw new Error(`vt ${args.join(' ')}: ${out.stderr || out.stdout}`)
  return out.stdout
}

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

/** The sidebar rows whose text is one of `titles`: each one's title and its row's box (the left edge is its depth). */
const rows = (page, titles) => page.evaluate((want) => {
  const list = document.querySelector('.side-list')
  if (!list) return []
  const out = []
  for (const el of list.querySelectorAll('*')) {
    const text = (el.childNodes.length === 1 && el.firstChild.nodeType === 3) ? el.textContent.trim() : null
    if (!text || !want.includes(text)) continue
    const r = el.getBoundingClientRect()
    if (r.width > 0 && r.height > 0) out.push({ title: text, x: Math.round(r.left), y: Math.round(r.top) })
  }
  return out.sort((a, b) => a.y - b.y)
}, titles)
const foundLine = (page) => page.evaluate(() => {
  const el = document.querySelector('[data-testid="vt-home-found"]')
  if (!el) return null
  const r = el.getBoundingClientRect()
  return { text: el.textContent.trim(), visible: r.width > 0 && r.height > 0 && r.top < innerHeight }
})

const m = machine()
let child = null, browser = null
try {
  blackboxNew(m, 'p_agent', 'P Agent')
  vt(m, ['add', join(m.home, 'p_agent')])
  blackboxNew(m, 'old_agent', 'Old Agent')                 // on disk, unlisted, before vt serve's first look
  const port = await pickPort()
  child = await serve(m, port)
  browser = await chromium.launch({ headless: true })
  const page = await browser.newPage({ viewport: VIEW })
  const errors = []
  page.on('pageerror', (e) => errors.push(String(e)))
  await page.goto(`http://127.0.0.1:${port}/#/`)
  const titles = ['P Agent', 'Old Agent', 'SPPM Agent']

  // 1. the box already there is offered on Home, not listed
  const line = await until(() => foundLine(page), 30000)
  check(!!line && line.visible && /1 box found on this machine, not in the tree: ~\/old_agent/.test(line.text) && /Add all/.test(line.text),
    `Home offers the box already there: ${line ? JSON.stringify(line.text) : 'no line'}`)
  await until(async () => (await rows(page, titles)).length, 10000)
  check(!(await rows(page, titles)).some((r) => r.title === 'Old Agent'), 'the sidebar does not list it unasked')
  if (SHOTS) { mkdirSync(SHOTS, { recursive: true }); await page.screenshot({ path: join(SHOTS, '1-offered-on-home.png') }) }

  // 2. a box made with `blackbox new` while vt serve runs is a sidebar row by itself, at the top level
  const made = Date.now()
  blackboxNew(m, 'sppm_agent', 'SPPM Agent')
  const shown = await until(async () => (await rows(page, titles)).find((r) => r.title === 'SPPM Agent'), 45000, 200)
  const took = (Date.now() - made) / 1000
  const p = (await rows(page, titles)).find((r) => r.title === 'P Agent')
  check(!!shown, `the new box is a sidebar row without vt add, ${took.toFixed(1)} s after blackbox new`)
  check(!!shown && !!p && shown.x === p.x, `at the top level (left edge ${shown && shown.x} px, P Agent's ${p && p.x} px)`)
  if (SHOTS) await page.screenshot({ path: join(SHOTS, '2-new-box-listed-by-itself.png') })

  // 3. Add all lists the offered box
  await page.click('[data-testid="vt-home-found-add"]')
  const added = await until(async () => (await rows(page, titles)).find((r) => r.title === 'Old Agent'), 10000)
  check(!!added, 'Add all: the offered box is a sidebar row')
  const gone = await until(async () => !(await foundLine(page)), 5000)
  check(gone === true, "and Home's line is gone")
  if (SHOTS) await page.screenshot({ path: join(SHOTS, '3-after-add-all.png') })

  // 4. the tree file
  const tree = JSON.parse(readFileSync(join(m.vtHome, 'tree.json'), 'utf-8'))
  check(JSON.stringify(tree.tracks.map((t) => [t.id, t.parent || null])) === JSON.stringify([['p_agent', null], ['sppm_agent', null], ['old_agent', null]]),
    `tree.json: ${JSON.stringify(tree.tracks.map((t) => t.id))}, all at the top level`)
  check(!('removed' in tree), 'no removed list until a remove')
  check(!errors.length, `no page errors${errors.length ? ': ' + errors.join(' | ') : ''}`)
} catch (e) {
  check(false, `${NAME} did not finish: ${e.stack || e}`)
  if (child) console.log(child.log().slice(-2000))
} finally {
  if (browser) await browser.close()
  if (child) await stop(child)
  // kept when a check failed, to look at; WHY the retries: a box-site build vt serve started may still be writing its
  // last file into the machine's cache as the server stops (ENOTEMPTY, seen 2026-11-25)
  if (!failures) rmSync(tmp, { recursive: true, force: true, maxRetries: 10, retryDelay: 200 })
}
console.log(failures ? `FAIL ${NAME}: ${failures} check(s) failed (the machine is kept: ${tmp})` : `ok ${NAME}`)
process.exit(failures ? 1 : 0)
