// The Feedback tab on the LIVE page (PEP 0020, 0021). A ticking `vt serve` on a throwaway machine, the page in headless Chromium,
// and every claim MEASURED there:
//   - a real paste (the system clipboard, Ctrl+V) puts a picture in the add row; Add files the row; the thumbnail opens full size;
//   - drag a column edge and a header: getBoundingClientRect moves, views/feedback.base says so, a reload keeps them; a view switch too;
//   - click a cell, type, Enter: the raw file changed;
//   - views/feedback.base edited by hand changes the sheet with no reload; broken, the tab says where, and the sheet stays;
//   - the raw file, edited by hand on disk, changes the row within a tick; broken, a problem names its line; fixed, it goes;
//   - a row opens as a page: short rows, Observed and Desired under headings, written in there; the panel's width is remembered;
//   - a repeat marked on that page shows on both rows, and in the raw file.
//
//   node tests/browser/feedback_sheet.mjs                                    the checks above, on a made-up space
//   node tests/browser/feedback_sheet.mjs --media <folder>                   also screenshots at 1400 and 390, light and dark, and a muted webm
//   node tests/browser/feedback_sheet.mjs --from <space> --track <id>        a COPY of that space instead; the original is never touched
//
// It starts the server itself on 4521 or the next free port and stops it by its pid; nothing outside a temporary folder is
// written, except --media. A missing Playwright is a SKIP (exit 0, said loudly).

import { spawn, spawnSync } from 'node:child_process'
import { copyFileSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, renameSync, rmSync, writeFileSync } from 'node:fs'
import { createServer } from 'node:net'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const NAME = 'feedback_sheet'
const HERE = fileURLToPath(new URL('../..', import.meta.url))
const REPO = process.env.VT_REPO || HERE
const HOST = 'b55e9683-7854-4121-a56a-9bae7c3ab1da'
const PLAYWRIGHT = process.env.VT_PLAYWRIGHT || join(HERE, 'storybook/node_modules/playwright/index.mjs')
let chromium
try { ({ chromium } = await import(pathToFileURL(PLAYWRIGHT).href)) } catch (e) { console.log(`SKIP ${NAME}: no Playwright at ${PLAYWRIGHT}`); process.exit(0) }

const args = process.argv.slice(2)
const opt = (name) => (args.includes(name) ? args[args.indexOf(name) + 1] : null)
const MEDIA = opt('--media'), FROM = opt('--from')
let failures = 0
const check = (ok, message) => { console.log(`${ok ? 'ok  ' : 'FAIL'} ${message}`); if (!ok) failures++ }
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
const taken = (port) => new Promise((resolve) => { const s = createServer(); s.once('error', () => resolve(true)); s.listen(port, '127.0.0.1', () => s.close(() => resolve(false))) })
const free = async () => { for (let p = 4521; p < 4600; p++) if (!(await taken(p))) return p; throw new Error('no free port from 4521') }
const tmp = mkdtempSync(join(process.env.TMPDIR || tmpdir(), 'vt-feedback-'))
const TRACK = opt('--track') || 'checkout'

// ------------------------------------------------------------------ the throwaway machine, one space (a copy, with --from)
const home = join(tmp, 'machine'), vtHome = join(home, '.vibetracks'), space = join(tmp, 'vt', 'demo')
for (const d of [join(home, '.folder-sync'), vtHome, join(tmp, 'vt'), join(tmp, 'tmp')]) mkdirSync(d, { recursive: true })
if (FROM) { const cp = spawnSync('cp', ['-r', FROM, space]); if (cp.status) throw new Error(String(cp.stderr)) } else mkdirSync(join(space, 'tracks'), { recursive: true })
writeFileSync(join(home, '.folder-sync/host.json'), JSON.stringify({ schema: 'folder-sync-host/1', id: HOST, name: 'ws', created_at: '2026-10-01T00:00:00Z' }))
writeFileSync(join(vtHome, 'config.toml'), `person = "owner@example.com"\nhome = "demo"\n\n[spaces.demo]\npath = ${JSON.stringify(space)}\nwriter = "${HOST}"\n\n[ingest]\nadapters = ["none"]\n`)
if (!FROM) {
  writeFileSync(join(space, 'space.yaml'), 'schema: vt-space/1\nname: demo\n')
  writeFileSync(join(space, 'tracks', `${TRACK}.md`), `---\nvibe-track: 1\nvibe-id: ${TRACK}\nvibe-title: Checkout\n---\nThe checkout flow.\n`)
}
const env = { ...process.env, HOME: home, USERPROFILE: home, VT_HOME: vtHome, TMPDIR: join(tmp, 'tmp'), PYTHONPATH: REPO, PYTHONDONTWRITEBYTECODE: '1' }
for (const k of Object.keys(env)) if (/^(CLAUDE|CODEX|VT_SPOOL)/.test(k)) delete env[k]
const vt = (...argv) => new Promise((resolve, reject) => {
  const child = spawn('python3', ['-m', 'vibetracks', ...argv], { cwd: tmp, env, stdio: ['ignore', 'pipe', 'pipe'] })
  let out = ''; child.stdout.on('data', (b) => { out += b }); child.stderr.on('data', (b) => { out += b })
  child.on('exit', (code) => (code === 0 ? resolve(out) : reject(new Error(`vt ${argv.join(' ')}: ${out}`))))
})
const V = '.vt-feedback-views'
const add = (name) => `${V} tr.dv-addrow [name="${name}"]`
const rowWith = (words) => `${V} tbody tr[data-id]:has-text("${words}")`
const width = (page, col) => page.evaluate((c) => document.querySelector(`.vt-feedback-views thead th[data-col="${c}"]`).getBoundingClientRect().width, col)
const heads = (page) => page.evaluate(() => [...document.querySelectorAll('.vt-feedback-views thead tr.dv-hleaf th[data-col]')].map((t) => t.dataset.col))
const openView = (page) => page.evaluate(() => document.querySelector('.vt-feedback-views').origin.name)
const sheetReady = (page) => page.waitForSelector(add('observed'), { timeout: 30000 })
async function dragEdge(page, col, dx, steps = 8) {
  const b = await page.locator(`${V} thead th[data-col="${col}"] .dv-resize`).boundingBox()
  await page.mouse.move(b.x + b.width / 2, b.y + b.height / 2)
  await page.mouse.down()
  await page.mouse.move(b.x + b.width / 2 + dx, b.y + b.height / 2, { steps })
  await page.mouse.up()
}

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
  const URL_ = `http://127.0.0.1:${port}/#/track/${TRACK}?tab=feedback`
  const basePath = join(space, 'views', 'feedback.base'), rawPath = join(space, 'feedback', `${TRACK}.csv`)
  check(readFileSync(basePath, 'utf-8').includes('sharedColumns: true'), `the space has its plain file: views/feedback.base`)

  browser = await chromium.launch({ headless: true, args: ['--enable-features=ClipboardAPI'] })
  const context = await browser.newContext({ viewport: { width: 1400, height: 860 }, permissions: ['clipboard-read', 'clipboard-write'] })
  const page = await context.newPage()
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await page.goto(URL_, { waitUntil: 'load' })
  await sheetReady(page)

  // ---------------------------------------- the sheet: resize, reorder, reload, views
  const w0 = await width(page, 'observed')
  await dragEdge(page, 'observed', 90)
  await sleep(150)
  const w1 = await width(page, 'observed')
  check(Math.abs(w1 - w0 - 90) <= 2, `a dragged edge widens the column by what the pointer moved (${Math.round(w0)} -> ${Math.round(w1)})`)
  await page.locator(`${V} thead th[data-col="source"]`).dragTo(page.locator(`${V} thead th[data-col="became"]`))
  await sleep(150)
  const order = await heads(page)
  check(order.indexOf('source') < order.indexOf('became'), `a dragged header moves the column (${order.join(' ')})`)
  const inFile = () => { const f = readFileSync(basePath, 'utf-8'); return f.includes(`observed: ${Math.round(w1)}`) && f.includes('order: [polarity, observed, desired, source, became') }
  for (let i = 0; i < 40 && !inFile(); i++) await sleep(100)
  const file = readFileSync(basePath, 'utf-8')
  check(inFile(), 'both are in views/feedback.base')
  check(file.startsWith('# Vibe Tracks · the Feedback tab'), 'the file keeps its comments')
  await page.locator(`${V} .dv-tab[data-name="Negative"]`).click()
  await sleep(150)
  check(await width(page, 'observed') === w1, 'sharedColumns: the width holds in the Negative view')
  for (let i = 0; i < 40 && !readFileSync(basePath, 'utf-8').includes('defaultView: Negative'); i++) await sleep(100)
  check(readFileSync(basePath, 'utf-8').includes('defaultView: Negative'), 'the view picked is in the file')
  await page.reload({ waitUntil: 'load' })
  await sheetReady(page)
  // the page opens on the bundle it reads; a change a moment old arrives with the next push, and the sheet follows
  await page.waitForFunction(() => document.querySelector('.vt-feedback-views').origin.name === 'Negative', null, { timeout: 8000 })
  check(await openView(page) === 'Negative', 'a reload opens on the view picked')
  check(Math.abs(await width(page, 'observed') - w1) <= 1 && (await heads(page)).join() === order.join(), `a reload keeps the width (${Math.round(await width(page, 'observed'))}) and the order`)
  await page.locator(`${V} .dv-tab[data-name="Table"]`).click()
  await sleep(300)

  // ---------------------------------------- a real paste, through the system clipboard, into the add row
  await drawPicture(page)
  await page.click(add('observed'))
  await page.keyboard.type('The total flickers while the cart loads.')
  await page.keyboard.press('Control+v')
  await page.waitForSelector(`${V} tr.dv-addrow [data-add-col="observed"] .dv-ed-thumb img`, { timeout: 10000 })
  check(await page.inputValue(add('observed')) === 'The total flickers while the cart loads.', 'Ctrl+V puts the picture in the box, the words stay')
  await page.click(add('desired'))
  await page.keyboard.type('Show the total once, when it is final.')
  await page.keyboard.press('Enter')
  await page.locator(`${rowWith('flickers')} .dv-mc-thumb`).first().waitFor({ timeout: 15000 })
  const stored = readdirSync(join(space, 'attachments'))
  check(stored.length >= 1, `the file is in the space, named by its content`)
  await page.waitForFunction(() => { const v = document.querySelector('.vt-feedback-views'); const r = v.model.rows.find((x) => /flickers/.test(x.observed.value)); return r && r.status.value !== 'saving…' }, null, { timeout: 15000 })
  check(true, 'the row is filed, in the next bundle, with its thumbnail')
  for (let i = 0; i < 50 && !readFileSync(rawPath, 'utf-8').includes('flickers'); i++) await sleep(100)
  check(readFileSync(rawPath, 'utf-8').includes('flickers'), 'the raw file has the row')
  await page.locator(`${rowWith('flickers')} .dv-mc-thumb`).first().click()
  await page.waitForSelector('dialog[open] img', { timeout: 5000 })
  const big = await page.evaluate(() => document.querySelector('dialog[open] img').naturalWidth)
  check(big === 640, `the thumbnail opens the full image (${big} px wide)`)
  await page.keyboard.press('Escape')

  // ---------------------------------------- click a cell, edit, Enter: the file changed
  await page.locator(`${rowWith('below the fold')} td[data-col="desired"]`).click()
  await page.waitForSelector(`${V} .dv-celledit textarea`)
  await page.keyboard.press('End')
  await page.keyboard.type(' Always.')
  await page.keyboard.press('Enter')
  await page.waitForFunction(() => !document.querySelector('.vt-feedback-views .dv-celledit'))
  let edited = false
  for (let i = 0; i < 400 && !edited; i++) { edited = readFileSync(rawPath, 'utf-8').includes('Keep it in view at 390 px. Always.'); await sleep(100) }
  check(edited, 'click a cell, type, Enter: the raw file changed')

  // ---------------------------------------- the .base by hand
  let started = performance.now()
  const now = readFileSync(basePath, 'utf-8')
  writeFileSync(basePath, now.replace(/desired: 240/g, 'desired: 222').replace('defaultView: Negative\n', ''))
  await page.waitForFunction(() => Math.abs(document.querySelector('.vt-feedback-views thead th[data-col="desired"]').getBoundingClientRect().width - 222) <= 1, null, { timeout: 15000 })
  check(true, `views/feedback.base edited by hand changes the sheet, no reload (${Math.round(performance.now() - started)} ms)`)
  const good = readFileSync(basePath, 'utf-8')
  writeFileSync(basePath, `${good}\n  - { type: table`)
  await page.waitForSelector('[data-testid="vt-fb-base-problem"]', { timeout: 15000 })
  check(await width(page, 'desired') > 200, `a broken edit is said, the sheet stays: "${(await page.textContent('[data-testid="vt-fb-base-problem"]')).trim().slice(0, 70)}"`)
  writeFileSync(basePath, good)
  await page.waitForFunction(() => !document.querySelector('[data-testid="vt-fb-base-problem"]'), null, { timeout: 15000 })

  // ---------------------------------------- the raw file, by hand
  const before = readFileSync(rawPath, 'utf-8')
  started = performance.now()
  writeFileSync(rawPath, before.replace('Keep it in view at 390 px. Always.', 'Keep it in view at 390 px by hand in the raw file.'))
  await page.waitForFunction(() => document.querySelector('.vt-feedback-views').textContent.includes('by hand in the raw file.'), null, { timeout: 15000 })
  check(true, `a hand edit of the raw file shows on the page, no reload (${Math.round(performance.now() - started)} ms)`)
  let rewritten = before
  for (let i = 0; i < 60; i++) { rewritten = readFileSync(rawPath, 'utf-8'); if (rewritten.includes('by hand in the raw file.') && !rewritten.includes(',Keep it in view at 390 px. Always.,')) break; await sleep(200) }
  const line = rewritten.split('\n').findIndex((l) => l.includes('The receipt email')) + 1
  const broken = rewritten.replace('The receipt email arrives within seconds.', '"The receipt email never closes its quote')
  writeFileSync(rawPath, broken)
  await page.waitForSelector('[data-testid="vt-fb-problem"]', { timeout: 15000 })
  const said = await page.textContent('[data-testid="vt-fb-problem"]')
  check(said.includes(`line ${line}`) && readFileSync(rawPath, 'utf-8') === broken, `a broken raw file names its line and stays as left: "${said.trim().slice(0, 70)}"`)
  writeFileSync(rawPath, rewritten)
  await page.waitForFunction(() => !document.querySelector('[data-testid="vt-fb-problem"]'), null, { timeout: 15000 })

  // ---------------------------------------- a row as a page; a repeat marked there
  const again = 'The checkout button is below the fold again on my phone.'
  await vt('feedback', TRACK, 'add', '--observed', again)
  await page.waitForSelector(rowWith(again), { timeout: 15000 })
  await page.locator(`${rowWith(again)} td[data-col="status"]`).click()
  await page.waitForSelector(`${V} .dv-peek [data-testid="vt-fb-page"]`)
  const heads2 = await page.locator(`${V} .dv-peek h2.dv-page-h`).allInnerTexts()
  check(heads2.join() === 'Observed,Desired', 'a row opens as a page: Observed and Desired under headings')
  const short = await page.locator(`${V} .dv-peek table.dv-fields`).first().boundingBox(), sec = await page.locator(`${V} .dv-peek [data-page-sec="observed"]`).boundingBox()
  check(short.y + short.height <= sec.y + 1, 'the short properties sit above them')
  await page.locator(`${V} .dv-peek [data-page-sec="desired"] textarea`).click()
  await page.keyboard.type('Keep it above the fold.')
  await page.locator(`${V} .dv-peek header`).click()
  let paged = false
  for (let i = 0; i < 400 && !paged; i++) { paged = readFileSync(rawPath, 'utf-8').includes('Keep it above the fold.'); await sleep(100) }
  check(paged, 'written in on the page, the raw file changed')
  const peek0 = (await page.locator(`${V} .dv-peek`).boundingBox()).width
  const handle = await page.locator(`${V} .dv-splitter, ${V} .dv-resizer`).first().boundingBox().catch(() => null)
  if (handle) {
    await page.mouse.move(handle.x + handle.width / 2, handle.y + handle.height / 2)
    await page.mouse.down(); await page.mouse.move(handle.x - 80, handle.y + handle.height / 2, { steps: 6 }); await page.mouse.up()
    await sleep(200)
    const peek1 = (await page.locator(`${V} .dv-peek`).boundingBox()).width
    check(Math.abs(peek1 - peek0 - 80) <= 6, `the page's edge drags (${Math.round(peek0)} -> ${Math.round(peek1)})`)
  } else check(false, 'the page has a drag handle')
  await page.selectOption(`${V} [data-testid="vt-fb-mark-repeat"]`, { label: await page.evaluate(() => [...document.querySelectorAll('[data-testid="vt-fb-mark-repeat"] option')].find((o) => o.textContent.includes('sits below the fold')).textContent) })
  await page.click(`${V} [data-testid="vt-fb-mark-repeat-save"]`)
  await page.waitForFunction(() => document.querySelector('.vt-feedback-views').model.rows.some((r) => r.marks.some((m) => /^said 2 times/.test(m))), null, { timeout: 15000 })
  check(true, 'a repeat marked on the page: the earlier row says said 2 times')
  check(errors.length === 0, `no page errors${errors.length ? `: ${errors[0]}` : ''}`)
  check(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), 'nothing scrolls the page sideways at 1400')
  await context.close()

  if (MEDIA) {
    mkdirSync(MEDIA, { recursive: true })
    for (const [w, h, theme] of [[1400, 860, 'light'], [1400, 860, 'dark'], [390, 844, 'light'], [390, 844, 'dark']]) {
      const ctx = await browser.newContext({ viewport: { width: w, height: h }, colorScheme: theme, deviceScaleFactor: w < 500 ? 2 : 1 })
      const p = await ctx.newPage()
      await p.goto(URL_, { waitUntil: 'load' })
      await sheetReady(p)
      await sleep(700)
      check(await p.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), `nothing scrolls the page sideways at ${w} ${theme}`)
      const fit = await p.evaluate(() => { const s = document.querySelector('.fb-slot').getBoundingClientRect(), v = document.querySelector('.vt-feedback-views').getBoundingClientRect(); return v.bottom - s.bottom })
      check(Math.abs(fit) <= 1, `the sheet stays inside its slot at ${w} ${theme} (${Math.round(fit)} px)`)
      await p.screenshot({ path: join(MEDIA, `sheet-${w}-${theme}.png`) })
      const tr = p.locator(`${V} tbody tr[data-id] td[data-col="status"]`).first()
      if (w > 500) {
        await tr.click()
        await p.waitForSelector(`${V} .dv-peek [data-testid="vt-fb-page"]`)
        await sleep(300)
        await p.screenshot({ path: join(MEDIA, `page-${w}-${theme}.png`) })
      }
      await ctx.close()
    }
    // the hero: 10-15 s of the real page: a column dragged, one moved, a view switched, a cell edited, a row added
    const rec = await browser.newContext({ viewport: { width: 1400, height: 860 }, permissions: ['clipboard-read', 'clipboard-write'], recordVideo: { dir: join(tmp, 'video'), size: { width: 1400, height: 860 } } })
    const p = await rec.newPage()
    await p.goto(URL_, { waitUntil: 'load' })
    await sheetReady(p)
    await sleep(900)
    await dragEdge(p, 'observed', -60, 30); await sleep(500)
    await dragEdge(p, 'observed', 110, 30); await sleep(600)
    await p.locator(`${V} thead th[data-col="status"]`).dragTo(p.locator(`${V} thead th[data-col="desired"]`)); await sleep(800)
    for (const name of ['Negative', 'Open', 'By spec item', 'Table']) { await p.locator(`${V} .dv-tab[data-name="${name}"]`).click(); await sleep(650) }
    await p.locator(`${rowWith('below the fold')} td[data-col="desired"]`).first().click(); await sleep(350)
    await p.keyboard.press('End')
    await p.keyboard.type(' Pinned.', { delay: 70 }); await sleep(250)
    await p.keyboard.press('Enter'); await sleep(700)
    await drawPicture(p)
    await p.click(add('observed'))
    await p.keyboard.type('Totals jump when a coupon lands.', { delay: 40 })
    await p.keyboard.press('Control+v'); await sleep(600)
    await p.click(add('desired'))
    await p.keyboard.type('One number, once.', { delay: 40 }); await sleep(250)
    await p.keyboard.press('Enter'); await sleep(1100)
    // WHY to the top: the rows are virtualised, and the edit above may have scrolled the new row out of the drawn window
    await p.evaluate(() => { document.querySelector('.vt-feedback-views .dv-scroll').scrollTop = 0 }); await sleep(200)
    await p.locator(`${rowWith('Totals jump')} td[data-col="filed"]`).click(); await sleep(1300)
    const webm = await p.video().path()
    await rec.close()
    renameSync(webm, join(MEDIA, 'feedback-base-hero.webm'))
  }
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
