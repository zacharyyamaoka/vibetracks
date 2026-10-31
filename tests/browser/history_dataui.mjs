// The History tab on data-ui (docs/peps/0022), measured in the drawn page.
//
//   node tests/browser/history_dataui.mjs                       (from the repo root; VT_PORT=4817 by default)
//
// It runs tools/demo_history.py in a temp folder: a scratch machine (this checkout's own docs/peps through [repos],
// two `vt remember` lines that build on them), then its `vt serve --no-tick` from THIS checkout; it records the pid. The expected rows and edges are read from the bundle's track file here, never from
// static/history.js. In light and dark at 1400 px:
//   1. the track page has a History tab (an entry under More), and it opens the tab's <data-views>; the old
//      ?tab=decisions address opens it too and is rewritten to ?tab=history;
//   2. Newest first: the table's first row is the newest row by the bundle (date, then ref, descending), and the
//      status line counts every row;
//   3. Tree (React Flow) and Map (data-ui's Mermaid engine, layout.engine: mermaid) each draw exactly one node per row
//      and one edge per dependency the bundle declares between two rows (counted in the canvas or the SVG, each node a
//      visible box), never wrapper presence;
//   4. a click on a node, in Tree and in Map, opens data-ui's peek on that record (its title in the peek's header);
//   5. no page error.
// VT_SHOTS=<dir> saves a screenshot of each state. A missing Playwright is a SKIP (exit 0), never a pass.

import { spawn } from 'node:child_process'
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const NAME = 'history_dataui'
const REPO = fileURLToPath(new URL('../..', import.meta.url))
const PORT = Number(process.env.VT_PORT || 4817)
const PLAYWRIGHT = process.env.VT_PLAYWRIGHT || join(REPO, 'storybook/node_modules/playwright/index.mjs')
if (!existsSync(PLAYWRIGHT)) { console.log(`SKIP ${NAME}: no Playwright at ${PLAYWRIGHT} (npm --prefix storybook ci)`); process.exit(0) }
const { chromium } = await import(pathToFileURL(PLAYWRIGHT).href)
const SHOTS = process.env.VT_SHOTS || null
const TRACK = 'vibetracks'
const MEMORY = ['decision', 'dead_end', 'gotcha', 'convention']

let failures = 0, passes = 0
const check = (ok, message) => { if (ok) passes++; else failures++; if (!ok || process.env.VT_VERBOSE) console.log(`${ok ? 'ok  ' : 'FAIL'} ${message}`) }

const scratch = mkdtempSync(join(tmpdir(), 'vt-history-'))

/** What the page must show, from the bundle's track file: its rows (records, memory kinds, reports) and its edges. */
function expected() {
  const file = JSON.parse(readFileSync(join(scratch, 'bundle/tracks', `${TRACK}.json`), 'utf8'))
  const memId = new Map((file.memory || []).filter((m) => MEMORY.includes(m.kind)).map((m) => [m.id, `${m.track}:mem:${m.id}`]))
  const rows = [
    ...(file.history || []).map((r) => ({ id: r.id, title: r.title, date: r.date, ref: r.ref, deps: r.depends_on })),
    ...(file.memory || []).filter((m) => MEMORY.includes(m.kind)).map((m) => ({ id: memId.get(m.id), title: m.text, date: m.ts.slice(0, 10), ref: null,
      deps: [...new Set([...(m.builds_on || []), ...(m.supersedes ? [m.supersedes] : [])].map((x) => memId.get(x) || x))] })),
    ...((file.refs || {}).reports || []).map((ref) => ({ id: `${TRACK}:report:${ref}`, title: null, date: null, ref: null, deps: [] })),
  ]
  const ids = new Set(rows.map((r) => r.id))
  const edges = rows.reduce((a, r) => a + r.deps.filter((d) => ids.has(d)).length, 0)
  // the .base's order: date descending, then ref descending; a row with no value sorts after one with a value
  const desc = (a, b) => (a == null && b == null ? 0 : a == null ? 1 : b == null ? -1 : b.localeCompare(a))
  const newest = rows.slice().sort((a, b) => desc(a.date, b.date) || desc(a.ref, b.ref))[0]
  return { rows, edges, newest, declared: (file.history || []).reduce((a, r) => a + r.depends_on.length, 0) }
}

async function serve() {
  try { await fetch(`http://127.0.0.1:${PORT}/health`); throw new Error(`port ${PORT} already answers (someone else's server; set VT_PORT)`) } catch (e) { if (/already/.test(e.message)) throw e }
  // WHY the demo itself as the server: it rebuilds the same scratch and execs `vt serve --no-tick` with the scratch's
  // HOME and VT_HOME, so f/local/<key> resolves through its config.toml [repos]; the pid is vt serve's
  const env = { ...process.env, PYTHONDONTWRITEBYTECODE: '1' }
  const server = spawn('python3', [join(REPO, 'tools/demo_history.py'), '--scratch', scratch, '--port', String(PORT)], { cwd: REPO, stdio: ['ignore', 'pipe', 'pipe'], env })
  let log = ''
  server.stdout.on('data', (b) => { log += b }); server.stderr.on('data', (b) => { log += b })
  for (let i = 0; i < 200; i++) { try { if ((await fetch(`http://127.0.0.1:${PORT}/health`)).ok) break } catch { /* not yet */ } await new Promise((r) => setTimeout(r, 100)) }
  console.log(`vt serve pid ${server.pid} on ${PORT}: the scratch machine in ${scratch}`)
  return { server, log: () => log, stop: () => new Promise((resolve) => { if (server.exitCode != null) return resolve(); server.once('exit', resolve); server.kill('SIGTERM') }) }
}

const VIEWS = 'data-views.vt-hist-views'
/** The canvas as React Flow drew it: each node's id and box, and the edge paths. */
const GRAPH = ([sel, engine]) => {
  const el = document.querySelector(sel)
  const box = (n, id) => { const b = n.getBoundingClientRect(); return { id, w: b.width, h: b.height } }
  if (engine === 'mermaid') {
    const svg = el.querySelector('.dv-graph-mermaid svg')
    const nodes = svg ? [...svg.querySelectorAll('g.node')].map((n) => box(n, n.getAttribute('data-row'))) : []
    const edges = svg ? svg.querySelectorAll('.edgePaths path.flowchart-link').length : 0
    const flow = el.querySelector('.dv-graph-mermaid')
    return { nodes, edges, flowH: flow ? flow.getBoundingClientRect().height : 0, flowNodes: el.querySelectorAll('.react-flow__node').length }
  }
  const nodes = [...el.querySelectorAll('.react-flow__node')].map((n) => box(n, n.dataset.id))
  const edges = el.querySelectorAll('.react-flow__edge path.react-flow__edge-path').length
  const flow = el.querySelector('.react-flow')
  return { nodes, edges, flowH: flow ? flow.getBoundingClientRect().height : 0, status: (el.querySelector('.dv-status') || {}).textContent || '' }
}
// WHY two engines measured: Zach asked for Mermaid for simple layouts and React Flow for interactive ones (2026-10-27)
const ENGINE = { Tree: 'flow', Map: 'mermaid' }
const NODE = { flow: '.react-flow__node', mermaid: '.dv-graph-mermaid svg g.node' }

// WHY read after the server is up: the demo builds the scratch (and mints the memory lines' ids) as it starts
const srv = await serve()
const want = expected()
// WHY at least: the demo reads this checkout's own docs/peps, which grow; 0001-0013's 23 are pinned by tests/test_decisions_oracle.py
check(want.declared >= 23, `the bundle's records declare at least the 23 edges of 0001-0013: ${want.declared}`)
const browser = await chromium.launch()
try {
  for (const scheme of ['light', 'dark']) {
    const where = `${scheme} 1400px`
    const page = await browser.newPage({ viewport: { width: 1400, height: 900 }, colorScheme: scheme })
    const errors = []
    page.on('pageerror', (e) => errors.push(e.message))
    page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()) })
    await page.goto(`http://127.0.0.1:${PORT}/#/track/${TRACK}`)
    // the tab list is drawn before the track file arrives (it says which tabs exist): open More (PEP 0019 §6: four tabs
    // lead, the rest move under it), wait for this entry, then measure it
    await page.waitForSelector('#vt-tab-more', { timeout: 20000 }).catch(() => {})
    await page.click('#vt-tab-more', { timeout: 5000 }).catch(() => {})
    const entry = page.locator('[data-testid="vt-more-menu"] [role="menuitem"][data-id="history"]')
    await entry.first().waitFor({ timeout: 20000 }).catch(() => {})
    const tabBox = (await entry.count()) ? await entry.first().boundingBox() : null
    check(!!tabBox && tabBox.width > 20 && tabBox.height > 10, `${where}: the track has a History tab (${tabBox ? `${Math.round(tabBox.width)}×${Math.round(tabBox.height)}` : 'none'})`)
    if (!tabBox) { await page.close(); continue }
    // the old address keeps working: ?tab=decisions (before the tab was renamed) opens History and the bar says so
    await page.goto(`http://127.0.0.1:${PORT}/#/track/${TRACK}?tab=decisions`)
    const old = await page.waitForFunction(() => { const p = document.querySelector('[data-testid="vt-track-page"]'); return p && p.dataset.tab === 'history' ? { tab: p.dataset.tab, hash: location.hash } : null }, null, { timeout: 8000 }).then((h) => h.jsonValue()).catch(() => null)
    check(!!old && old.hash.includes('tab=history') && !old.hash.includes('decisions'), `${where}: ?tab=decisions opens History and is rewritten (${old ? old.hash : 'no History tab'})`)
    // the open tab also shows in the list
    await page.locator('.pg-tabs [role="tab"]', { hasText: 'History' }).first().click()
    await page.waitForSelector(`${VIEWS} tr.dv-row[data-i="0"]`, { timeout: 20000 }).catch(() => {})
    const table = await page.evaluate((sel) => {
      const el = document.querySelector(sel)
      const first = el && el.querySelector('tr.dv-row[data-i="0"]')
      return { first: first ? first.dataset.id : null, status: el ? (el.querySelector('.dv-status') || {}).textContent : '', tabs: el ? [...el.querySelectorAll('.dv-tab')].map((t) => t.dataset.name) : [] }
    }, VIEWS)
    check(JSON.stringify(table.tabs) === JSON.stringify(['Newest first', 'Tree', 'Map']), `${where}: the .base's three views (${table.tabs.join(' | ')})`)
    check(table.first === want.newest.id, `${where}: the table's first row is the newest, ${want.newest.id} (${table.first})`)
    check(table.status.includes(`${want.rows.length} of ${want.rows.length} rows`), `${where}: the table holds every row (${table.status})`)
    if (SHOTS && scheme === 'light') { mkdirSync(SHOTS, { recursive: true }); await page.screenshot({ path: join(SHOTS, 'history-table.png') }) }
    if (SHOTS && scheme === 'dark') await page.screenshot({ path: join(SHOTS, 'history-table-dark.png') })
    for (const view of ['Tree', 'Map']) {
      await page.click(`${VIEWS} .dv-tab[data-name="${view}"]`)
      const engine = ENGINE[view]
      await page.waitForFunction(([sel, node, n]) => document.querySelectorAll(`${sel} ${node}`).length >= n, [VIEWS, NODE[engine], want.rows.length], { timeout: 20000 }).catch(() => {})
      await page.waitForTimeout(400)
      const g = await page.evaluate(GRAPH, [VIEWS, engine])
      if (engine === 'mermaid') check(g.flowNodes === 0, `${where} · ${view}: drawn by Mermaid, not React Flow (${g.flowNodes} React Flow nodes)`)
      check(g.nodes.length === want.rows.length, `${where} · ${view}: ${g.nodes.length} nodes drawn, one per row (${want.rows.length})`)
      const drawn = g.nodes.map((n) => n.id).sort(), rowIds = want.rows.map((r) => r.id).sort()
      check(JSON.stringify(drawn) === JSON.stringify(rowIds), `${where} · ${view}: the nodes are the rows, by id (${drawn.filter((x) => !rowIds.includes(x)).join(', ') || 'none extra'}; ${rowIds.filter((x) => !drawn.includes(x)).join(', ') || 'none missing'})`)
      check(g.nodes.every((n) => n.w > 10 && n.h > 5), `${where} · ${view}: every node is a visible box`)
      check(g.edges === want.edges, `${where} · ${view}: ${g.edges} edges drawn, the bundle declares ${want.edges} between rows`)
      check(g.flowH > 300, `${where} · ${view}: the canvas has a box (${Math.round(g.flowH)} px tall)`)
      if (SHOTS && scheme === 'light') await page.screenshot({ path: join(SHOTS, `history-${view.toLowerCase()}.png`) })
    }
    if (scheme === 'light') {
      const target = want.rows.find((r) => r.id === `${TRACK}:0011`)
      for (const [view, node] of [['Tree', `.react-flow__node[data-id="${target.id}"]`], ['Map', `.dv-graph-mermaid g.node[data-row="${target.id}"]`]]) {
        await page.click(`${VIEWS} .dv-tab[data-name="${view}"]`)
        await page.waitForSelector(`${VIEWS} ${node}`, { timeout: 20000 }).catch(() => {})
        await page.waitForTimeout(400)
        await page.click(`${VIEWS} ${node}`)
        const peek = await page.waitForFunction((sel) => { const p = document.querySelector(`${sel} .dv-peek`); const r = p && !p.hidden && p.getBoundingClientRect(); return r && r.width > 200 ? p.innerText.slice(0, 400) : null }, VIEWS, { timeout: 8000 }).then((h) => h.jsonValue()).catch(() => null)
        check(!!peek && peek.includes(target.title), `${where} · ${view}: a click on node 0011 opens the peek on "${target.title}" (${peek ? peek.split('\n')[0] : 'no peek'})`)
        if (SHOTS) await page.screenshot({ path: join(SHOTS, `history-peek-0011-${view.toLowerCase()}.png`) })
        await page.keyboard.press('Escape')
        await page.waitForTimeout(300)
      }
    }
    check(errors.length === 0, `${where}: no page error (${errors.slice(0, 3).join(' | ') || 'none'})`)
    await page.close()
  }
} finally {
  await browser.close()
  await srv.stop()
  rmSync(scratch, { recursive: true, force: true })
}
console.log(`${failures ? 'FAIL' : 'PASS'} ${NAME}: ${passes} checks passed, ${failures} failed`)
process.exit(failures ? 1 : 0)
