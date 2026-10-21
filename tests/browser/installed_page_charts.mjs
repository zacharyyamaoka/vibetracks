// An installed vt draws the page with its charts (PEP 0011 §8; CORE-BUILD-PLAN lane H's proof), measured.
//
//   VT_BIN=<uv tool bin folder> VT_PORT=4815 node tests/browser/installed_page_charts.mjs
//
// It starts `<VT_BIN>/vt serve` (the installed shim, so the page, its JS and static/vendor/** come from the wheel)
// on the fixture bundle, records its pid, and opens the fixture track t-claim in headless Chromium:
//   1. the headline KPI's chart (an SVG, drawn by the page's own code) has a box and plotted points;
//   2. a click on that KPI opens its drill-down, whose chart is ECharts loaded from static/vendor/: a canvas with a
//      box, and the ECharts instance's own series hold the KPI's points.
// Every measurement is a box (getBoundingClientRect) or the chart's own data, never DOM presence alone. The server it
// started is stopped by its pid. VT_SHOTS=<dir> also saves a screenshot of each state. A missing Playwright or
// browser is a SKIP (exit 0, said loudly), never a pass.

import { spawn } from 'node:child_process'
import { existsSync, mkdirSync, mkdtempSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const NAME = 'installed_page_charts'
const REPO = fileURLToPath(new URL('../..', import.meta.url))
const PORT = Number(process.env.VT_PORT || 4815)
const HOST = 'b55e9683-7854-4121-a56a-9bae7c3ab1da'
const BIN = process.env.VT_BIN
if (!BIN) { console.log(`FAIL ${NAME}: set VT_BIN to the folder holding the installed vt`); process.exit(1) }
const VT = join(BIN, process.platform === 'win32' ? 'vt.exe' : 'vt')
if (!existsSync(VT)) { console.log(`FAIL ${NAME}: no ${VT}`); process.exit(1) }
const PLAYWRIGHT = process.env.VT_PLAYWRIGHT || join(REPO, 'storybook/node_modules/playwright/index.mjs')
if (!existsSync(PLAYWRIGHT)) { console.log(`SKIP ${NAME}: no Playwright at ${PLAYWRIGHT} (set VT_PLAYWRIGHT)`); process.exit(0) }
const { chromium } = await import(pathToFileURL(PLAYWRIGHT).href)

let failures = 0
const check = (ok, message) => { console.log(`${ok ? 'ok  ' : 'FAIL'} ${message}`); if (!ok) failures++ }
const SHOTS = process.env.VT_SHOTS || null
const shot = async (page, name) => { if (SHOTS) { mkdirSync(SHOTS, { recursive: true }); await page.screenshot({ path: join(SHOTS, `${name}.png`) }) } }

const tmp = mkdtempSync(join(tmpdir(), 'vt-installed-charts-'))
try { await fetch(`http://127.0.0.1:${PORT}/health`); console.log(`FAIL ${NAME}: port ${PORT} already answers (someone else's server; set VT_PORT)`); process.exit(1) } catch { /* free */ }
const args = ['serve', '--port', String(PORT), '--bundle', join(REPO, 'fixtures/expected/bundle'),
  '--space', `home=${join(REPO, 'fixtures/spaces/home')}`, '--space', `work=${join(REPO, 'fixtures/spaces/work')}`,
  '--person', 'owner@example.com', '--host-id', HOST, '--spool', join(tmp, 'spool')]
const env = { ...process.env, VT_HOME: join(tmp, 'vthome'), PYTHONDONTWRITEBYTECODE: '1' }
delete env.PYTHONPATH
const server = spawn(VT, args, { cwd: tmp, stdio: ['ignore', 'pipe', 'pipe'], env })
console.log(`vt serve pid ${server.pid}: ${VT}`)
let log = ''
server.stdout.on('data', (b) => { log += b })
server.stderr.on('data', (b) => { log += b })
const stop = () => new Promise((resolve) => { if (server.exitCode != null) return resolve(); server.once('exit', resolve); server.kill('SIGTERM') })

let browser
try {
  let up = false
  for (let i = 0; i < 100 && !up; i++) {
    if (server.exitCode != null) throw new Error(`vt serve exited: ${log}`)
    try { up = (await fetch(`http://127.0.0.1:${PORT}/health`)).ok } catch { await new Promise((r) => setTimeout(r, 100)) }
  }
  if (!up) throw new Error(`vt serve did not answer on ${PORT}: ${log}`)
  browser = await chromium.launch({ headless: true })
  const page = await browser.newPage({ viewport: { width: 1400, height: 900 } })
  const errors = []
  page.on('pageerror', (e) => errors.push(String(e)))
  const vendor = []
  page.on('response', (r) => { if (r.url().includes('/vendor/')) vendor.push(`${r.status()} ${new URL(r.url()).pathname}`) })
  await page.goto(`http://127.0.0.1:${PORT}/#/track/t-claim`, { waitUntil: 'load' })
  await page.waitForSelector('[data-testid="vtk-l0"] [data-testid="vtk-mini"] svg', { timeout: 15000 })
  await page.waitForTimeout(500)
  const mini = await page.evaluate(() => {
    const svg = document.querySelector('[data-testid="vtk-l0"] [data-testid="vtk-mini"] svg')
    const r = svg.getBoundingClientRect()
    const marks = svg.querySelectorAll('circle, rect, path, polyline, line').length
    const points = [...svg.querySelectorAll('polyline')].reduce((n, p) => n + (p.getAttribute('points') || '').trim().split(/\s+/).filter(Boolean).length, 0)
    return { w: r.width, h: r.height, marks, points, kpi: svg.closest('[data-kpi-id]')?.dataset.kpiId }
  })
  check(mini.w > 100 && mini.h > 50, `the headline KPI's chart has a box on the page (${Math.round(mini.w)}x${Math.round(mini.h)} px, ${mini.kpi})`)
  check(mini.marks >= 10, `it plots the KPI's points (${mini.marks} marks, ${mini.points} polyline points)`)
  await shot(page, '1-track-t-claim')
  await page.click('[data-testid="vtk-l0"]')
  await page.waitForSelector('vt-kpi-progress [_echarts_instance_] canvas', { timeout: 15000 })
  await page.waitForTimeout(1200)
  const drill = await page.evaluate(() => {
    const host = document.querySelector('vt-kpi-progress [_echarts_instance_]')
    const canvas = host.querySelector('canvas')
    const r = canvas.getBoundingClientRect()
    const chart = window.echarts && window.echarts.getInstanceByDom(host)
    const series = chart ? chart.getOption().series : []
    const points = series.reduce((n, s) => n + (Array.isArray(s.data) ? s.data.filter((d) => d != null).length : 0), 0)
    return { w: r.width, h: r.height, echarts: Boolean(window.echarts), version: window.echarts && window.echarts.version, series: series.length, points }
  })
  check(drill.echarts, `ECharts ${drill.version} loaded from static/vendor/`)
  check(drill.w > 300 && drill.h > 200, `the drill-down's ECharts canvas has a box (${Math.round(drill.w)}x${Math.round(drill.h)} px)`)
  check(drill.series > 0 && drill.points > 0, `its series hold the KPI's points (${drill.series} series, ${drill.points} points)`)
  check(vendor.length > 0 && vendor.every((line) => line.startsWith('200 ') || line.startsWith('304 ')), `every vendor file the page asked for answered 200/304 (${vendor.length}: ${vendor.slice(0, 4).join(', ')})`)
  check(errors.length === 0, `no page errors${errors.length ? ': ' + errors.slice(0, 3).join(' | ') : ''}`)
  await shot(page, '2-kpi-drilldown')
} catch (error) {
  check(false, `${NAME}: ${error.message}`)
} finally {
  if (browser) await browser.close()
  await stop()
  console.log(`stopped vt serve pid ${server.pid} (exit ${server.exitCode ?? server.signalCode})`)
}
console.log(failures ? `${NAME}: ${failures} FAILED` : `${NAME}: all passed`)
process.exit(failures ? 1 : 0)
