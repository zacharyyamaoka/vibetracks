// A field being typed in survives the page's whole re-render, on the LIVE page: app.js's own VT.render, which Storybook's
// harness only mirrors (core.js VT.keptFocus / VT.refocus). The page re-renders every 10 s (the bundle poll) and on any
// late answer, and used to replace the New track dialog's name input mid-typing: focus gone, the rest of the name lost.
// Every claim is MEASURED on the page (document.activeElement, the input's value, caret and selection), never DOM
// presence alone:
//   - a name typed in two halves with VT.render() between them (the poll's own call) arrives whole, the input focused;
//   - the caret and a selection are where they were left;
//   - the parent <select> keeps focus and its choice across the render its change handler asks for.
//
//   node tests/browser/focus_across_render.mjs            (from anywhere; VT_PORT=4816 by default)
//
// It starts `python3 -m vibetracks.views serve` itself over the owner fixture bundle (fixtures/expected/bundle) and stops it
// by its pid; nothing outside a temporary folder is written. A missing Playwright or browser is a SKIP (exit 0, said loudly).

import { spawn } from 'node:child_process'
import { existsSync, mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const NAME = 'focus_across_render'
const REPO = fileURLToPath(new URL('../..', import.meta.url))
const PORT = Number(process.env.VT_PORT || 4816)
const HOST = 'b55e9683-7854-4121-a56a-9bae7c3ab1da'
const PLAYWRIGHT = process.env.VT_PLAYWRIGHT || join(REPO, 'storybook/node_modules/playwright/index.mjs')
if (!existsSync(PLAYWRIGHT)) { console.log(`SKIP ${NAME}: no Playwright at ${PLAYWRIGHT} (set VT_PLAYWRIGHT)`); process.exit(0) }
const { chromium } = await import(pathToFileURL(PLAYWRIGHT).href)

let failures = 0
const check = (ok, message) => { console.log(`${ok ? 'ok  ' : 'FAIL'} ${message}`); if (!ok) failures++ }

const tmp = mkdtempSync(join(tmpdir(), 'vt-focus-'))
const OWNER = join(REPO, 'fixtures/expected/bundle')
const SPACES = { home: join(REPO, 'fixtures/spaces/home'), work: join(REPO, 'fixtures/spaces/work') }

// ------------------------------------------------------------------ vt serve, started and stopped by pid
async function serve(bundle) {
  // the port must be free: an answer from a server this script did not start would be measured instead of ours
  try { await fetch(`http://127.0.0.1:${PORT}/health`); throw new Error(`port ${PORT} already answers: someone else's server (set VT_PORT)`) } catch (e) { if (/already answers/.test(e.message)) throw e }
  const args = ['-m', 'vibetracks.views', 'serve', '--port', String(PORT), '--bundle', bundle, '--space', `home=${SPACES.home}`,
    '--space', `work=${SPACES.work}`, '--person', 'owner@example.com', '--host-id', HOST, '--spool', join(tmp, 'spool'), '--no-tick']
  const child = spawn('python3', args, { cwd: tmp, stdio: ['ignore', 'pipe', 'pipe'],
    env: { ...process.env, PYTHONPATH: REPO, PYTHONDONTWRITEBYTECODE: '1', VT_HOME: join(tmp, 'vthome') } })
  let log = ''
  child.stdout.on('data', (b) => { log += b })
  child.stderr.on('data', (b) => { log += b })
  for (let i = 0; i < 100; i++) {
    if (child.exitCode != null) throw new Error(`vt serve exited: ${log}`)
    try { const r = await fetch(`http://127.0.0.1:${PORT}/health`); if (r.ok && child.exitCode == null) return child } catch (e) { /* not up yet */ }
    await new Promise((r) => setTimeout(r, 100))
  }
  child.kill('SIGTERM')
  throw new Error(`vt serve did not answer on ${PORT}: ${log}`)
}
const stop = (child) => new Promise((resolve) => { if (child.exitCode != null) return resolve(); child.once('exit', resolve); child.kill('SIGTERM') })

let browser, server
try {
  browser = await chromium.launch({ headless: true })
  server = await serve(OWNER)
  const errors = []
  const context = await browser.newContext({ viewport: { width: 1400, height: 900 } })
  const page = await context.newPage()
  page.on('pageerror', (e) => errors.push(e.message))
  await page.goto(`http://127.0.0.1:${PORT}/`, { waitUntil: 'load' })
  await page.waitForSelector('#vt-home[data-ready="1"]', { timeout: 15000 })

  await page.locator('[data-testid="vt-side-newtrack"]').click()
  const name = page.locator('[data-nt="name"]')
  await name.waitFor({ timeout: 15000 })
  await name.click()
  await page.keyboard.type('Wrist ')
  // the poll's own call, with the caret in the middle: a selection of "ri"
  await name.evaluate((el) => el.setSelectionRange(1, 3))
  await page.evaluate(() => window.VT.render())
  const mid = await page.evaluate(() => {
    const el = document.activeElement
    return { is: el && el.dataset && el.dataset.nt, value: el && el.value, range: el && [el.selectionStart, el.selectionEnd] }
  })
  check(mid.is === 'name' && mid.value === 'Wrist ', `the name input still has focus after the render, holding "${mid.value}"`)
  check(mid.range && mid.range[0] === 1 && mid.range[1] === 3, `its selection is where it was left (${mid.range})`)
  await name.evaluate((el) => el.setSelectionRange(6, 6))
  await page.evaluate(() => window.VT.render())
  await page.keyboard.type('camera')   // into whatever has focus: the render must not have taken it
  const done = await page.evaluate(() => ({
    value: document.querySelector('[data-nt="name"]').value,
    focused: document.activeElement === document.querySelector('[data-nt="name"]'),
    command: document.querySelector('[data-testid="vt-newtrack-command"]').textContent,
  }))
  check(done.value === 'Wrist camera' && done.focused, `a name typed in two halves a render apart arrives whole and focused ("${done.value}")`)
  check(/ wrist-camera --title "Wrist camera"\n?$/.test(done.command), `the command follows it: ${JSON.stringify(done.command)}`)

  // the parent select: a real choice, then the render its change handler asks for
  await page.locator('[data-testid="vt-newtrack-parent"]').focus()
  const options = await page.locator('[data-testid="vt-newtrack-parent"] option').evaluateAll((os) => os.map((o) => o.value).filter(Boolean))
  check(options.length > 0, `the parent select lists tracks (${options.length})`)
  await page.locator('[data-testid="vt-newtrack-parent"]').selectOption(options[0])
  const parent = await page.evaluate(() => {
    const el = document.querySelector('[data-testid="vt-newtrack-parent"]')
    return { focused: document.activeElement === el, value: el.value }
  })
  check(parent.focused && parent.value === options[0], `the parent select keeps focus and its choice across the render (${parent.value})`)
  check(errors.length === 0, `no page errors${errors.length ? ': ' + errors.join(' | ') : ''}`)
  await context.close()
} finally {
  if (server) await stop(server)
  if (browser) await browser.close()
  rmSync(tmp, { recursive: true, force: true })
}
console.log(failures ? `${NAME}: FAIL (${failures})` : `${NAME}: PASS`)
process.exit(failures ? 1 : 0)
