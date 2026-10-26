// Test history views, measured (docs/peps/0012 §4–§5). FROZEN: the lane V builder may not edit this file.
//
//   node tests/browser/history_views.mjs          (from anywhere; VT_PORT=4861 by default, inside 4860-4869)
//
// Zach, 2026-10-25: "Lets add v1 … can be there on The Spec. We can also have the v4 commit ledger … just a view over
// that data." It starts `python3 -m vibetracks.views serve` over the owner fixture bundle (fixtures/expected/bundle),
// whose spec track `t-history` points at a history_grid.json that must equal the frozen view fixture
// tests/fixtures/history/history_grid.json (12 first-parent commits; test_configured_kinematic_pick red from the 9th,
// last green the 7th, the 8th never ran; a flaky collision test; the 3rd commit an infra error). Then, with real clicks
// and getBoundingClientRect (never DOM presence alone):
//   1. the Spec tab offers a "History" view, and it draws 12 commit columns in first-parent order, oldest → newest;
//   2. clicking the red cell of test_configured_kinematic_pick at the 9th commit opens the peek, and the peek names
//      the first red (09aaaaa) and the last green (07aaaaa);
//   3. the flaky cell's colour differs from both a fail cell's and a pass cell's;
//   4. the parent track `t-history-parent` has a Commits tab whose "first bad commit" chip sits inside the 9th
//      commit's row;
//   5. no control in either view is dead: every cell click opens the peek, and the Commits tab's rows are on screen.
// View contract (data-testid): vt-spec-health, vt-spec-health-chip[data-kpi][data-value][data-n], vt-spec-history, vt-history-col[data-sha], vt-history-cell[data-sha][data-test]
// [data-state], vt-commit-ledger, vt-ledger-row[data-sha], vt-first-bad. Every server it starts is stopped by its pid.
// A missing Playwright or browser is a SKIP (exit 0, said loudly), never a pass.

import { spawn } from 'node:child_process'
import { existsSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const NAME = 'history_views'
const REPO = fileURLToPath(new URL('../..', import.meta.url))
const PORT = Number(process.env.VT_PORT || 4861)
const PLAYWRIGHT = process.env.VT_PLAYWRIGHT || join(REPO, 'storybook/node_modules/playwright/index.mjs')
if (!existsSync(PLAYWRIGHT)) { console.log(`SKIP ${NAME}: no Playwright at ${PLAYWRIGHT} (set VT_PLAYWRIGHT)`); process.exit(0) }
const { chromium } = await import(pathToFileURL(PLAYWRIGHT).href)

const BUNDLE = join(REPO, 'fixtures/expected/bundle')
const SPACES = ['home', 'work'].map((name) => `${name}=${join(REPO, 'fixtures/spaces', name)}`)
const FROZEN = JSON.parse(readFileSync(join(REPO, 'tests/fixtures/history/history_grid.json'), 'utf8'))
const sha = (i) => `${String(i).padStart(2, '0')}${'a'.repeat(10)}`

let failures = 0
const check = (ok, message) => { console.log(`${ok ? 'ok  ' : 'FAIL'} ${message}`); if (!ok) failures++ }

const server = spawn('python3', ['-m', 'vibetracks.views', 'serve', '--port', String(PORT), '--bundle', BUNDLE,
  ...SPACES.flatMap((s) => ['--space', s])], { cwd: REPO, stdio: ['ignore', 'pipe', 'pipe'] })
const base = `http://127.0.0.1:${PORT}`
let up = false
for (let i = 0; i < 60 && !up; i++) {
  try { up = (await fetch(base + '/', { signal: AbortSignal.timeout(1000) })).ok } catch { await new Promise((r) => setTimeout(r, 250)) }
}
if (!up) { server.kill(); console.log(`FAIL ${NAME}: vt serve did not answer on ${base}`); process.exit(1) }

const browser = await chromium.launch({ executablePath: process.env.CHROME || '/usr/bin/google-chrome', headless: true })
try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
  const box = async (locator) => { const b = await locator.first().boundingBox({ timeout: 3000 }).catch(() => null); return b && b.width > 0 && b.height > 0 ? b : null }
  // a missing control is a FAIL line, never a crash: the check must report every assertion it could not reach
  const click = async (locator, what) => {
    try { await locator.first().click({ timeout: 5000 }); return true } catch { check(false, `${what}: no such control to click`); return false }
  }

  // 0. the bundle serves the frozen grid, unchanged (the view is tested against the contract, not a builder's fixture)
  const track = await (await fetch(`${base}/tracks/t-history.json`)).json().catch(() => null)
  const ref = track?.spec?.history
  check(typeof ref === 'string', `t-history's spec block carries a history ref (got ${JSON.stringify(ref)})`)
  if (typeof ref === 'string') {
    const served = await (await fetch(`${base}/${ref}`)).json().catch(() => null)
    const strip = (g) => JSON.stringify({ ...g, generated_at: null })
    check(served && strip(served) === strip(FROZEN), 'the served history_grid.json equals the frozen view fixture')
  }

  // 1. History view on the Spec tab: 12 columns in first-parent order
  await page.goto(`${base}/#/track/t-history?tab=spec`)

  // 1a. the Spec tab head carries the four health chips (V2, Zach: "working towards like 100% green at all times"),
  // each showing vt state's counted value and its n, never a number the page computed: the oracle is the bundle's own
  // tracks/t-history.json kpis rows (null reads "not measured").
  const chipsWanted = ['main_green', 'red_broken', 'red_flaky_only', 'time_to_signal_min']
  const healthBox = page.getByTestId('vt-spec-health')
  await healthBox.first().waitFor({ state: 'visible', timeout: 5000 }).catch(() => {})
  check(!!(await box(healthBox)), 'the Spec tab head shows the health chips')
  const kpiRows = Object.fromEntries((track?.kpis || []).map((k) => [k.id, k]))
  for (const id of chipsWanted) {
    const chip = page.locator(`[data-testid="vt-spec-health-chip"][data-kpi="${id}"]`)
    const seen = !!(await box(chip))
    const latest = kpiRows[id]?.latest || null
    const value = latest && latest.value !== null && latest.value !== undefined ? String(latest.value) : null
    const attrs = seen ? await chip.first().evaluate((e) => [e.dataset.value ?? null, e.dataset.n ?? null, e.innerText]) : [null, null, '']
    const valueOk = value === null ? (attrs[0] === null || attrs[0] === '') && /not measured/i.test(attrs[2]) : attrs[0] === value
    const nOk = value === null || attrs[1] === String(latest.n)
    check(seen && valueOk && nOk, `chip ${id} shows vt state's value ${value ?? 'not measured'} with n ${latest?.n ?? '—'} (page: ${JSON.stringify(attrs.slice(0, 2))})`)
  }
  await click(page.getByRole('button', { name: 'History' }), 'the Spec tab\'s "History" view button')
  const history = page.getByTestId('vt-spec-history')
  await history.first().waitFor({ state: 'visible', timeout: 5000 }).catch(() => {})
  check(!!(await box(history)), 'the History view is on screen')
  const cols = await page.getByTestId('vt-history-col').evaluateAll((els) => els.map((e) => [e.dataset.sha, e.getBoundingClientRect().x]))
  check(cols.length === 12, `12 commit columns (got ${cols.length})`)
  const ordered = cols.every((c, i) => i === 0 || (c[1] > cols[i - 1][1]))
  check(ordered && cols[0]?.[0]?.startsWith('01') && cols[11]?.[0]?.startsWith('12'), 'columns run oldest → newest, left to right')

  // 2. a red cell opens the peek with first red and last green
  const red = page.locator(`[data-testid="vt-history-cell"][data-sha^="${sha(9).slice(0, 7)}"][data-test$="test_configured_kinematic_pick"]`)
  check(!!(await box(red)) && (await red.first().getAttribute('data-state')) === 'fail', 'the 9th commit\'s cell for test_configured_kinematic_pick is a visible fail cell')
  await click(red, 'the red cell')
  const peek = page.locator('vt-peek, [data-testid="vt-peek"]')
  await page.waitForTimeout(300)
  const peekText = (await peek.first().innerText().catch(() => '')) || ''
  check(!!(await box(peek)), 'clicking it opens the peek')
  check(peekText.includes('09aaaaa') && peekText.includes('07aaaaa'), 'the peek names the first red (09aaaaa) and the last green (07aaaaa)')
  await page.keyboard.press('Escape')

  // 3. flaky has its own colour. WHY a settle loop: the page re-renders after Escape, and a read mid-render returned an
  // empty colour (lane V report, Oct 25), which made "differs from pass" trivially true; all three must be real colours
  await page.waitForTimeout(400)
  const colour = async (sel) => {
    for (let i = 0; i < 20; i++) {
      const c = await page.locator(sel).first().evaluate((e) => getComputedStyle(e).backgroundColor).catch(() => null)
      if (c && c !== 'rgba(0, 0, 0, 0)' && c !== 'transparent') return c
      await page.waitForTimeout(100)
    }
    return null
  }
  const flaky = await colour('[data-testid="vt-history-cell"][data-state="flaky"]')
  const fail = await colour('[data-testid="vt-history-cell"][data-state="fail"]')
  const pass = await colour('[data-testid="vt-history-cell"][data-state="pass"]')
  check(!!flaky && !!fail && !!pass, `pass, fail and flaky cells all have a real background colour (${pass}, ${fail}, ${flaky})`)
  check(!!flaky && flaky !== fail && flaky !== pass, `flaky (${flaky}) differs from fail (${fail}) and pass (${pass})`)

  // 5a. every cell click opens the peek (no dead cell)
  const cells = page.getByTestId('vt-history-cell')
  const n = await cells.count()
  let dead = 0
  for (let i = 0; i < Math.min(n, 40); i++) {
    await cells.nth(i).click({ timeout: 3000 }).catch(() => {})
    await page.waitForTimeout(80)
    if (!(await box(peek))) dead++
    await page.keyboard.press('Escape')
  }
  check(n > 0 && dead === 0, `every history cell opens the peek (${n} cells, ${dead} dead)`)

  // 4. Commits tab on the parent track, the first-bad chip inside the 9th commit's row
  await page.goto(`${base}/#/track/t-history-parent`)
  await click(page.getByRole('tab', { name: 'Commits' }).or(page.getByRole('button', { name: 'Commits' })), 'the parent track\'s "Commits" tab')
  const ledger = page.getByTestId('vt-commit-ledger')
  // WHY wait first: the tab renders after its click handler returns; measure the settled view, not the click instant
  await ledger.first().waitFor({ state: 'visible', timeout: 5000 }).catch(() => {})
  check(!!(await box(ledger)), 'the Commits view is on screen on the parent track')
  const row = page.locator(`[data-testid="vt-ledger-row"][data-sha^="${sha(9).slice(0, 7)}"]`)
  const chip = row.getByTestId('vt-first-bad')
  const rb = await box(row), cb = await box(chip)
  check(!!rb && !!cb && cb.y >= rb.y - 1 && cb.y + cb.height <= rb.y + rb.height + 1, 'the "first bad commit" chip sits inside the 9th commit\'s row')
  const rows = await page.getByTestId('vt-ledger-row').count()
  check(rows === 12, `12 commit rows in the ledger (got ${rows})`)
} catch (error) {
  check(false, `the check itself threw: ${error && error.message ? error.message.split('\n')[0] : error}`)
} finally {
  await browser.close()
  server.kill('SIGTERM')
  await new Promise((resolve) => { const t = setTimeout(() => { server.kill('SIGKILL'); resolve() }, 5000); server.once('exit', () => { clearTimeout(t); resolve() }) })
}
console.log(failures ? `${NAME}: ${failures} FAILED` : `${NAME}: all passed`)
process.exit(failures ? 1 : 0)
