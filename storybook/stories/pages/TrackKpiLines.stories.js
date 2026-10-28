// VT-076, several KPI lines in one chart: track.js + kpi-chart.js over vt state's own bundle of fixtures/lines (one
// synthetic track; storybook/fixtures/bundle-lines, written by scripts/make_bundle.py). Zach, Oct 23: "we should support
// multiple lines in a KPI tracker... like I imagine right now putting these 3 lines in one chart... so more compact than
// 3". Every play MEASURES what was drawn (the chart's option data, polylines, computed colours, rects) against the track
// file vt state wrote, never DOM presence alone; the oracle numbers are fixtures/lines/make_lines.py's, by hand.
import { expect } from 'storybook/test';
import { page, until, HOME } from '../_shared/page.js';
import { PAGE, PHONE } from '../_shared/layers.js';
import { cleanup } from '../patterns/_tabs.js';
// WHY the vendored ECharts itself: the page loads exactly this file lazily (kpi-chart.js K.echarts); importing it sets
// window.echarts first, so the drill-down draws with the same build and no network
import '@home/vendor/echarts/echarts.common.min.js';

const TRACK = 't-parity';
const ms = (t) => Date.parse(t);
const file = () => window.VT.B.track(TRACK).data;
const row = (id) => file().kpis.find((k) => k.id === id);
const visible = (el) => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0 && (!el.checkVisibility || el.checkVisibility()); };
/** The colour a CSS value resolves to, as getComputedStyle writes it ("rgb(57, 135, 229)"). */
const rgb = (hex) => { const n = parseInt(hex.slice(1), 16); return `rgb(${n >> 16}, ${(n >> 8) & 255}, ${n & 255})`; };
const DARK = ['#3987e5', '#d95926', '#199e70'];
const LIGHT = ['#2a78d6', '#eb6834', '#1baf7a'];

const render = (args, ctx) => {
  if (window.VT.kpi && window.VT.kpi.drilldowns) delete window.VT.kpi.drilldowns[TRACK];
  try { history.replaceState(null, '', location.pathname + location.search); } catch (e) { /* ok */ }
  return page(ctx, { route: { name: 'track', id: TRACK, query: {} } });
};
/** The KPI head once this story's document is assembled (the page keeps the last one on screen while it assembles). */
async function head(root) {
  await until(() => { const VT = window.VT; const e = VT.kpi.load(TRACK); return e.data && !e.inflight && e.of === VT.B.track(TRACK).data; }, 'this story\'s KPI document');
  window.VT.render();
  return until(() => root.querySelector('[data-testid="vtk-l0"]'), 'the KPI head');
}
/** Opens the side peek at a stack (the hash holds it, as on the page) and resolves with the drill-down and its chart. */
async function peek(stack) {
  history.replaceState(null, '', window.VT.peek.hashFor(stack, false));
  window.VT.peek.sync();
  const el = await until(() => document.querySelector('vt-peek:not([hidden]) vt-kpi-drilldown'), 'the drill-down');
  const chart = await until(() => { const c = el.querySelector('vt-kpi-progress'); return c && c.dataset.state === 'ready' && c.chart && c.model && c.model.panels[0].id === stack[0].id ? c : null; }, 'the chart');
  return { el, chart };
}
function unpeek() {
  try { history.replaceState(null, '', location.pathname + location.search); } catch (e) { /* ok */ }
  if (window.VT.peek) window.VT.peek.sync();
}
const lineSeries = (chart, id) => chart.chart.getOption().series.filter((s) => s.id.startsWith(`line-${id}-`));
/** No horizontal scroll: the page is never wider than the window (a table may scroll inside its own box). */
const noSideScroll = () => document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1 && document.body.scrollWidth <= window.innerWidth + 1;

export default {
  title: 'Pages/Track · KPI lines',
  tags: ['autodocs', 'proves:VT-076'],
  parameters: { ...PAGE.parameters, ...HOME, data: 'lines',
    proves: { 'VT-076': 'A lines_by KPI is one chart with one line per value, a legend and a per-line table, drawn from vt state\'s lines' },
    docs: { ...HOME.docs, description: { component: 'VT-076: a KPI whose catalog says lines_by is one chart with one line per value (the same axis, unit, better-direction, gates and target), a small legend with each line\'s latest, a per-line table in the drill-down (latest, 7-day change, trend, best, each gate\'s verdict), and a gate read per line that shows as its worst line. A line with no number reads "not measured" and draws nothing. A KPI without lines_by (Tests passing) is drawn as before. The data is vt state\'s bundle of fixtures/lines.' } } },
  beforeEach: () => { const undo = cleanup(); return () => { unpeek(); undo(); }; },
  render,
};

// ------------------------------------------------------------------ the Overview: tiles, legend, mini chart, gates
/** The L0 tile: three legend entries with vt state's latest per line (windows not measured), two polylines (a line with
 *  no number draws none), each with exactly its line's points, in its slot's dark colour. */
export const Overview = {
  name: 'Overview · three lines in one tile',
  play: async ({ canvasElement }) => {
    const tile = await head(canvasElement);
    const parity = row('parity');
    const items = [...tile.querySelectorAll('[data-testid="vtk-line-item"]')];
    await expect(items.map((i) => i.dataset.value)).toEqual(parity.lines.map((l) => l.value));
    await expect(items.map((i) => i.dataset.measured)).toEqual(['true', 'true', 'false']);
    await expect(items[0].querySelector('b').textContent).toBe('88.4 %');
    await expect(items[1].querySelector('b').textContent).toBe('79.6 %');
    await expect(items[2].textContent).toMatch(/not measured/);
    await expect(items[2].textContent).not.toMatch(/\b0\b/);
    // the 7-day change beside each measured line is vt state's, signed by its direction (linux up, macos down)
    await expect(items[0].querySelector('.vtk-delta').className).toMatch(/\bup\b/);
    await expect(items[1].querySelector('.vtk-delta').className).toMatch(/\bdown\b/);
    const polys = [...tile.querySelectorAll('.vtk-mini-svg polyline.vtk-line')];
    await expect(polys.map((p) => p.dataset.value)).toEqual(['linux', 'macos']);
    await expect(polys.map((p) => Number(p.dataset.points))).toEqual(parity.lines.slice(0, 2).map((l) => l.points.length));
    for (const [i, p] of polys.entries()) await expect(getComputedStyle(p).stroke).toBe(rgb(DARK[i]));
    // each line's latest marker is its own colour, never the accent of a whole KPI's latest
    await expect(tile.querySelectorAll('.vtk-mini-svg .vtk-mk.latest').length).toBe(0);
    await expect(tile.querySelectorAll('.vtk-mini-svg .vtk-mk.line-latest').length).toBe(2);
    await expect(tile.querySelector('.vtk-mini-svg').getAttribute('aria-label')).toMatch(/windows not measured/);
    // the L1 lines KPI: its legend and one spark line per measured line; the whole KPI: its tile as before
    const l1 = [...canvasElement.querySelectorAll('[data-testid="vtk-l1"]')];
    const build = l1.find((t) => t.dataset.kpiId === 'build_s');
    await expect([...build.querySelectorAll('[data-testid="vtk-line-item"]')].map((i) => i.dataset.value)).toEqual(['linux', 'macos']);
    await expect(build.querySelectorAll('.vtk-lspark polyline.vtk-line').length).toBe(2);
    const tests = l1.find((t) => t.dataset.kpiId === 'tests_passed');
    await expect(tests.classList.contains('vtk-lines')).toBe(false);
    await expect(tests.querySelectorAll('.vtk-line').length).toBe(0);
    await expect(tests.querySelector('.vtk-tv').textContent).toMatch(/190/);
    // the gate, read per line: its chip names the failing line, its ladder row each line's verdict
    const chip = canvasElement.querySelector('[data-testid="vtk-gatechip"]');
    await expect(chip.textContent).toMatch(/macos/);
    const gate = canvasElement.querySelector('[data-testid="vt-gate"][data-gate-id="gate.parity_floor"]');
    await expect(gate.dataset.pass).toBe('fail');
    await expect([...gate.querySelectorAll('[data-testid="vt-gate-line"]')].map((l) => [l.dataset.value, l.dataset.pass]))
      .toEqual([['linux', 'pass'], ['macos', 'fail'], ['windows', 'not evaluated']]);
    for (const i of items) await expect(visible(i)).toBe(true);
  },
};

// ------------------------------------------------------------------ the drill-down: the chart's option data and table
/** One panel, one axis: a line series per line with points (2: windows has none), each series' data exactly vt state's
 *  points; the legend names all three; the table keeps each line's latest, trend and gate verdict. */
export const Drilldown = {
  name: 'Drill-down · one chart, one line per platform',
  play: async ({ canvasElement }) => {
    await head(canvasElement);
    const { el, chart } = await peek([{ type: 'kpi', id: 'parity' }]);
    const parity = row('parity');
    const drawn = parity.lines.filter((l) => l.points.length);
    const series = lineSeries(chart, 'parity');
    await expect(series.length).toBe(drawn.length);
    await expect(series.map((s) => s.name)).toEqual(drawn.map((l) => l.value));
    for (const [i, s] of series.entries()) {
      await expect(s.data.map((d) => d.value[1])).toEqual(drawn[i].points.map((p) => p.value));
      await expect(s.yAxisIndex).toBe(0);                      // the same axis for every line
      await expect(s.lineStyle.color.toLowerCase()).toBe(DARK[i]);
      await expect(s.endLabel.show).toBe(true);
    }
    await expect(series[0].endLabel.formatter).toBe('linux 88.4 %');
    // PEP 0014 (Zach, Oct 27: "the drill in should really focus on just that one"): parity's drill-down draws parity
    // alone; the other KPIs come in one at a time through "Compare with…". WHY this edit of the ruler: the story read
    // build_s's lines and tests_passed's lanes inside parity's drill-down, which no longer draws them unasked.
    await expect(JSON.parse(chart.dataset.lines)).toEqual({ parity: 2 });
    const compare = async (id) => {
      const sel = el.querySelector('[data-testid="vtk-compare"]');
      sel.value = id;
      sel.dispatchEvent(new Event('change', { bubbles: true }));
      return until(() => { const c = el.querySelector('vt-kpi-progress'); return c && c.dataset.state === 'ready' && c.model && c.model.panels.map((p) => p.id).join() === ['parity', id].filter(Boolean).join() ? c : null; }, `parity${id ? ' with ' + id : ''}`);
    };
    // a whole KPI compared with it keeps its lanes and has no line
    const withTests = await compare('tests_passed');
    await expect(lineSeries(withTests, 'tests_passed').length).toBe(0);
    await expect(withTests.chart.getOption().series.filter((s) => s.id.startsWith('lane-tests_passed-')).length).toBeGreaterThan(0);
    // a second lines KPI compared with it draws its own lines
    await expect(JSON.parse((await compare('build_s')).dataset.lines)).toEqual({ parity: 2, build_s: 2 });
    await compare('');
    // the gate's bound is one dashed line on the same panel
    const frame = chart.chart.getOption().series.find((s) => s.id === 'frame-parity');
    await expect(frame.markLine.data.some((d) => d.yAxis === 80)).toBe(true);
    const legend = [...el.querySelectorAll('[data-testid="vtk-legend-line"]')];
    await expect(legend.map((l) => l.dataset.value)).toEqual(['linux', 'macos', 'windows']);
    await expect(legend[2].textContent).toMatch(/not measured/);
    const rows = [...el.querySelectorAll('[data-testid="vtk-line-row"]')];
    await expect(rows.map((r) => r.dataset.value)).toEqual(['linux', 'macos', 'windows']);
    await expect(rows.map((r) => r.querySelector('[data-testid="vtk-line-latest"]').textContent)).toEqual(['88.4 %', '79.6 %', 'not measured']);
    // a line with no number has no trend: "—", beside its latest that reads "not measured" (never 0)
    await expect(rows.map((r) => r.querySelector('[data-testid="vtk-line-trend"]').textContent)).toEqual(['improving', 'worse', '—']);
    await expect(rows.map((r) => r.querySelector('[data-testid="vtk-line-gate"]').textContent)).toEqual(['✓ pass', '✗ fail', '○ not evaluated']);
    // a click on a line's point opens the producer's own point, with exactly its run
    chart._click({ data: series[0].data[series[0].data.length - 1] });
    const card = await until(() => el.querySelector('[data-testid="vtk-point"]'), 'the point view');
    await expect(card.querySelector('.vtk-kv').textContent).toMatch(/88\.4 %/);
    await expect(card.querySelector('.vtk-kv').textContent).toMatch(/platform linux/);
    await expect(el.textContent).toMatch(/exactly its source\.run_ids \(1\)/);
    await expect(ms(parity.lines[0].latest.t)).toBe(ms('2026-10-09T12:00:00Z'));
  },
};

// ------------------------------------------------------------------ 390 px and light
/** A phone: the tile's legend wraps inside its tile, the drill-down's chart fits the window, and the page never
 *  scrolls sideways (the table may scroll inside its own box). */
export const Phone390 = {
  name: 'Phone · 390',
  ...PHONE,
  play: async ({ canvasElement }) => {
    const tile = await head(canvasElement);
    await expect(window.innerWidth).toBeLessThanOrEqual(400);
    const box = tile.getBoundingClientRect();
    for (const i of tile.querySelectorAll('[data-testid="vtk-line-item"]')) {
      const r = i.getBoundingClientRect();
      await expect(r.left).toBeGreaterThanOrEqual(box.left - 0.5);
      await expect(r.right).toBeLessThanOrEqual(box.right + 0.5);
    }
    await expect(noSideScroll()).toBe(true);
    const { el, chart } = await peek([{ type: 'kpi', id: 'parity' }]);
    await expect(chart.querySelector('canvas').getBoundingClientRect().width).toBeLessThanOrEqual(window.innerWidth);
    await expect(lineSeries(chart, 'parity').length).toBe(2);
    // on a phone the end label is the value only; the legend right under the chart names the line
    await expect(lineSeries(chart, 'parity')[0].endLabel.formatter).toBe('88.4 %');
    await expect(el.querySelectorAll('[data-testid="vtk-legend-line"]').length).toBe(3);
    await expect(el.getBoundingClientRect().right).toBeLessThanOrEqual(window.innerWidth + 0.5);
    // the per-line table fits its box on a phone (no scrolling inside it): each line's gate verdict is in sight
    const table = el.querySelector('[data-testid="vtk-lines-table"]');
    await expect(table.getBoundingClientRect().width).toBeLessThanOrEqual(table.parentElement.clientWidth + 1);
    for (const cell of el.querySelectorAll('[data-testid="vtk-line-gate"]')) await expect(cell.getBoundingClientRect().right).toBeLessThanOrEqual(window.innerWidth);
    await expect(noSideScroll()).toBe(true);
  },
};
/** Light: the same lines in the light slots (the dark ones are selected apart, never a flip). */
export const Light = {
  name: 'Light theme',
  globals: { theme: 'light' },
  play: async ({ canvasElement }) => {
    const tile = await head(canvasElement);
    const polys = [...tile.querySelectorAll('.vtk-mini-svg polyline.vtk-line')];
    for (const [i, p] of polys.entries()) await expect(getComputedStyle(p).stroke).toBe(rgb(LIGHT[i]));
    const { chart } = await peek([{ type: 'kpi', id: 'parity' }]);
    await expect(lineSeries(chart, 'parity').map((s) => s.lineStyle.color.toLowerCase())).toEqual(LIGHT.slice(0, 2));
  },
};
