// The Feedback tab on the LIVE page (PEP 0020). A ticking `vt serve` on a throwaway machine, the page in headless Chromium,
// and every claim MEASURED there:
//   - a real paste (the system clipboard, Ctrl+V) puts a picture in a box; Add files the row; the thumbnail opens full size;
//   - the raw file, edited by hand on disk, changes the row on the page within a tick, with no reload;
//   - a broken hand edit shows a problem naming its line, the file stays as it was left, the row stays;
//   - fixed, the problem goes;
//   - a repeat marked on the page shows on both rows, and in the raw file.
//
//   node tests/browser/feedback_media.mjs                         the checks above
//   node tests/browser/feedback_media.mjs --media <folder>        also screenshots at 1400 and 390, and a muted webm
//
// It starts the server itself and stops it by its pid; nothing outside a temporary folder is written, except --media.
// A missing Playwright is a SKIP (exit 0, said loudly).

import { spawn } from 'node:child_process'
import { copyFileSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, renameSync, rmSync, writeFileSync } from 'node:fs'
import { createServer } from 'node:net'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const NAME = 'feedback_media'
const HERE = fileURLToPath(new URL('../..', import.meta.url))
const REPO = process.env.VT_REPO || HERE
const HOST = 'b55e9683-7854-4121-a56a-9bae7c3ab1da'
const PLAYWRIGHT = process.env.VT_PLAYWRIGHT || join(HERE, 'storybook/node_modules/playwright/index.mjs')
let chromium
try { ({ chromium } = await import(pathToFileURL(PLAYWRIGHT).href)) } catch (e) { console.log(`SKIP ${NAME}: no Playwright at ${PLAYWRIGHT}`); process.exit(0) }

const args = process.argv.slice(2)
const MEDIA = args.includes('--media') ? args[args.indexOf('--media') + 1] : null
let failures = 0
const check = (ok, message) => { console.log(`${ok ? 'ok  ' : 'FAIL'} ${message}`); if (!ok) failures++ }
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
const free = () => new Promise((resolve) => { const s = createServer(); s.listen(0, '127.0.0.1', () => { const p = s.address().port; s.close(() => resolve(p)) }) })
const tmp = mkdtempSync(join(process.env.TMPDIR || tmpdir(), 'vt-feedback-'))
const TRACK = 'checkout'

// ------------------------------------------------------------------ the throwaway machine, one space, one track
const home = join(tmp, 'machine'), vtHome = join(home, '.vibetracks'), space = join(tmp, 'vt', 'demo')
for (const d of [join(home, '.folder-sync'), vtHome, join(space, 'tracks'), join(tmp, 'tmp')]) mkdirSync(d, { recursive: true })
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

/** A picture worth pasting: drawn in the page itself, a PNG of a checkout total. */
const drawPicture = async (page) => page.evaluate(async () => {
  const c = document.createElement('canvas'); c.width = 640; c.height = 360
  const g = c.getContext('2d')
  g.fillStyle = '#f4f1ea'; g.fillRect(0, 0, 640, 360)
  g.fillStyle = '#1f1e1c'; g.font = '600 34px sans-serif'; g.fillText('Order total', 40, 90)
  g.font = '500 64px sans-serif'; g.fillStyle = '#b4412f'; g.fillText('$ 48.20  $ 51.97', 40, 200)
  g.font = '24px sans-serif'; g.fillStyle = '#555'; g.fillText('the total flickers while the cart loads', 40, 280)
  const blob = await new Promise((r) => c.toBlob(r, 'image/png'))
  await navigator.clipboard.write([new ClipboardItem({ 'image/png': blob })])
})

let browser, server
let log = ''
const serverLog = () => log
const stop = (child) => new Promise((resolve) => { if (child.exitCode != null) return resolve(); child.once('exit', resolve); child.kill('SIGTERM') })
try {
  await vt('feedback', TRACK, 'add', '--negative', '--observed', 'The checkout button sits below the fold on a phone.', '--desired', 'Keep it in view at 390 px.')
  await vt('feedback', TRACK, 'add', '--positive', '--observed', 'The receipt email arrives within seconds.')
  await vt('tick')
  await vt('tick')
  const port = await free()
  server = spawn('python3', ['-m', 'vibetracks.views', 'serve', '--port', String(port)], { cwd: tmp, env, stdio: ['ignore', 'pipe', 'pipe'] })
  server.stdout.on('data', (b) => { log += b }); server.stderr.on('data', (b) => { log += b })
  for (let i = 0; i < 300; i++) { try { if ((await fetch(`http://127.0.0.1:${port}/bundle.json`)).ok) break } catch (e) { /* not up */ } await sleep(100) }

  browser = await chromium.launch({ headless: true, args: ['--enable-features=ClipboardAPI'] })
  const video = MEDIA ? { recordVideo: { dir: join(tmp, 'video'), size: { width: 1400, height: 860 } } } : {}
  const context = await browser.newContext({ viewport: { width: 1400, height: 860 }, permissions: ['clipboard-read', 'clipboard-write'], ...video })
  const page = await context.newPage()
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await page.goto(`http://127.0.0.1:${port}/#/track/${TRACK}?tab=feedback`, { waitUntil: 'load' })
  await page.waitForSelector('[data-testid="vt-fb-table"]', { timeout: 30000 })
  const rawPath = join(space, 'feedback', `${TRACK}.csv`)

  // ---------------------------------------- a real paste, through the system clipboard
  await drawPicture(page)
  await page.click('[data-testid="vt-fb-add-observed"]')
  await page.keyboard.type('The total flickers while the cart loads.', { delay: MEDIA ? 16 : 0 })
  await page.keyboard.press('Control+v')
  await page.waitForSelector('[data-fb-box="add"][data-box="observed"] .fb-draft img', { timeout: 10000 })
  check(true, 'Ctrl+V with a picture on the clipboard puts it in the Observed box')
  await sleep(MEDIA ? 500 : 100)
  check(await page.inputValue('[data-testid="vt-fb-add-observed"]') === 'The total flickers while the cart loads.', 'the words stay beside it')
  await page.click('[data-testid="vt-fb-add-desired"]')
  await page.keyboard.type('Show the total once, when it is final.', { delay: MEDIA ? 16 : 0 })
  await sleep(MEDIA ? 250 : 0)
  await page.click('[data-testid="vt-fb-add-save"]')
  const thumb = page.locator('[data-testid="vt-fb-row"]:has-text("flickers") .vt-media-tile')
  await thumb.first().waitFor({ timeout: 15000 })
  await page.waitForFunction(() => { const r = [...document.querySelectorAll('[data-testid="vt-fb-row"]')].find((x) => x.textContent.includes('flickers')); return r && !r.classList.contains('saving') }, null, { timeout: 15000 })
  check(true, 'the row is filed, in the next bundle, with its thumbnail')
  const stored = readdirSync(join(space, 'attachments'))
  check(stored.length === 1 && /^[0-9a-f]{32}\.png$/.test(stored[0]), `one file in the space, named by its content (${stored[0]})`)
  await thumb.first().click()
  await page.waitForSelector('dialog[open] img', { timeout: 5000 })
  const big = await page.evaluate(() => { const i = document.querySelector('dialog[open] img'); return { w: i.naturalWidth, shown: i.getBoundingClientRect().width } })
  check(big.w === 640, `the thumbnail opens the full image (${big.w} px wide, shown at ${Math.round(big.shown)})`)
  await sleep(MEDIA ? 600 : 100)
  if (MEDIA) await page.screenshot({ path: join(tmp, 'lightbox.png') })
  await page.keyboard.press('Escape')

  // ---------------------------------------- the raw file, by hand
  await page.waitForSelector('[data-testid="vt-fb-raw"]', { timeout: 15000 })
  check((await page.textContent('[data-testid="vt-fb-raw"]')).includes(rawPath), 'the tab names the raw file')
  await sleep(MEDIA ? 300 : 0)
  await page.evaluate(() => window.scrollTo(0, 0))
  const before = readFileSync(rawPath, 'utf-8')
  const started = performance.now()
  writeFileSync(rawPath, before.replace('Keep it in view at 390 px.', 'Keep it in view at 390 px by hand in the raw file.'))
  await page.waitForFunction(() => document.body.textContent.includes('by hand in the raw file.'), null, { timeout: 15000 })
  const took = Math.round(performance.now() - started)
  check(took < 12000, `a hand edit of the raw file shows on the page within a tick, no reload (${took} ms)`)
  await sleep(MEDIA ? 800 : 200)

  // ---------------------------------------- a bad hand edit
  await page.waitForFunction(() => !document.querySelector('[data-testid="vt-fb-row"].saving'), null, { timeout: 15000 })
  let rewritten = before
  for (let i = 0; i < 60; i++) { rewritten = readFileSync(rawPath, 'utf-8'); if (rewritten.includes('by hand in the raw file.') && !rewritten.includes(',Keep it in view at 390 px.,')) break; await sleep(200) }
  const line = rewritten.split('\n').findIndex((l) => l.includes('The receipt email')) + 1
  const broken = rewritten.replace('The receipt email arrives within seconds.', '"The receipt email never closes its quote')
  writeFileSync(rawPath, broken)
  await page.waitForSelector('[data-testid="vt-fb-problem"]', { timeout: 15000 })
  const said = await page.textContent('[data-testid="vt-fb-problem"]')
  check(said.includes(`line ${line}`), `a broken edit names its line: "${said.trim()}"`)
  check(readFileSync(rawPath, 'utf-8') === broken, 'the file stays exactly as it was left')
  check((await page.textContent('[data-testid="vt-fb-table"]')).includes('The receipt email arrives within seconds.'), 'the row stays, as last good')
  await sleep(MEDIA ? 900 : 100)
  if (MEDIA) { mkdirSync(MEDIA, { recursive: true }); await page.screenshot({ path: join(MEDIA, 'problem-1400.png') }) }
  writeFileSync(rawPath, rewritten)
  await page.waitForFunction(() => !document.querySelector('[data-testid="vt-fb-problem"]'), null, { timeout: 15000 })
  check(true, 'fixed, the problem goes')

  // ---------------------------------------- a repeat, marked on the page, in the raw file too
  const again = 'The checkout button is below the fold again on my phone.'
  await vt('feedback', TRACK, 'add', '--observed', again)
  await page.waitForFunction((t) => document.body.textContent.includes(t), again, { timeout: 15000 })
  await page.locator(`[data-testid="vt-fb-row"]:has-text("${again}") [data-testid="vt-fb-mark"]`).click()
  await page.selectOption('[data-testid="vt-fb-mark-repeat"]', { label: await page.evaluate(() => [...document.querySelectorAll('[data-testid="vt-fb-mark-repeat"] option')].find((o) => o.textContent.includes('sits below the fold')).textContent) })
  await sleep(MEDIA ? 300 : 0)
  await page.click('[data-testid="vt-fb-mark-repeat-save"]')
  await page.waitForSelector('[data-testid="vt-fb-repeats"]', { timeout: 15000 })
  check((await page.textContent('[data-testid="vt-fb-repeats"]')) === 'said 2 times', 'the earlier row is the anchor: said 2 times')
  check((await page.textContent('[data-testid="vt-fb-repeat-of"]')).startsWith('repeat of fb-'), 'the later row names it')
  check((await page.textContent('[data-testid="vt-fb-rate"]')).includes('25 %'), 'the head says the repeat rate (1 of 4)')
  await sleep(MEDIA ? 900 : 0)
  let inFile = false
  for (let i = 0; i < 50 && !inFile; i++) { inFile = /,fb-[0-9a-f]{8},,,/.test(readFileSync(rawPath, 'utf-8')); await sleep(200) }
  check(inFile, 'the raw file says it too, in repeat_of')
  check(errors.length === 0, `no page errors${errors.length ? `: ${errors[0]}` : ''}`)
  check(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), 'nothing scrolls sideways at 1400')

  if (MEDIA) await page.screenshot({ path: join(MEDIA, 'feedback-1400.png') })

  // ---------------------------------------- the Spec tab's half of Principle #1: a new item from the page, in the raw file
  await page.goto(`http://127.0.0.1:${port}/#/track/${TRACK}?tab=spec`, { waitUntil: 'load' })
  await page.waitForSelector('[data-testid="vt-req-new"]', { timeout: 15000 })
  await page.click('[data-testid="vt-req-new"]')
  await page.fill('[data-testid="vt-req-form-statement"]', 'The total shall show once, when it is final.')
  await page.fill('[data-testid="vt-req-form-source"]', 'Zach, on the Feedback tab')
  await page.click('[data-testid="vt-req-form-save"]')
  await page.waitForSelector('[data-testid="vt-req-row"]', { timeout: 15000 })
  let specFile = ''
  for (let i = 0; i < 50 && !specFile.includes('The total shall show once'); i++) { try { specFile = readFileSync(join(space, 'spec', `${TRACK}.csv`), 'utf-8') } catch (e) { /* not yet */ } await sleep(200) }
  check(specFile.includes('The total shall show once'), 'a spec item added on the page is in the spec raw file')
  if (MEDIA) await page.screenshot({ path: join(MEDIA, 'spec-1400.png') })

  if (MEDIA) {
    copyFileSync(join(tmp, 'lightbox.png'), join(MEDIA, 'lightbox-1400.png'))
    const phone = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 })
    const small = await phone.newPage()
    await small.goto(`http://127.0.0.1:${port}/#/track/${TRACK}?tab=feedback`, { waitUntil: 'load' })
    await small.waitForSelector('[data-testid="vt-fb-table"]', { timeout: 30000 })
    await sleep(800)
    check(await small.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), 'nothing scrolls sideways at 390')
    await small.screenshot({ path: join(MEDIA, 'feedback-390.png'), fullPage: true })
    await phone.close()
  }
  const webm = MEDIA ? await page.video().path() : null
  await context.close()
  if (MEDIA) renameSync(webm, join(MEDIA, 'paste-and-raw-file.webm'))
} catch (e) {
  check(false, `${e.message}`)
  if (server && process.env.VT_DEBUG) {
    console.log(serverLog().split('\n').filter((l) => !l.includes('" 200') && !l.includes('" 304')).slice(-14).join('\n'))
    console.log(readFileSync(join(space, 'feedback', `${TRACK}.csv`), 'utf-8'))
    console.log(JSON.stringify(JSON.parse(readFileSync(join(vtHome, 'bundle/state.json'), 'utf-8')).problems))
    console.log(JSON.stringify(JSON.parse(readFileSync(join(vtHome, 'bundle/state.json'), 'utf-8')).issues.items.map((x) => [x.id, x.desired])))
  }
} finally {
  if (browser) await browser.close()
  if (server) await stop(server)
  rmSync(tmp, { recursive: true, force: true })
}
console.log(failures ? `FAIL ${NAME}: ${failures}` : `PASS ${NAME}`)
process.exit(failures ? 1 : 0)
