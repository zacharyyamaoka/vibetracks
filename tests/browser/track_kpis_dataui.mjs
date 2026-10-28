// The track page's KPIs on data-ui (docs/peps/0013 stage 1; since PEP 0014 the Overview's landing: the hero and the
// grouped rows of one <data-dashboard>), measured against an independent oracle.
//
//   node tests/browser/track_kpis_dataui.mjs                      (from the repo root; VT_PORT=4816 by default)
//
// It starts `python3 -m vibetracks.views serve --no-tick` from THIS checkout on two bundles, one after the other, and
// records each pid: the synthetic fixture (fixtures/expected/bundle, committed) and, when present, the real snapshot of
// two live tracks (~/.cache/vibetracks/dataui-real, tools/snapshot_dataui_fixture.py; absent = SKIP, said loudly).
// The expected cards come from tests/dataui_oracle.py, which reads the bundle and the producers' own files in Python
// and never static/dataui.js. For every track with KPIs, in light and dark at 1400 px and in light at 390 px:
//   1. the rows: their order and labels by group (the track's own KPIs, then Tests), and none missing or extra;
//   2. each row's number is the oracle's (3 significant figures of vt state's latest, a share in percent), its unit,
//      "computed from N runs" on hover when the bundle names runs (never "n ="); the hero is the headline's card;
//   3. each delta: the 7-day change's magnitude, its sign, and its tone (good / bad / neutral by direction), and the
//      colour a good or bad delta is drawn in is the page's own --success-ink / --danger-ink in that theme;
//   4. the headline's history: Vega's own scenegraph holds exactly the oracle's count of readings, and exactly its
//      count of hollow marks (fillOpacity 0) for estimates, stand-ins and a catalog's hollow_by;
//   5. no sideways scroll at 390 px, and every row as wide as the column there; no page error anywhere;
//   6. a click on a row opens Vibe Tracks' own KPI drill-down (the side peek has a box), not data-ui's peek.
// Every measurement is a box, a computed colour, a text read from the page or Vega's scenegraph, never DOM presence
// alone. VT_SHOTS=<dir> saves a screenshot of each state. A missing Playwright is a SKIP (exit 0), never a pass.

import { spawn, execFileSync } from 'node:child_process'
import { existsSync, mkdirSync, mkdtempSync, readFileSync } from 'node:fs'
import { homedir, tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const NAME = 'track_kpis_dataui'
const REPO = fileURLToPath(new URL('../..', import.meta.url))
const PORT = Number(process.env.VT_PORT || 4816)
const PLAYWRIGHT = process.env.VT_PLAYWRIGHT || join(REPO, 'storybook/node_modules/playwright/index.mjs')
if (!existsSync(PLAYWRIGHT)) { console.log(`SKIP ${NAME}: no Playwright at ${PLAYWRIGHT} (npm --prefix storybook ci)`); process.exit(0) }
const { chromium } = await import(pathToFileURL(PLAYWRIGHT).href)
const SHOTS = process.env.VT_SHOTS || null

let failures = 0, passes = 0
const check = (ok, message) => { if (ok) passes++; else failures++; if (!ok || process.env.VT_VERBOSE) console.log(`${ok ? 'ok  ' : 'FAIL'} ${message}`) }

const REAL = process.env.VT_DATAUI_REAL || join(homedir(), '.cache/vibetracks/dataui-real')
const FIXTURES = [{
  name: 'synthetic', bundle: join(REPO, 'fixtures/expected/bundle'),
  spaces: { home: join(REPO, 'fixtures/spaces/home'), work: join(REPO, 'fixtures/spaces/work') },
  person: 'owner@example.com', host: 'b55e9683-7854-4121-a56a-9bae7c3ab1da',
}]
if (existsSync(join(REAL, 'context.json'))) {
  const c = JSON.parse(readFileSync(join(REAL, 'context.json'), 'utf8'))
  FIXTURES.push({ name: `real (${c.tracks.join(', ')}, taken ${c.taken})`, bundle: join(REAL, 'bundle'),
    spaces: Object.fromEntries(c.spaces.map((s) => [s, join(REAL, 'spaces', s)])), person: c.person, host: c.host })
} else console.log(`SKIP ${NAME} (real): no snapshot at ${REAL}; run tools/snapshot_dataui_fixture.py`)

const oracleOf = (fx) => JSON.parse(execFileSync('python3', [join(REPO, 'tests/dataui_oracle.py'), fx.bundle,
  ...Object.entries(fx.spaces).map(([k, v]) => `${k}=${v}`)], { encoding: 'utf8' }))

async function serve(fx) {
  try { await fetch(`http://127.0.0.1:${PORT}/health`); throw new Error(`port ${PORT} already answers (someone else's server; set VT_PORT)`) } catch (e) { if (/already/.test(e.message)) throw e }
  const tmp = mkdtempSync(join(tmpdir(), 'vt-dataui-'))
  const args = ['-m', 'vibetracks.views', 'serve', '--port', String(PORT), '--no-tick', '--bundle', fx.bundle,
    ...Object.entries(fx.spaces).flatMap(([k, v]) => ['--space', `${k}=${v}`]), '--person', fx.person, '--host-id', fx.host, '--spool', join(tmp, 'spool')]
  const env = { ...process.env, VT_HOME: join(tmp, 'vthome'), PYTHONDONTWRITEBYTECODE: '1' }
  for (const k of ['SPS_CHANNEL', 'SPS_PORT']) delete env[k]
  const server = spawn('python3', args, { cwd: REPO, stdio: ['ignore', 'pipe', 'pipe'], env })
  let log = ''
  server.stdout.on('data', (b) => { log += b }); server.stderr.on('data', (b) => { log += b })
  for (let i = 0; i < 100; i++) { try { if ((await fetch(`http://127.0.0.1:${PORT}/health`)).ok) break } catch { /* not yet */ } await new Promise((r) => setTimeout(r, 100)) }
  console.log(`vt serve pid ${server.pid} on ${PORT}: ${fx.name}`)
  return { server, log: () => log, stop: () => new Promise((resolve) => { if (server.exitCode != null) return resolve(); server.once('exit', resolve); server.kill('SIGTERM') }) }
}

/** What the page shows, read from the page (PEP 0014's landing): the hero's card and history, the rows by group, the
 *  ink colours, each panel's chrome. WHY the rows and the hero card: since PEP 0014 the head's cards are the landing's
 *  hero (data-ui's kpi view, the headline) and its rows (each KPI's number, unit, 7-day change and tone); the oracle and
 *  its rules are unchanged. */
const READ = (id) => {
  // the shown host of THIS track: a kept host of a track viewed before stays in the DOM, hidden (keep.js)
  const mine = (sel) => [...document.querySelectorAll(`.vt-keep[data-entity-track="${CSS.escape(id)}"]:not([hidden]) ${sel}`)]
  const box = (el) => el.getBoundingClientRect()
  const plain = (el) => (el ? [...el.childNodes].filter((n) => n.nodeType === 3).map((n) => n.textContent).join('').trim() : null)
  const sections = {}
  for (const [key, view] of [['kpis', 'KPIs'], ['tests', 'Tests']]) {
    const g = mine(`[data-testid="vt-kg-group"][data-group="${key}"]`)[0]
    if (!g) continue
    sections[view] = [...g.querySelectorAll('[data-testid="vt-kg-row"]')].map((r) => {
      const v = r.querySelector('.dv-value'), chg = r.querySelector('.vt-kg-chg')
      return { label: (r.querySelector('.vt-kg-nt') || {}).textContent || '', num: plain(v), unit: v && v.querySelector('.dv-u') ? v.querySelector('.dv-u').textContent : '',
        none: !!r.querySelector('.dv-none'), title: v ? v.getAttribute('title') || '' : '', delta: chg ? chg.textContent : null, tone: chg ? chg.dataset.tone : '',
        deltaColor: chg ? getComputedStyle(chg).color : null, width: box(r).width, kpi: r.dataset.kpi }
    })
  }
  const heroCard = mine('[data-testid="vt-ov-hero-kpi"] data-kpi')[0]
  const hero = heroCard ? { kpi: heroCard.closest('[data-testid="vt-ov-hero-kpi"]').dataset.heroKpi, label: (heroCard.querySelector('.dv-kpi-label') || {}).textContent || '',
    num: (heroCard.querySelector('.dv-kpi-num') || {}).textContent || null, unit: (heroCard.querySelector('.dv-kpi-unit') || {}).textContent || '',
    delta: (heroCard.querySelector('.dv-kpi-delta') || {}).textContent || null, from: (heroCard.querySelector('.dv-kpi-from') || {}).textContent || '' } : null
  const hv = mine('[data-testid="vt-ov-hero-kpi"] .vt-kh-chart')[0]
  let history = null
  const vv = hv && [hv, ...hv.querySelectorAll('*')].map((e) => e.vegaView).find(Boolean)
  if (vv) {
    const symbols = []
    const walk = (node) => {
      if (!node) return
      if (node.marktype === 'symbol' && node.role === 'mark' && node.items) for (const it of node.items) if (!it.datum || !it.datum._guide) symbols.push(it.fillOpacity)
      for (const it of node.items || []) walk(it)
    }
    walk(vv.scenegraph().root)
    history = { points: symbols.length, hollow: symbols.filter((o) => o === 0).length, height: box(hv).height }
  }
  const probe = document.createElement('span')
  document.body.appendChild(probe)
  probe.style.color = 'var(--success-ink)'; const good = getComputedStyle(probe).color
  probe.style.color = 'var(--danger-ink)'; const bad = getComputedStyle(probe).color
  probe.remove()
  // CONTRACT §18: each panel's status line off (the .base's status: false); measured, never read from the file
  const chrome = mine('data-dashboard data-views').map((v) => {
    const st = v.querySelector(':scope > .dv-status')
    return { view: (v.view || {}).name || '', said: v.chrome ? v.chrome() : null, statusH: st ? st.getBoundingClientRect().height : 0 }
  })
  return { sections, hero, history, good, bad, chrome, scrollW: document.scrollingElement.scrollWidth, innerW: window.innerWidth,
    foot: (document.querySelector('[data-testid="vt-ov-foot"]') || {}).textContent || '' }
}

const browser = await chromium.launch()
try {
  for (const fx of FIXTURES) {
    const oracle = oracleOf(fx)
    check(oracle.problems.length === 0, `${fx.name}: the bundle's latest values are the producers' own rows (${oracle.problems.join('; ') || 'all'})`)
    const srv = await serve(fx)
    try {
      for (const [scheme, width] of [['light', 1400], ['dark', 1400], ['light', 390]]) {
        const page = await browser.newPage({ viewport: { width, height: 1000 }, colorScheme: scheme })
        const errors = []
        page.on('pageerror', (e) => errors.push(e.message))
        page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()) })
        for (const [id, cards] of Object.entries(oracle.tracks)) {
          const where = `${fx.name} · ${id} · ${scheme} ${width}px`
          await page.goto(`http://127.0.0.1:${PORT}/#/track/${encodeURIComponent(id)}`)
          const want = cards.length
          await page.waitForFunction(([n, t]) => document.querySelectorAll(`.vt-keep[data-entity-track="${CSS.escape(t)}"]:not([hidden]) [data-testid="vt-kg-row"]`).length >= n, [want, id], { timeout: 20000 }).catch(() => {})
          const lead = cards.find((c) => c.lead)
          if (lead && lead.history && lead.history.points >= 2) {
            await page.waitForFunction((t) => { const h = document.querySelector(`.vt-keep[data-entity-track="${CSS.escape(t)}"]:not([hidden]) [data-testid="vt-ov-hero-kpi"] .vt-kh-chart`); return h && [h, ...h.querySelectorAll('*')].some((e) => e.vegaView) }, id, { timeout: 20000 }).catch(() => {})
          }
          await page.waitForTimeout(400)
          const got = await page.evaluate(READ, id)
          for (const [section, view] of [['own', 'KPIs'], ['Tests', 'Tests']]) {
            const exp = cards.filter((c) => c.section === section)
            const shown = got.sections[view] || []
            check(JSON.stringify(shown.map((c) => c.label)) === JSON.stringify(exp.map((c) => c.label)),
              `${where}: ${view} rows in the head's order (${shown.map((c) => c.label).join(' | ') || 'none'})`)
            exp.forEach((c, i) => {
              const s = shown[i] || {}
              if (!c.measured) { check(s.none === true && !s.num, `${where}: ${c.label} is "—" with its reason, never 0`); return }
              check(s.num === c.text, `${where}: ${c.label} shows ${s.num}, the oracle ${c.text} (latest ${c.value})`)
              check((s.unit || '') === (c.unit || ''), `${where}: ${c.label} unit "${s.unit}" = "${c.unit}"`)
              if (c.runs != null) check(s.title.includes(`computed from ${c.runs} run${c.runs === 1 ? '' : 's'}`) && !/\bn = /.test(s.title.replace(/n = \d+ \(the sample/, '')), `${where}: ${c.label} says "computed from ${c.runs} runs" on hover, never n (${s.title.replace(/\n/g, ' · ')})`)
              if (c.change_text == null) { check(!s.delta, `${where}: ${c.label} has no change (vt state gave no 7-day change)`); return }
              if (c.change === 0) { check(s.delta === 'no change · 7 d', `${where}: ${c.label} says "no change" (${s.delta})`); return }
              const sign = c.change > 0 ? '+' : '−'
              check(!!s.delta && s.delta.startsWith(`${sign}${c.change_text}`), `${where}: ${c.label} change "${s.delta}" is ${sign}${c.change_text} (change ${c.change})`)
              check(s.tone === c.tone, `${where}: ${c.label} tone ${s.tone} = ${c.tone} (by direction, not sign)`)
              if (c.tone === 'good') check(s.deltaColor === got.good, `${where}: ${c.label} good change drawn in --success-ink (${s.deltaColor} = ${got.good})`)
              if (c.tone === 'bad') check(s.deltaColor === got.bad, `${where}: ${c.label} bad change drawn in --danger-ink (${s.deltaColor} = ${got.bad})`)
            })
          }
          // the hero: the headline's own card (data-ui's kpi view) and its history (data-ui's chart view)
          if (lead) {
            check(!!got.hero && got.hero.label === lead.label, `${where}: the hero is the headline, ${lead.label} (${got.hero && got.hero.label})`)
            if (got.hero && lead.measured) {
              check(got.hero.num === lead.text && (got.hero.unit || '') === (lead.unit || ''), `${where}: the hero shows ${got.hero.num} ${got.hero.unit}, the oracle ${lead.text} ${lead.unit}`)
              if (lead.runs != null) check(got.hero.from.startsWith(`computed from ${lead.runs} run${lead.runs === 1 ? '' : 's'}`), `${where}: the hero says "${got.hero.from}" (runs ${lead.runs})`)
            }
          }
          if (lead && lead.history && lead.history.points >= 2) {
            check(!!got.history, `${where}: the headline's history is drawn (Vega's scenegraph)`)
            if (got.history) {
              check(got.history.points === lead.history.points, `${where}: history holds ${got.history.points} readings, the oracle ${lead.history.points}`)
              check(got.history.hollow === lead.history.hollow, `${where}: history draws ${got.history.hollow} hollow, the oracle ${lead.history.hollow}`)
              check(got.history.height > 150, `${where}: history has a box (${Math.round(got.history.height)} px tall)`)
            }
          }
          for (const c of got.chrome) check(!!c.said && c.said.status === false && c.statusH === 0, `${where}: ${c.view} has no status line (status: off, ${c.statusH}px)`)
          check(/hollow/.test(got.foot), `${where}: the foot says what filled and hollow mean`)
          if (width <= 400) {
            check(got.scrollW <= got.innerW, `${where}: no sideways scroll (scrollWidth ${got.scrollW} ≤ ${got.innerW})`)
            for (const s of Object.values(got.sections)) for (const c of s) check(c.width >= width - 120, `${where}: ${c.label} is the column's width at ${width}px (${Math.round(c.width)})`)
          }
          if (SHOTS) { mkdirSync(SHOTS, { recursive: true }); const sec = await page.$('[data-section="kpis"]'); if (sec) await sec.scrollIntoViewIfNeeded(); await page.screenshot({ path: join(SHOTS, `${fx.name.split(' ')[0]}-${id}-${scheme}-${width}.png`) }) }
          if (scheme === 'light' && width === 1400) {
            await page.click(`.vt-keep[data-entity-track="${id}"]:not([hidden]) [data-testid="vt-kg-row"] .vt-kg-nt`)
            const opened = await page.waitForFunction(() => { const p = document.querySelector('vt-peek'); const r = p && p.getBoundingClientRect(); return r && r.width > 200 && /kpi/.test(location.hash + (p.getAttribute('data-open') || '') + p.innerHTML.slice(0, 2000)) }, null, { timeout: 8000 }).then(() => true).catch(() => false)
            const dataUiPeek = await page.evaluate(() => [...document.querySelectorAll('data-dashboard .dv-peek, data-views.dd-drill .dv-peek')].some((p) => !p.hidden && p.getBoundingClientRect().width > 0))
            check(opened && !dataUiPeek, `${where}: a row's click opens Vibe Tracks' drill-down (and not data-ui's peek)`)
            await page.keyboard.press('Escape')
          }
        }
        check(errors.length === 0, `${fx.name} · ${scheme} ${width}px: no page error (${errors.slice(0, 3).join(' | ') || 'none'})`)
        await page.close()
      }
    } finally { await srv.stop() }
  }
} finally { await browser.close() }
console.log(`${failures ? 'FAIL' : 'PASS'} ${NAME}: ${passes} checks passed, ${failures} failed`)
process.exit(failures ? 1 : 0)
