// One view per pick, measured on the real page (PEP 0011 §10.4, P8: "there is one view per pick, so the switchers are
// removed"; docs/VIEWS.md: Zach picked the V1 sidebar, Oct 16, and the V2 side panel, Oct 20).
//
//   node tests/browser/one_view_per_pick.mjs            (from anywhere; VT_PORT=4815 by default; VT_SHOTS=<dir> for shots)
//
// It starts `python3 -m vibetracks.views serve` over the owner fixture bundle (fixtures/expected/bundle) and stops it by
// its pid. In a browser that last ran the cut prototypes (their localStorage keys set to V2 sidebar, V1 panel, V3 pill),
// every claim is MEASURED with getBoundingClientRect, never DOM presence alone:
//   - no switch on the page: no box for the sidebar's or the panel's Prototype drop-down, the pill, or a v2 header/v3 shelf;
//   - the sidebar is V1, one tree: each top-level track a level-1 row, its sub-tracks one level deeper (PEP 0011 §14);
//   - Ctrl+J opens the V2 side panel: docked at the right edge, full height, 420 px, Results and Output as its two tabs,
//     the Background tasks card below them, and the main area beside it, never under it; Ctrl+J closes it.
// Synthetic data only. A missing Playwright is a SKIP (exit 0, said loudly), never a pass.

import { spawn } from 'node:child_process'
import { existsSync, mkdirSync, mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const NAME = 'one_view_per_pick'
const REPO = fileURLToPath(new URL('../..', import.meta.url))
const PORT = Number(process.env.VT_PORT || 4815)
const HOST = 'b55e9683-7854-4121-a56a-9bae7c3ab1da'
const PLAYWRIGHT = process.env.VT_PLAYWRIGHT || join(REPO, 'storybook/node_modules/playwright/index.mjs')
if (!existsSync(PLAYWRIGHT)) { console.log(`SKIP ${NAME}: no Playwright at ${PLAYWRIGHT} (set VT_PLAYWRIGHT)`); process.exit(0) }
const { chromium } = await import(pathToFileURL(PLAYWRIGHT).href)

let failures = 0
const check = (ok, message) => { console.log(`${ok ? 'ok  ' : 'FAIL'} ${message}`); if (!ok) failures++ }
const SHOTS = process.env.VT_SHOTS || null
const shot = async (page, name) => { if (SHOTS) { mkdirSync(SHOTS, { recursive: true }); await page.screenshot({ path: join(SHOTS, `${name}.png`) }) } }

const tmp = mkdtempSync(join(tmpdir(), 'vt-picks-'))
const OWNER = join(REPO, 'fixtures/expected/bundle')
const SPACES = { home: join(REPO, 'fixtures/spaces/home'), work: join(REPO, 'fixtures/spaces/work') }

async function serve() {
  // the port must be free: an answer from a server this script did not start would be measured instead of ours
  try { await fetch(`http://127.0.0.1:${PORT}/health`); throw new Error(`port ${PORT} already answers: someone else's server (set VT_PORT)`) } catch (e) { if (/already answers/.test(e.message)) throw e }
  const args = ['-m', 'vibetracks.views', 'serve', '--port', String(PORT), '--bundle', OWNER, '--space', `home=${SPACES.home}`,
    '--space', `work=${SPACES.work}`, '--person', 'owner@example.com', '--host-id', HOST, '--spool', join(tmp, 'spool')]
  const child = spawn('python3', args, { cwd: tmp, stdio: ['ignore', 'pipe', 'pipe'],
    env: { ...process.env, PYTHONPATH: REPO, PYTHONDONTWRITEBYTECODE: '1', VT_HOME: join(tmp, 'vthome'), VIBETRACKS_SPEC_HOME: join(tmp, 'spec') } })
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

/** Every element matching `selector` with a box on the page (a width and a height), with its rect. */
const boxes = (page, selector) => page.evaluate((sel) => [...document.querySelectorAll(sel)].map((el) => {
  const r = el.getBoundingClientRect(), cs = getComputedStyle(el)
  return { w: r.width, h: r.height, x: r.x, y: r.y, right: r.right, bottom: r.bottom,
    visible: r.width > 0 && r.height > 0 && cs.visibility !== 'hidden' && cs.display !== 'none' }
}).filter((b) => b.visible), selector)

let browser, server
try {
  server = await serve()
  browser = await chromium.launch({ headless: true })
  const context = await browser.newContext({ viewport: { width: 1400, height: 900 } })
  const errors = []
  const page = await context.newPage()
  page.on('pageerror', (e) => errors.push(e.message))
  // a browser that last ran the prototypes: the cut variants' keys, as the old switches saved them
  await context.addInitScript(() => {
    try {
      if (!sessionStorage.getItem('vt-seeded')) {
        localStorage.setItem('vt-home-sidebar-variant', 'v2')
        localStorage.setItem('vt-panel', JSON.stringify({ open: false, tab: 'processes', h: 280, w: 420, variant: 'pill', pillUsed: true }))
        sessionStorage.setItem('vt-seeded', '1')
      }
    } catch (e) { /* storage blocked: the check below still measures the page */ }
  })
  await page.goto(`http://127.0.0.1:${PORT}/?sidebar=v3`, { waitUntil: 'load' })
  await page.waitForSelector('#vt-home[data-ready="1"]', { timeout: 15000 })
  await page.waitForTimeout(500)
  await shot(page, '1-home')

  const switches = await boxes(page, '.vt-variant, .vt-proto, [data-testid="vt-side-variant"], [data-testid="vt-side-variant-select"], '
    + '[data-testid="vt-panel-variant-select"], [data-testid="vt-proto"], [data-testid="vt-panel-pill"], .vpn-pill')
  check(switches.length === 0, `no prototype switch or pill has a box, with ?sidebar=v3 and the old keys set (${switches.length} boxes)`)
  const cut = await boxes(page, '[data-testid="vt-side-shelf"], .shelf-sec, .sgh, .sgh-row')
  check(cut.length === 0, `no V2 section header or V3 shelf has a box (${cut.length})`)

  // V1, one tree (PEP 0011 §14): a top-level track is a level-1 track row, its sub-tracks one level deeper
  const tree = await page.evaluate(() => {
    const side = document.querySelector('[data-testid="vt-home-sidebar"]')
    const tracks = [...side.querySelectorAll('[data-testid="vt-side-track"]')]
    const tops = tracks.filter((t) => !t.dataset.parent)
    return { tops: tops.map((p) => ({ role: p.getAttribute('role'), level: p.getAttribute('aria-level'), h: p.getBoundingClientRect().height })),
      levels: tracks.filter((t) => t.dataset.parent).map((t) => +t.getAttribute('aria-level')), variant: side.dataset.variant || null,
      trees: side.querySelectorAll('[role="tree"]').length, old: side.querySelectorAll('[data-testid="vt-side-project"], [data-testid="vt-side-nothing"]').length }
  })
  check(tree.tops.length > 0 && tree.tops.every((p) => p.role === 'treeitem' && p.level === '1' && p.h > 0),
    `every top-level track is a level-1 tree row with a box (${tree.tops.length} top-level tracks)`)
  check(tree.levels.length > 0 && Math.min(...tree.levels) === 2, `sub-tracks sit one level under their parent (levels ${[...new Set(tree.levels)].sort().join(', ')})`)
  check(tree.trees === 1 && tree.old === 0, `one tree, no project row and no "No sub-tracks" line (${tree.trees} trees, ${tree.old} old rows)`)
  check(tree.variant === null, `the sidebar carries no variant attribute (${tree.variant})`)

  // V2: Ctrl+J opens the side panel docked right, full height, the main area beside it
  await page.keyboard.press('Control+j')
  await page.waitForTimeout(900)
  await shot(page, '2-panel')
  const view = await page.evaluate(() => ({ w: innerWidth, h: innerHeight }))
  const [panel] = await boxes(page, 'vt-panel')
  check(!!panel && Math.abs(panel.right - view.w) < 1 && Math.abs(panel.y) < 1 && Math.abs(panel.bottom - view.h) < 1,
    `the panel is docked at the right edge, full height (${panel ? `${Math.round(panel.x)},${Math.round(panel.y)} ${Math.round(panel.w)}×${Math.round(panel.h)}` : 'no box'})`)
  check(!!panel && Math.round(panel.w) === 420, `the panel is 420 px wide (${panel ? Math.round(panel.w) : '-'})`)
  const tabs = await page.evaluate(() => [...document.querySelectorAll('vt-panel .vpn-tab')].filter((t) => t.getBoundingClientRect().width > 0).map((t) => t.dataset.tab))
  check(JSON.stringify(tabs) === '["results","output"]', `its tabs are Results and Output (${tabs.join(', ')})`)
  const [card] = await boxes(page, 'vt-panel [data-pane="processes"]')
  // the tab in front: a saved 'processes' tab (V1's) now opens Output, where V2 lists a process's log
  const [front] = await boxes(page, 'vt-panel [data-pane="results"]:not([hidden]), vt-panel [data-pane="output"]:not([hidden])')
  check(!!card && !!front && card.y >= front.bottom - 0.5 && card.h > 20, `the Background tasks card sits below the tab in front (${card ? Math.round(card.y) : '-'} >= ${front ? Math.round(front.bottom) : '-'})`)
  const [main] = await boxes(page, '#vt-home > .main, #vt-home main.main')
  check(!!main && !!panel && main.right <= panel.x + 0.5, `the main area ends where the panel begins (${main ? Math.round(main.right) : '-'} <= ${panel ? Math.round(panel.x) : '-'})`)
  const saved = await page.evaluate(() => JSON.parse(localStorage.getItem('vt-panel') || '{}'))
  check(!('variant' in saved) && !('h' in saved) && !('pillUsed' in saved), `the cut prototypes' keys are dropped from what the panel saves (${Object.keys(saved).join(', ')})`)
  await page.keyboard.press('Control+j')
  await page.waitForTimeout(400)
  check((await boxes(page, 'vt-panel')).length === 0, 'Ctrl+J closes it again')
  check(errors.length === 0, `no page errors${errors.length ? ': ' + errors.join(' | ') : ''}`)
} finally {
  if (browser) await browser.close()
  if (server) await stop(server)
  rmSync(tmp, { recursive: true, force: true })
}
console.log(failures ? `${NAME}: FAIL (${failures})` : `${NAME}: PASS`)
process.exit(failures ? 1 : 0)
