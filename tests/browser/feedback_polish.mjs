// The Feedback page after the polish pass (data-ui CONTRACT §48), on the LIVE page and every claim MEASURED there. Zach, 2026-10-31: "I want the table view to
// basically copy Notion exactly", "There are to many presets", "the property section right now when I edit it completely goes to source".
//
//   node tests/browser/feedback_polish.mjs --from <space> --notes <folder>     a COPY of a space and its notes; the originals are never touched
//   node tests/browser/feedback_polish.mjs --media <folder>                    also screenshots, and a muted webm
//
// It starts its own server on 4561 or the next free port and stops it by its pid. A missing Playwright is a SKIP (exit 0, said loudly).

import { spawn, spawnSync } from 'node:child_process'
import { mkdirSync, mkdtempSync, readFileSync, readdirSync, renameSync, rmSync, writeFileSync } from 'node:fs'
import { createServer } from 'node:net'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const NAME = 'feedback_polish'
const HERE = fileURLToPath(new URL('../..', import.meta.url))
const PLAYWRIGHT = process.env.VT_PLAYWRIGHT || join(HERE, 'storybook/node_modules/playwright/index.mjs')
let chromium
try { ({ chromium } = await import(pathToFileURL(PLAYWRIGHT).href)) } catch (e) { console.log(`SKIP ${NAME}: no Playwright at ${PLAYWRIGHT}`); process.exit(0) }

const args = process.argv.slice(2)
const opt = (name) => (args.includes(name) ? args[args.indexOf(name) + 1] : null)
const MEDIA = opt('--media'), FROM = opt('--from'), NOTES = opt('--notes')
let failures = 0
const check = (ok, message, detail) => { console.log(`${ok ? 'ok  ' : 'FAIL'} ${message}${ok || detail === undefined ? '' : `  ${JSON.stringify(detail)}`}`); if (!ok) failures++ }
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
const taken = (port) => new Promise((resolve) => { const s = createServer(); s.once('error', () => resolve(true)); s.listen(port, '127.0.0.1', () => s.close(() => resolve(false))) })
const free = async () => { for (let p = 4561; p < 4600; p++) if (!(await taken(p))) return p; throw new Error('no free port from 4561') }
const tmp = mkdtempSync(join(process.env.TMPDIR || tmpdir(), 'vt-polish-'))

// ------------------------------------------------------------------ the throwaway machine: a copy, with --from
const home = join(tmp, 'machine'), vtHome = join(home, '.vibetracks'), space = join(tmp, 'vt', 'demo'), notes = join(tmp, 'brain', 'feedback')
const HOST = 'b55e9683-7854-4121-a56a-9bae7c3ab1da'
for (const d of [join(home, '.folder-sync'), vtHome, join(tmp, 'vt'), join(tmp, 'tmp'), join(tmp, 'brain')]) mkdirSync(d, { recursive: true })
if (FROM) { const cp = spawnSync('cp', ['-r', FROM, space]); if (cp.status) throw new Error(String(cp.stderr)) } else {
  mkdirSync(join(space, 'tracks'), { recursive: true })
  writeFileSync(join(space, 'space.yaml'), 'schema: vt-space/1\nname: demo\n')
  for (const t of ['checkout', 'search']) writeFileSync(join(space, 'tracks', `${t}.md`), `---\nvibe-track: 1\nvibe-id: ${t}\nvibe-title: ${t}\n---\nA track.\n`)
}
if (NOTES) { for (const [from, to] of [[NOTES, notes], [join(NOTES, '..', 'attachments'), join(tmp, 'brain', 'attachments')]]) spawnSync('cp', ['-r', from, to]) } else mkdirSync(notes, { recursive: true })
writeFileSync(join(home, '.folder-sync/host.json'), JSON.stringify({ schema: 'folder-sync-host/1', id: HOST, name: 'ws', created_at: '2026-10-01T00:00:00Z' }))
writeFileSync(join(vtHome, 'config.toml'), `person = "owner@example.com"\nhome = "demo"\n\n[spaces.demo]\npath = ${JSON.stringify(space)}\nwriter = "${HOST}"\n\n[ingest]\nadapters = ["none"]\n\n[feedback]\nfolder = ${JSON.stringify(notes)}\n\n[feedback.notes]\nvault = ${JSON.stringify(join(tmp, 'brain'))}\n`)
const env = { ...process.env, HOME: home, USERPROFILE: home, VT_HOME: vtHome, TMPDIR: join(tmp, 'tmp'), PYTHONPATH: HERE, PYTHONDONTWRITEBYTECODE: '1' }
for (const k of Object.keys(env)) if (/^(CLAUDE|CODEX|VT_SPOOL)/.test(k)) delete env[k]
const vt = (...argv) => new Promise((resolve, reject) => {
  const child = spawn('python3', ['-m', 'vibetracks', ...argv], { cwd: '/home/bam', env, stdio: ['ignore', 'pipe', 'pipe'] })
  let out = ''; child.stdout.on('data', (b) => { out += b }); child.stderr.on('data', (b) => { out += b })
  child.on('exit', (code) => (code === 0 ? resolve(out) : reject(new Error(`vt ${argv.join(' ')}: ${out}`))))
})

const V = 'data-views'
const noteFiles = () => readdirSync(notes).filter((f) => f.endsWith('.md'))
const rect = (page, sel) => page.evaluate((s) => { const e = document.querySelector(s); if (!e) return null; const b = e.getBoundingClientRect(); return { left: b.left, top: b.top, right: b.right, bottom: b.bottom, width: b.width, height: b.height } }, sel)
const ready = (page) => page.waitForSelector(`${V} tbody tr[data-id]`, { timeout: 40000 })
let browser, server
const stop = (child) => new Promise((resolve) => { if (child.exitCode != null) return resolve(); child.once('exit', resolve); child.kill('SIGTERM') })
try {
  if (!FROM) {
    await vt('feedback', 'checkout', 'add', '--negative', '--observed', 'The checkout button sits below the fold on a phone.', '--desired', 'Keep it in view at 390 px.')
    await vt('feedback', 'search', 'add', '--positive', '--observed', 'Search is instant.', '--tracks', 'search,checkout')
    await vt('feedback', 'add', '--observed', 'No track on this one.')
    for (let i = 0; i < 60; i++) await vt('feedback', 'checkout', 'add', '--negative', '--observed', `A long list needs row ${i}.`)
  }
  await vt('tick')
  await vt('tick')
  const port = await free()
  server = spawn('python3', ['-m', 'vibetracks.views', 'serve', '--port', String(port), '--no-tick'], { cwd: '/home/bam', env, stdio: 'ignore' })
  for (let i = 0; i < 300; i++) { try { if ((await fetch(`http://127.0.0.1:${port}/bundle.json`)).ok) break } catch (e) { /* not up */ } await sleep(100) }
  const URL_ = `http://127.0.0.1:${port}/#/feedback`
  const state = await (await fetch(`http://127.0.0.1:${port}/bundle.json`)).json().catch(() => null)
  browser = await chromium.launch({ ignoreDefaultArgs: ['--hide-scrollbars'] })
  const context = await browser.newContext({ viewport: { width: 1400, height: 900 }, colorScheme: 'dark', ...(MEDIA ? { recordVideo: { dir: join(tmp, 'video'), size: { width: 1400, height: 900 } } } : {}) })
  const page = await context.newPage()
  page.on('pageerror', (e) => check(false, `no page error: ${e.message}`))
  await page.goto(URL_)
  await ready(page)
  await sleep(800)
  const shot = (name) => (MEDIA ? page.screenshot({ path: join(MEDIA, `${name}.png`) }) : null)
  await shot('after-table')

  // ---------------------------------------- two presets, one calm line
  const tabs = await page.evaluate(() => [...document.querySelectorAll('.dv-bar-views [role="tab"]')].map((t) => t.dataset.name))
  check(JSON.stringify(tabs) === JSON.stringify(['Table', 'Per day by track']), 'two presets: Table and Per day by track', tabs)
  check(await page.locator('[data-testid="vt-issues-sub"]').count() === 0 && await page.locator('[data-testid="vt-issues-solved"]').count() === 1, 'the two status lines are one')
  const line = await rect(page, '[data-testid="vt-issues-solved"]')
  check(line.height <= 22, 'that line is one line tall', line)

  // ---------------------------------------- the pane
  const contained = async (label) => {
    const side = await rect(page, 'aside')
    await page.evaluate(() => { const e = document.querySelector('data-views .dv-scroll'); e.scrollTop = 900; e.scrollLeft = 300 })
    await sleep(250)
    const box = await rect(page, 'data-views .dv-scroll')
    const doc = await page.evaluate(() => ({ h: document.documentElement.scrollHeight, view: innerHeight, y: scrollY }))
    check(doc.h <= doc.view, `${label}: the page itself does not scroll`, doc)
    check(box.left >= side.right, `${label}: the table stays right of the sidebar`, [box, side])
    check(doc.view - box.bottom >= 0 && doc.view - box.bottom <= 12, `${label}: the scroller ends at the window's bottom, its scrollbar on screen`, [box, doc])
    const head = await rect(page, 'data-views thead th[data-col="observed"]')
    check(Math.abs(head.top - box.top) <= 1, `${label}: the header stays in view`, [head, box])
    const drawn = await page.locator(`${V} tbody tr[data-id]`).count()
    check(drawn < 80, `${label}: the rows are virtualised`, drawn)
    await page.evaluate(() => { const e = document.querySelector('data-views .dv-scroll'); e.scrollTop = 0; e.scrollLeft = 0 })
    await sleep(150)
  }
  await contained('1400x900')
  await page.setViewportSize({ width: 1100, height: 640 })
  await sleep(350)
  await contained('1100x640')
  await page.setViewportSize({ width: 1400, height: 900 })
  await sleep(350)

  // ---------------------------------------- the rows
  const heights = await page.evaluate(() => [...new Set([...document.querySelectorAll('data-views tbody tr[data-id]')].map((t) => t.getBoundingClientRect().height))])
  check(heights.length === 1, 'even rows', heights)
  const names = await page.evaluate(() => [...document.querySelectorAll('data-views tbody tr[data-id] td[data-col="title"]')].map((td) => ({ text: td.textContent.trim(), clipped: td.scrollWidth > td.clientWidth })))
  check(names.every((n) => !/^\d{4}-\d{2}-\d{2}/.test(n.text)), 'no name starts with its date', names.filter((n) => /^\d{4}/.test(n.text)))
  const short = names.filter((n) => n.text.length <= 60)
  check(short.length > 0 && short.every((n) => !n.clipped), `every name a note can have (up to 60 characters) reads whole: ${short.length} drawn`, short.filter((n) => n.clipped))
  const pol = await rect(page, 'data-views thead th[data-col="polarity"]')
  check(pol.width <= 56, 'the ± column is compact', pol)

  const added = await page.evaluate(() => { const e = document.querySelector('data-views tbody tr[data-id] td[data-col="added"]'); return e ? e.textContent.trim() : null })
  check(/^\d{4}-\d{2}-\d{2}$/.test(added || ''), 'Added holds the date', added)

  // ---------------------------------------- New
  check(await page.locator(`${V} tr.dv-addrow`).count() === 0, 'no add row')
  const area = await rect(page, 'data-views'), top = await rect(page, 'data-views .dv-bar .dv-new')
  check(area.right - top.right < 24 && top.top - area.top < 48, 'New sits top right', [area, top])
  const before = noteFiles().length
  await page.locator(`${V} .dv-bar .dv-new`).click()
  await page.waitForSelector(`${V} .dv-cellsheet:not([hidden])`, { timeout: 8000 })
  check(noteFiles().length === before + 1, 'New writes one note and opens its first box', [before, noteFiles().length])
  await shot('after-new')
  await page.keyboard.type('Filed with New.')
  await sleep(1300)
  const made = noteFiles().map((f) => readFileSync(join(notes, f), 'utf-8')).filter((t) => t.includes('Filed with New.'))
  check(made.length === 1, 'what is typed lands in that note, as you type', made.length)
  await page.keyboard.press('Escape')
  await sleep(250)
  await page.locator('.dv-cs-x').click({ timeout: 1500 }).catch(() => {})
  await vt('tick')
  await sleep(300)
  await page.reload()
  await ready(page)
  await sleep(600)

  // ---------------------------------------- a column moved
  const c = await rect(page, 'data-views thead th[data-col="observed"]'), o = await rect(page, 'data-views thead th[data-col="desired"]')
  await page.mouse.move(c.left + c.width / 2, c.top + c.height / 2)
  await page.mouse.down()
  await page.mouse.move(c.left + c.width / 2 + 14, c.top + 10, { steps: 3 })
  await page.mouse.move(o.left + o.width * .6, o.top + 10, { steps: 8 })
  await sleep(150)
  const drop = await rect(page, 'data-views .dv-col-drop')
  check(drop && Math.abs(drop.left - o.right) <= 3 && drop.height > 300, 'the drag draws a line where the column lands', [drop, o])
  await shot('after-drag')
  await page.mouse.up()
  await sleep(500)
  const order = await page.evaluate(() => [...document.querySelectorAll('data-views thead tr.dv-hleaf th[data-col]')].map((t) => t.dataset.col))
  check(order.indexOf('observed') === order.indexOf('desired') + 1, 'it lands there', order)
  check(await page.locator(`${V} .dv-col-drop`).count() === 0, 'the line goes')

  // ---------------------------------------- the panel: a property edits like Obsidian
  // the first drawn row that is a note with a `from:` to edit
  const drawnIds = await page.evaluate(() => [...document.querySelectorAll('data-views tbody tr[data-id]')].map((t) => t.dataset.id))
  const texts = new Map(noteFiles().map((f) => [f, readFileSync(join(notes, f), 'utf-8')]))
  const rowId = drawnIds.find((id) => [...texts.values()].some((x) => x.includes(`id: ${id}\n`) && /^from: \S/m.test(x)))
  const row = page.locator(`${V} tbody tr[data-id="${rowId}"]`)
  await row.locator('td[data-col="title"]').click()
  await page.waitForSelector('.fb-note .cm-content', { timeout: 15000 })
  await sleep(700)
  const isRaw = () => page.evaluate(() => /^\s*id: fb-/m.test(document.querySelector('.fb-note .cm-content').innerText))
  const panel = () => page.locator('.fb-note .metadata-container').count()
  check(await panel() === 1 && !(await isRaw()), 'the note opens on its Properties panel')
  const file = [...texts.keys()].find((f) => texts.get(f).includes(`id: ${rowId}\n`))
  const was = readFileSync(join(notes, file), 'utf-8')
  const field = page.locator('.fb-note .metadata-property[data-property-key="from"] .metadata-input-longtext')
  await field.click()
  await sleep(200)
  check(await panel() === 1 && !(await isRaw()), 'a click in a property stays in the panel: no source mode')
  await page.keyboard.press('Control+a')
  await page.keyboard.type('Ann B')
  await page.keyboard.press('Enter')
  await sleep(1300)
  check(await panel() === 1 && !(await isRaw()), 'an edit stays in the panel')
  const now = readFileSync(join(notes, file), 'utf-8')
  check(/^from: Ann B$/m.test(now), 'the edit is in the file', now.slice(0, 200))
  check(now.split('\n').filter((l, i) => l !== was.split('\n')[i]).length === 1, 'and one line of the file changed')
  await shot('after-panel')
  const source = page.locator('[data-testid="vt-fb-source-mode"]')
  if (await source.count()) {
    await source.click()
    await sleep(250)
    check(await panel() === 0 && await isRaw(), 'Source is the one place the raw YAML shows')
    await source.click()
    await sleep(250)
    check(await panel() === 1, 'and back')
  }
  await page.keyboard.press('Escape')
  await page.evaluate(() => document.querySelector('data-views').closePeek())
  await sleep(300)

  // ---------------------------------------- the chart: its bars against the rows
  const rows = await page.evaluate(() => JSON.parse(JSON.stringify(document.querySelector('data-views').data.rows)))
  await page.locator(`${V} [data-name="Per day by track"]`).first().click()
  await page.waitForFunction(() => { const e = document.querySelector('data-views .dv-view-chart'); return e && e.vegaView }, null, { timeout: 15000 })
  await sleep(900)
  await shot('after-chart')
  const bars = await page.evaluate(() => {
    const out = [], walk = (n) => { if (n.marktype === 'rect' && n.items) for (const it of n.items) if (it.datum && it.width !== undefined && it.datum.__count !== undefined) out.push({ count: it.datum.__count, track: it.datum.byTrack, day: it.datum.added }); for (const c of n.items || []) if (c.items) walk(c) }
    walk(document.querySelector('data-views .dv-view-chart').vegaView.scenegraph().root)
    return out
  })
  const live = rows.filter((r) => r.withdrawn !== true && r.added)
  const perDay = (list, key, n) => { const m = new Map(); for (const x of list) m.set(key(x), (m.get(key(x)) || 0) + n(x)); return [...m.values()].sort((a, b) => a - b) }
  // the date as the note wrote it, which is what the Added column shows
  const dayOf = (cell) => String(typeof cell === 'object' ? cell.value : cell).slice(0, 10)
  const total = bars.reduce((s, b) => s + b.count, 0)
  check(total === live.length, `the bars hold every row: ${total} of ${live.length}`, [total, live.length])
  check(JSON.stringify(perDay(bars, (b) => b.day, (b) => b.count)) === JSON.stringify(perDay(live, (r) => dayOf(r.added), () => 1)), 'each day\'s bar is that day\'s count of rows')
  const named = (word) => [bars.filter((b) => b.track === word).reduce((s, b) => s + b.count, 0), live.filter((r) => r.byTrack === word).length]
  for (const word of ['mixed', 'none']) { const [a, b] = named(word); check(a === b, `${word}: ${a} in the bars, ${b} in the rows`, [a, b]) }
  check(live.filter((r) => r.byTrack === 'mixed').every((r) => r.tracks.length > 1) && live.filter((r) => r.byTrack === 'none').every((r) => !r.tracks.length), 'mixed is several tracks, none is no track')
  const tracks = new Set(live.map((r) => r.id)); check(tracks.size === live.length, 'a row counts once')
  check(!(await page.locator(`${V} .dv-bar .dv-new`).isVisible()), 'the chart takes no New')

  await page.close()
  if (MEDIA) {
    mkdirSync(MEDIA, { recursive: true })
    const v = readdirSync(join(tmp, 'video')).find((f) => f.endsWith('.webm'))
    if (v) renameSync(join(tmp, 'video', v), join(MEDIA, 'after-tour.webm'))
  }
  await context.close()
} catch (err) {
  check(false, `the run finished: ${err && err.message ? err.message : err}`)
} finally {
  if (browser) await browser.close()
  if (server) await stop(server)
  rmSync(tmp, { recursive: true, force: true })
}
console.log(failures ? `${failures} FAILED` : 'all passed')
process.exit(failures ? 1 : 0)
