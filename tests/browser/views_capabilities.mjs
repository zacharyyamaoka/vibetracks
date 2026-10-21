// Capabilities hide controls, measured (PEP 0011 §6; docs/VIEWS.md, "a control with no capability is absent, not greyed").
//
//   node tests/browser/views_capabilities.mjs            (from anywhere; VT_PORT=4815 by default)
//
// It starts `python3 -m vibetracks.views serve` itself, twice on one port, one after the other: over the owner fixture
// bundle (fixtures/expected/bundle: every capability on), then over a share bundle made from it here (audience share,
// capabilities {}, refs rewritten to evidence/ copies, as an export carries them). Each control is MEASURED with
// getBoundingClientRect (a box with a width and a height on the page, never DOM presence alone):
//   Stop (the panel's, on a running process), Processes (the panel itself), rename (the row menu's Rename and the
//   title's double-click), Accept (a proposal), claude:// links (the adapter's open[]), Answer (Review), New project.
// The owner bundle must show every one of them (so the check can fail), the share bundle none, and the share page must
// still render its tracks and the README from evidence/. A running process is faked with a `sleep` this script starts
// and stops by its pid; every server it starts is stopped by its pid. Nothing outside a temporary folder is written.
// A missing Playwright or browser is a SKIP (exit 0, said loudly), never a pass.

import { spawn } from 'node:child_process'
import { cpSync, existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const NAME = 'views_capabilities'
const REPO = fileURLToPath(new URL('../..', import.meta.url))
const PORT = Number(process.env.VT_PORT || 4815)
const HOST = 'b55e9683-7854-4121-a56a-9bae7c3ab1da'
const PLAYWRIGHT = process.env.VT_PLAYWRIGHT || join(REPO, 'storybook/node_modules/playwright/index.mjs')
if (!existsSync(PLAYWRIGHT)) { console.log(`SKIP ${NAME}: no Playwright at ${PLAYWRIGHT} (set VT_PLAYWRIGHT)`); process.exit(0) }
const { chromium } = await import(pathToFileURL(PLAYWRIGHT).href)

let failures = 0
const check = (ok, message) => { console.log(`${ok ? 'ok  ' : 'FAIL'} ${message}`); if (!ok) failures++ }

// ------------------------------------------------------------------ the two bundles
const tmp = mkdtempSync(join(tmpdir(), 'vt-caps-'))
const OWNER = join(REPO, 'fixtures/expected/bundle')
const SPACES = { home: join(REPO, 'fixtures/spaces/home'), work: join(REPO, 'fixtures/spaces/work') }
/** A share bundle as an export carries it: audience share, no capabilities, no machine names, every f/ ref an
 *  evidence/ copy. (Lane G's `vt export` writes the real one, with its allowlist; this is only the page's input.) */
function shareBundle() {
  const out = join(tmp, 'share')
  cpSync(OWNER, out, { recursive: true })
  const bundle = JSON.parse(readFileSync(join(out, 'bundle.json'), 'utf8'))
  bundle.audience = { kind: 'share', share: 'public', public: true }
  bundle.capabilities = {}
  bundle.as_of = (bundle.as_of || []).map((x) => ({ as_of: x.as_of }))
  writeFileSync(join(out, 'bundle.json'), JSON.stringify(bundle, null, 1))
  for (const name of readdirSync(join(out, 'tracks'))) {
    const path = join(out, 'tracks', name)
    const text = readFileSync(path, 'utf8').replace(/"f\/([a-z0-9-]+)\/(self|[0-9a-f-]{36})\/([^"]+)"/g, (whole, space, host, rest) => {
      const from = host === 'self' ? join(SPACES[space], rest) : join(SPACES[space], 'hosts', host, rest)
      const to = join(out, 'evidence', space, rest)
      if (existsSync(from)) { mkdirSync(dirname(to), { recursive: true }); cpSync(from, to) }
      return `"evidence/${space}/${rest}"`
    })
    writeFileSync(path, text)
  }
  return out
}

// ------------------------------------------------------------------ a running process for Stop
const specHome = join(tmp, 'spec')
mkdirSync(join(specHome, '_processes'), { recursive: true })
// WHY "vibetracks" in its command line: the registry reads a running record's pid as alive only when that process is
// one of ours (a reused pid is not), vibetracks/spec/registry.py alive()
const sleeper = spawn('python3', ['-c', 'import time; time.sleep(600)', 'vibetracks-capabilities-check'], { stdio: 'ignore' })
const started = new Date().toISOString()
writeFileSync(join(specHome, '_processes', 'spec-caps-check-1.json'), JSON.stringify({
  schema: 'vt-process/1', id: 'spec-caps-check-1', kind: 'spec-run', label: 'Busy fixture · unit · headless', track: 't-busy',
  state: 'running', started_at: started, ended_at: null, pid: sleeper.pid, log_url: null, results_url: null,
  cancel: { route: 'spec-run', body: { track: 't-busy', action: 'cancel', process: 'spec-caps-check-1' } },
}))

// ------------------------------------------------------------------ vt serve, started and stopped by pid
async function serve(bundle, audience) {
  // the port must be free: an answer from a server this script did not start would be measured instead of ours
  try { await fetch(`http://127.0.0.1:${PORT}/health`); throw new Error(`port ${PORT} already answers: someone else's server (set VT_PORT)`) } catch (e) { if (/already answers/.test(e.message)) throw e }
  const args = ['-m', 'vibetracks.views', 'serve', '--port', String(PORT), '--bundle', bundle, '--space', `home=${SPACES.home}`,
    '--space', `work=${SPACES.work}`, '--person', 'owner@example.com', '--host-id', HOST, '--spool', join(tmp, 'spool')]
  const child = spawn('python3', args, { cwd: tmp, stdio: ['ignore', 'pipe', 'pipe'],
    env: { ...process.env, PYTHONPATH: REPO, PYTHONDONTWRITEBYTECODE: '1', VT_HOME: join(tmp, 'vthome'), VIBETRACKS_SPEC_HOME: specHome } })
  let log = ''
  child.stdout.on('data', (b) => { log += b })
  child.stderr.on('data', (b) => { log += b })
  for (let i = 0; i < 100; i++) {
    if (child.exitCode != null) throw new Error(`vt serve exited: ${log}`)
    try {
      const r = await fetch(`http://127.0.0.1:${PORT}/health`)
      if (r.ok && (await r.json()).audience === audience && child.exitCode == null) return child
    } catch (e) { /* not up yet */ }
    await new Promise((r) => setTimeout(r, 100))
  }
  child.kill('SIGTERM')
  throw new Error(`vt serve did not answer on ${PORT}: ${log}`)
}
const stop = (child) => new Promise((resolve) => { if (child.exitCode != null) return resolve(); child.once('exit', resolve); child.kill('SIGTERM') })

/** Every element matching `selector` that has a box on the page (a width and a height), with its rect. */
const boxes = (page, selector) => page.evaluate((sel) => [...document.querySelectorAll(sel)].map((el) => {
  const r = el.getBoundingClientRect(), cs = getComputedStyle(el)
  // WHY the closed-details test: Chromium lays out a closed <details>' content (content-visibility: hidden) and reports
  // its boxes, though none of it is painted
  return { w: r.width, h: r.height, x: r.x, y: r.y, visible: r.width > 0 && r.height > 0 && cs.visibility !== 'hidden' && cs.display !== 'none' && !el.closest('details:not([open])') }
}).filter((b) => b.visible), selector)

// VT_SHOTS=<dir>: also a screenshot of each measured state (evidence for a report; synthetic data only)
const SHOTS = process.env.VT_SHOTS || null
const shot = async (page, label, name) => { if (SHOTS) { mkdirSync(SHOTS, { recursive: true }); await page.screenshot({ path: join(SHOTS, `${label}-${name}.png`) }) } }

async function measure(page, label) {
  const base = `http://127.0.0.1:${PORT}/`
  const go = async (hash) => { await page.evaluate((h) => { location.hash = h }, hash); await page.waitForTimeout(900) }
  await page.goto(base, { waitUntil: 'load' })
  await page.waitForSelector('#vt-home[data-ready="1"]', { timeout: 15000 })
  const out = {}
  out.tracks = (await boxes(page, '[data-testid="vt-home-track"]')).length
  out.newProject = await boxes(page, '[data-testid="vt-side-newproject"]')
  await shot(page, label, '1-home')
  // the panel (Processes and Stop): opened the way a person does (Ctrl+J), if it is on the page at all
  await page.keyboard.press('Control+j')
  await page.waitForTimeout(1500)
  out.panel = await boxes(page, 'vt-panel[data-open="1"], vt-panel .vpn-box')
  out.stop = await boxes(page, '[data-testid="vt-panel-stop"]')
  await shot(page, label, '2-panel')
  await page.keyboard.press('Escape')
  // rename: the row menu's Rename (hover the row, click its ···), and the title's double-click affordance
  const row = page.locator('[data-testid="vt-side-track"][data-track-id="t-busy"]')
  await row.hover()
  await row.locator('[data-testid="vt-side-more"]').click()
  await page.waitForTimeout(300)
  out.renameMenu = await boxes(page, '[data-testid="vt-rowmenu-rename"]')
  await shot(page, label, '3-rowmenu')
  await page.keyboard.press('Escape')
  await go('#/track/t-needs')
  out.renameTitle = await boxes(page, 'main h1[data-rename]')
  out.accept = await boxes(page, '[data-testid="vt-proposal-accept"], [data-testid="vt-proposal-reject"]')
  out.proposal = await boxes(page, '[data-testid="vt-proposal"]')
  await shot(page, label, '4-proposal')
  await go('#/track/t-openask?tab=agents')
  out.claudeLinks = await boxes(page, 'a[href^="claude://"]')
  out.agentRows = (await boxes(page, '[data-testid="vt-track-agent"]')).length
  await shot(page, label, '5-agents')
  // Review is Inbox -> Zen (docs/VIEWS.md): the decisions are rows of the unfolded inbox; the answer controls are Zen's
  await go('#/review?open=all')
  out.reviewItems = (await boxes(page, '[data-testid="vt-review-row"]')).length
  await shot(page, label, '6-review')
  await go('#/review?zen=1')
  out.answer = await boxes(page, '[data-testid="vt-review-answer"], [data-testid="vt-review-answer-other"], [data-testid="vt-review-dismiss"]')
  out.zen = (await boxes(page, '[data-testid="vt-review-item"]')).length
  await shot(page, label, '6b-zen')
  await go('#/track/t-claim?tab=overview')
  await page.waitForSelector('[data-testid="vt-readme"][data-state="ready"], [data-testid="vt-readme"][data-state="error"]', { timeout: 8000 }).catch(() => null)
  await shot(page, label, '7-track')
  out.readme = await page.evaluate(() => (document.querySelector('[data-testid="vt-readme"]') || {}).dataset || null)
  out.readmeState = out.readme ? out.readme.state : null
  console.log(`-- ${label}: ${JSON.stringify(Object.fromEntries(Object.entries(out).map(([k, v]) => [k, Array.isArray(v) ? v.length : v])))}`)
  return out
}

let browser, server
try {
  browser = await chromium.launch({ headless: true })
  const context = await browser.newContext({ viewport: { width: 1400, height: 900 } })
  const errors = []
  const page = await context.newPage()
  page.on('pageerror', (e) => errors.push(e.message))
  server = await serve(OWNER, 'owner')
  const owner = await measure(page, 'owner bundle')
  await stop(server)
  server = await serve(shareBundle(), 'share')
  const share = await measure(page, 'share bundle')
  await stop(server)
  server = null

  const has = (list) => Array.isArray(list) && list.length > 0 && list.every((b) => b.w > 0 && b.h > 0)
  for (const [key, what] of [['newProject', 'New project'], ['panel', 'the panel (Processes)'], ['stop', 'Stop'], ['renameMenu', 'Rename in the row menu'],
    ['renameTitle', 'the title\'s rename'], ['accept', 'Accept / Reject'], ['claudeLinks', 'claude:// links'], ['answer', 'Answer']]) {
    check(has(owner[key]), `owner bundle: ${what} has a box (${(owner[key] || []).map((b) => `${Math.round(b.w)}×${Math.round(b.h)}`).join(', ') || 'none'})`)
    check(Array.isArray(share[key]) && share[key].length === 0, `share bundle: ${what} is absent (${(share[key] || []).length} boxes)`)
  }
  check(owner.tracks > 0 && share.tracks === owner.tracks, `both pages render every track (${owner.tracks}, ${share.tracks})`)
  check(owner.proposal.length > 0 && share.proposal.length === owner.proposal.length, `the share page still shows the proposals its bundle carries (${share.proposal.length}), without their controls`)
  check(share.agentRows > 0, `the share page still lists the sessions (${share.agentRows}), without their links`)
  check(share.reviewItems > 0 && share.reviewItems === owner.reviewItems, `the share page still lists the needs (${share.reviewItems})`)
  check(owner.zen === 1 && share.zen === 1, `Zen shows one decision on both pages (${owner.zen}, ${share.zen}), answerable on the owner's only`)
  check(owner.readmeState === 'ready' && share.readmeState === 'ready', `the README renders from f/ (owner: ${owner.readmeState}) and from evidence/ (share: ${share.readmeState})`)
  check(errors.length === 0, `no page errors${errors.length ? ': ' + errors.join(' | ') : ''}`)
} finally {
  if (server) await stop(server)
  if (browser) await browser.close()
  sleeper.kill('SIGTERM')
  rmSync(tmp, { recursive: true, force: true })
}
console.log(failures ? `${NAME}: FAIL (${failures})` : `${NAME}: PASS`)
process.exit(failures ? 1 : 0)
