// The Feedback table's cell editor is data-ui's Sheet (docs/CONTRACT.md §46 there; Zach, 2026-10-31: "Ok go ahead with Sheet it shall work for
// now!"): a click on an Observed / Desired / Why cell opens a side panel that follows the cell you are on and autosaves. A ticking `vt serve`
// on a throwaway machine whose feedback is a folder of notes (PEP 0023), the page in headless Chromium, every claim MEASURED there:
//   - click a cell: the panel opens with that section's raw text;
//   - click a cell in another row: the panel follows, and never closes on the way;
//   - type, wait: the note's file changed, and only that section's bytes (every other byte of that note, and every other note, the same);
//   - a change made to the file elsewhere while the panel holds a draft: the save is refused with the server's words, the file keeps the
//     other change, and the draft stays in the panel;
//   - drag the panel's edge, reload: the width stays.
//
//   node tests/browser/feedback_cell_sheet.mjs                    the checks above, on a made-up space
//
// It starts the server itself on VT_FIRST_PORT (default 4551) or the next free port and stops it by its pid; nothing outside a temporary
// folder is written. A missing Playwright is a SKIP (exit 0, said loudly).

import { spawn } from 'node:child_process'
import { mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from 'node:fs'
import { createServer } from 'node:net'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const NAME = 'feedback_cell_sheet'
const HERE = fileURLToPath(new URL('../..', import.meta.url))
const REPO = process.env.VT_REPO || HERE
const HOST = 'b55e9683-7854-4121-a56a-9bae7c3ab1da'
const PLAYWRIGHT = process.env.VT_PLAYWRIGHT || join(HERE, 'storybook/node_modules/playwright/index.mjs')
let chromium
try { ({ chromium } = await import(pathToFileURL(PLAYWRIGHT).href)) } catch (e) { console.log(`SKIP ${NAME}: no Playwright at ${PLAYWRIGHT}`); process.exit(0) }

let failures = 0
const check = (ok, message) => { console.log(`${ok ? 'ok  ' : 'FAIL'} ${message}`); if (!ok) failures++ }
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
const taken = (port) => new Promise((resolve) => { const s = createServer(); s.once('error', () => resolve(true)); s.listen(port, '127.0.0.1', () => s.close(() => resolve(false))) })
const first = Number(process.env.VT_FIRST_PORT || 4551)
const free = async () => { for (let p = first; p < first + 80; p++) if (!(await taken(p))) return p; throw new Error(`no free port from ${first}`) }
const tmp = mkdtempSync(join(process.env.TMPDIR || tmpdir(), 'vt-cell-sheet-'))
const TRACK = 'checkout'

// ------------------------------------------------------------------ the throwaway machine, one space
const home = join(tmp, 'machine'), vtHome = join(home, '.vibetracks'), space = join(tmp, 'vt', 'demo')
for (const d of [join(home, '.folder-sync'), vtHome, join(tmp, 'vt'), join(tmp, 'tmp'), join(space, 'tracks')]) mkdirSync(d, { recursive: true })
writeFileSync(join(home, '.folder-sync/host.json'), JSON.stringify({ schema: 'folder-sync-host/1', id: HOST, name: 'ws', created_at: '2026-10-01T00:00:00Z' }))
writeFileSync(join(vtHome, 'config.toml'), `person = "owner@example.com"\nhome = "demo"\n\n[spaces.demo]\npath = ${JSON.stringify(space)}\nwriter = "${HOST}"\n\n[ingest]\nadapters = ["none"]\n`)
writeFileSync(join(space, 'space.yaml'), 'schema: vt-space/1\nname: demo\n')
writeFileSync(join(space, 'tracks', `${TRACK}.md`), `---\nvibe-track: 1\nvibe-id: ${TRACK}\nvibe-title: Checkout\n---\nThe checkout flow.\n`)
const env = { ...process.env, HOME: home, USERPROFILE: home, VT_HOME: vtHome, TMPDIR: join(tmp, 'tmp'), PYTHONPATH: REPO, PYTHONDONTWRITEBYTECODE: '1' }
for (const k of Object.keys(env)) if (/^(CLAUDE|CODEX|VT_SPOOL)/.test(k)) delete env[k]
const vt = (...argv) => new Promise((resolve, reject) => {
  const child = spawn('python3', ['-m', 'vibetracks', ...argv], { cwd: tmp, env, stdio: ['ignore', 'pipe', 'pipe'] })
  let out = ''; child.stdout.on('data', (b) => { out += b }); child.stderr.on('data', (b) => { out += b })
  child.on('exit', (code) => (code === 0 ? resolve(out) : reject(new Error(`vt ${argv.join(' ')}: ${out}`))))
})
const V = '.vt-feedback-views'
const S = `${V} .dv-cellsheet`
const folder = join(space, 'feedback')
const notes = () => Object.fromEntries(readdirSync(folder).filter((f) => f.endsWith('.md')).map((f) => [f, readFileSync(join(folder, f), 'utf-8')]))
const fileWith = (words) => Object.keys(notes()).find((f) => notes()[f].includes(words))
const rowWith = (words) => `${V} tbody tr[data-id]:has-text("${words}")`
const sheetReady = (page) => page.waitForSelector(`${V} tr.dv-addrow [name="observed"]`, { timeout: 30000 })
const waitFile = async (file, test, ms = 8000) => { for (let i = 0; i < ms / 100; i++) { if (test(readFileSync(join(folder, file), 'utf-8'))) return true; await sleep(100) } return false }
const panelNote = (page) => page.evaluate((s) => document.querySelector(`${s} textarea`)?.value ?? null, S)

let browser, server
let log = ''
const stop = (child) => new Promise((resolve) => { if (child.exitCode != null) return resolve(); child.once('exit', resolve); child.kill('SIGTERM') })
try {
  await vt('feedback', TRACK, 'add', '--negative', '--observed', 'The checkout button sits below the fold on a phone.', '--desired', 'Keep it in view at 390 px.')
  await vt('feedback', TRACK, 'add', '--positive', '--observed', 'The receipt email arrives within seconds.', '--desired', 'Keep it that fast.')
  await vt('tick')
  await vt('tick')
  const port = await free()
  server = spawn('python3', ['-m', 'vibetracks.views', 'serve', '--port', String(port)], { cwd: tmp, env, stdio: ['ignore', 'pipe', 'pipe'] })
  server.stdout.on('data', (b) => { log += b }); server.stderr.on('data', (b) => { log += b })
  for (let i = 0; i < 300; i++) { try { if ((await fetch(`http://127.0.0.1:${port}/bundle.json`)).ok) break } catch (e) { /* not up */ } await sleep(100) }
  const URL_ = `http://127.0.0.1:${port}/#/track/${TRACK}?tab=feedback`
  check(Object.keys(notes()).length === 2, `feedback is a folder of two notes (${Object.keys(notes()).join(', ')})`)

  browser = await chromium.launch({ headless: true })
  const context = await browser.newContext({ viewport: { width: 1400, height: 860 } })
  const page = await context.newPage()
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await page.goto(URL_, { waitUntil: 'load' })
  await sheetReady(page)
  await sleep(500)

  const before = notes()
  const fold = fileWith('below the fold'), receipt = fileWith('receipt email')
  // ---------------------------------------- a click opens the panel on that cell
  check(await page.locator(S).count() === 0 || !(await page.locator(S).isVisible()), 'no panel before a click')
  await page.locator(`${rowWith('below the fold')} td[data-col="desired"]`).click()
  await page.waitForSelector(`${S} textarea`, { state: 'visible', timeout: 8000 })
  check((await panelNote(page)).trim() === 'Keep it in view at 390 px.', `a click on a Desired cell opens the panel with its raw text ("${(await panelNote(page)).slice(0, 40)}")`)
  check(await page.locator(`${V} td.dv-cs-on`).count() === 1, 'the cell it is on is marked')
  check(JSON.stringify(notes()) === JSON.stringify(before), 'opening it wrote nothing')
  await page.evaluate((s) => { const el = document.querySelector(s); window.__hid = 0; new MutationObserver(() => { if (el.hidden) window.__hid++ }).observe(el, { attributes: true, attributeFilter: ['hidden'] }) }, S)
  const room = await page.evaluate((v) => { const st = document.querySelector(`${v} .dv-stage`).getBoundingClientRect(), p = document.querySelector(`${v} .dv-cellsheet`).getBoundingClientRect(); return st.right <= p.left + 1 }, V)
  check(room, 'the table gives up the width the panel takes')

  // ---------------------------------------- a click on a cell in another row: the panel follows, never closes
  await page.locator(`${rowWith('receipt email')} td[data-col="observed"]`).click()
  await page.waitForFunction((s) => document.querySelector(`${s} textarea`).value.includes('receipt email'), S, { timeout: 8000 })
  check((await panelNote(page)).includes('The receipt email arrives within seconds.'), 'a click on a cell in another row moves the panel to it')
  check(await page.evaluate(() => window.__hid) === 0 && await page.locator(S).isVisible(), 'the panel did not close on the way')
  check(await page.locator(`${V} td.dv-cs-on`).count() === 1 && await page.locator(`${rowWith('receipt email')} td.dv-cs-on[data-col="observed"]`).count() === 1, 'the mark moved with it')
  check(JSON.stringify(notes()) === JSON.stringify(before), 'moving without typing wrote nothing')

  // ---------------------------------------- type, wait: that section's bytes changed, and no others
  await page.locator(`${S} textarea`).press('Control+End')
  await page.keyboard.type(' Typed in the panel.')
  check(!readFileSync(join(folder, receipt), 'utf-8').includes('Typed in the panel.'), 'nothing is written while the keys are still coming')
  const saved = await waitFile(receipt, (t) => t.includes('Typed in the panel.'), 10000)
  check(saved, 'type, wait: the note on disk changed')
  const now = notes()
  const was = before[receipt]
  const expected = was.replace('The receipt email arrives within seconds.', 'The receipt email arrives within seconds. Typed in the panel.')
  // the note's own bookkeeping (an `edited` stamp, if vt writes one) is allowed to move; its sections are not
  const sections = (t) => t.split(/^---\n[\s\S]*?\n---\n/m).pop()
  check(sections(now[receipt]) === sections(expected), `only that section's bytes changed (${JSON.stringify(sections(now[receipt]).slice(0, 90))})`)
  check(now[fold] === before[fold], 'the other note is byte for byte the same')
  check((await page.locator(`${S} .dv-cs-state`).innerText()) === 'Saved', 'the panel says Saved')

  // ---------------------------------------- a change made elsewhere while a draft is open: refused, nothing lost
  const theirs = readFileSync(join(folder, receipt), 'utf-8').replace('Typed in the panel.', 'Edited in Obsidian.')
  await page.locator(`${S} textarea`).press('Control+End')
  await page.keyboard.type(' My draft.')
  writeFileSync(join(folder, receipt), theirs)
  await page.waitForFunction((s) => document.querySelector(`${s} .dv-ed-msg`).textContent.length > 0, S, { timeout: 15000 })
  await sleep(1200)
  const msg = await page.locator(`${S} .dv-ed-msg`).innerText()
  check(/changed/.test(msg), `a stale edit is refused with a message: "${msg.slice(0, 110)}"`)
  check(readFileSync(join(folder, receipt), 'utf-8') === theirs, 'the file keeps the change made elsewhere')
  check((await panelNote(page)).endsWith('My draft.'), 'the draft stays in the panel')
  check(await page.locator(`${S} [data-cs-act]`).count() === 2, 'the two ways out are offered: Use theirs, Keep mine')
  await page.locator(`${S} [data-cs-act=theirs]`).click()
  // WHY a wait: the page's row is the last bundle's; the file changed a moment ago, and the clean panel follows the next push
  await page.waitForFunction((s) => document.querySelector(`${s} textarea`).value.includes('Edited in Obsidian.'), S, { timeout: 15000 }).catch(() => {})
  check((await panelNote(page)).includes('Edited in Obsidian.') && !(await panelNote(page)).includes('My draft.'), `Use theirs takes the file and drops the draft (${JSON.stringify((await panelNote(page)).slice(-60))})`)

  // ---------------------------------------- the panel drags and keeps its width across a reload
  const w0 = await page.evaluate((s) => document.querySelector(s).getBoundingClientRect().width, S)
  const h = await page.evaluate((s) => { const r = document.querySelector(`${s} + .dv-splitter`).getBoundingClientRect(); return { x: r.x + r.width / 2, y: r.y + r.height / 2 } }, S)
  await page.mouse.move(h.x, h.y); await page.mouse.down(); await page.mouse.move(h.x - 120, h.y, { steps: 8 }); await page.mouse.up()
  await sleep(300)
  const w1 = await page.evaluate((s) => document.querySelector(s).getBoundingClientRect().width, S)
  check(Math.abs(w1 - w0 - 120) <= 3, `dragging its edge widens it by the drag (${Math.round(w0)} -> ${Math.round(w1)})`)
  await page.reload({ waitUntil: 'load' })
  await sheetReady(page)
  await sleep(500)
  await page.locator(`${rowWith('below the fold')} td[data-col="observed"]`).click()
  await page.waitForSelector(`${S} textarea`, { state: 'visible', timeout: 8000 })
  await sleep(300)
  const w2 = await page.evaluate((s) => document.querySelector(s).getBoundingClientRect().width, S)
  check(Math.abs(w2 - w1) <= 2, `its width comes back after a reload (${Math.round(w1)} -> ${Math.round(w2)})`)
  await page.locator(`${S} textarea`).press('Escape')
  await sleep(300)
  check(!(await page.locator(S).isVisible()), 'Esc closes the panel')
  check(errors.length === 0, `no page errors${errors.length ? `: ${errors[0]}` : ''}`)
  await context.close()
} catch (e) {
  check(false, `${e.message}`)
  if (server && process.env.VT_DEBUG) console.log(log.split('\n').filter((l) => !l.includes('" 200') && !l.includes('" 304')).slice(-14).join('\n'))
} finally {
  if (browser) await browser.close()
  if (server) await stop(server)
  rmSync(tmp, { recursive: true, force: true })
}
console.log(failures ? `FAIL ${NAME}: ${failures}` : `PASS ${NAME}`)
process.exit(failures ? 1 : 0)
