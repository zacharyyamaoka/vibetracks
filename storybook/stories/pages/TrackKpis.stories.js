// track.js + kpi-chart.js: a track's KPIs as the page draws them from the BUNDLE (PEP 0011 contract D): the L0 tile,
// the mini chart, the gate ladder and the drill-down in the side peek. Each story derives the committed synthetic
// bundle (t-claim, producers/syn) the way vt state would write it for the case, mounts the real page, and MEASURES what
// was drawn (rects, chart options, axis labels), never DOM presence alone. Round 1's provers found each case on real
// tracks (V-01 fivebar, V-03 vibetracks / grasping / detection, V-04 rig, V-05 fivebar / vibetracks, V-06 kincal /
// objectdb / rig, V-07 tycoon-crm, V-08 fivebar); the data here is synthetic (this repo is public).
import { expect, userEvent } from 'storybook/test';
import { page, derive, clone, until, HOME } from '../_shared/page.js';
import { PAGE } from '../_shared/layers.js';
import { cleanup } from '../patterns/_tabs.js';
// WHY the vendored ECharts itself: the page loads exactly this file lazily (kpi-chart.js K.echarts); importing it sets
// window.echarts first, so the drill-down draws with the same build and no network
import '@home/vendor/echarts/echarts.common.min.js';

const TRACK = 't-claim';
const FILE = `tracks/${TRACK}.json`;
const SERIES = 'f/work/self/producers/syn/kpi_series.jsonl';
const CATALOG = 'f/work/self/producers/syn/kpi_catalog.json';
const RUNS = 'f/work/self/producers/syn/runs_table.jsonl';
const parse = (text) => String(text || '').split('\n').filter(Boolean).map((l) => JSON.parse(l));
const dump = (rows) => rows.map((r) => JSON.stringify(r)).join('\n') + '\n';
const isRef = (p) => (p.labels || {}).role === 'reference';
const ms = (t) => Date.parse(t);

/** The synthetic set with t-claim's track file, series and producer catalog changed by fn(file, rows, catalog), as
 *  vt state and the producer would write them. */
function variant(set, note, fn) {
  const file = clone(set.get(FILE));
  const rows = parse(set.get(SERIES));
  const catalog = JSON.parse(set.get(CATALOG));
  fn(file, rows, catalog);
  return derive(set, { [FILE]: file }, note, { [SERIES]: dump(rows), [CATALOG]: JSON.stringify(catalog) });
}
const kpiRow = (file, id) => file.kpis.find((k) => k.id === id);
/** The page over a variant; the drill-down cache is dropped so the peek draws this variant, not the last story's. */
const render = (note, fn) => (args, ctx) => {
  if (window.VT.kpi && window.VT.kpi.drilldowns) delete window.VT.kpi.drilldowns[TRACK];
  try { history.replaceState(null, '', location.pathname + location.search); } catch (e) { /* ok */ }
  return page(ctx, (set) => ({ set: variant(set, note, fn), route: { name: 'track', id: TRACK, query: {} } }));
};
/** The KPI head once THIS story's document is assembled: the page keeps the last document on screen while a new track
 *  file is assembled (keep-alive), so a story must wait for its own (the entry's `of` is the file it was built from). */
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
  const chart = await until(() => { const c = el.querySelector('vt-kpi-progress'); return c && c.dataset.state === 'ready' && c.chart ? c : null; }, 'the chart');
  return { el, chart };
}
/** The drill-down at one KPI, once its own chart is drawn (the peek's drill-down is reused across KPIs of a track). */
async function peekKpi(id, more) {
  const { el } = await peek([{ type: 'kpi', id }].concat(more || []));
  const chart = await until(() => { const c = el.querySelector('vt-kpi-progress'); return c && c.dataset.state === 'ready' && c.model && c.model.panels[0].id === id ? c : null; }, `${id}'s chart`);
  return { el, chart };
}
/** A drill-down chart of its own (data-testid), once ECharts drew it. */
const ecOf = (root, testid) => until(() => { const h = root.querySelector(`[data-testid="${testid}"]`); return h && h.dataset.state === 'ready' && h.chart ? h : null; }, testid);
function unpeek() {
  try { history.replaceState(null, '', location.pathname + location.search); } catch (e) { /* ok */ }
  if (window.VT.peek) window.VT.peek.sync();
}
/** Every visible y label of a chart's axis i, as ECharts laid them out: its view labels minus the axis's own min and
 *  max (the panel's padding: showMinLabel / showMaxLabel are off, so ECharts never draws them) and minus empty ones. */
function yLabels(chart, i) {
  const model = chart.chart.getModel().getComponent('yAxis', i);
  const [lo, hi] = model.axis.scale.getExtent();
  const label = model.get('axisLabel') || {};
  const end = (v) => (label.showMinLabel === false && v === lo) || (label.showMaxLabel === false && v === hi);
  return model.axis.getViewLabels().filter((l) => !end(l.tickValue)).map((l) => l.formattedLabel).filter((s) => s !== '');
}
// WHY checkVisibility too: a closed <details> hides its content with content-visibility, and a rect read inside it
// forces a layout and comes back non-zero
const visible = (el) => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0 && (!el.checkVisibility || el.checkVisibility()); };

export default {
  title: 'Pages/Track · KPIs',
  tags: ['autodocs'],
  parameters: { ...PAGE.parameters, ...HOME, data: 'synthetic', docs: { ...HOME.docs, description: { component: 'The KPI head, the gate ladder and the drill-down, drawn from vt state\'s track file and the producer\'s series rows: the run count is latest.runs (never n), the one "latest" mark sits at vt state\'s latest, points of another role than headline_role are hollow grey and never counted, level-2 KPIs are listed and drawn per slice, axis ticks never repeat, an off-axis target is an edge label, coincident gate and target lines share one label, the change says "7 d", and unordered passing gates fold.' } } },
  beforeEach: () => { const undo = cleanup(); return () => { unpeek(); undo(); }; },
};

// ------------------------------------------------------------------ V-01: the run count is latest.runs, never n
/** n = 55 (the sample size) of 1 run: the tile says "computed from 1 run" and "n = 55". */
export const RunsFromState = {
  name: 'V-01 · computed from latest.runs',
  render: render('latest {n: 55, runs: 1}', (f) => { Object.assign(kpiRow(f, 'sppm').latest, { n: 55, runs: 1 }); }),
  play: async ({ canvasElement }) => {
    const tile = await head(canvasElement);
    const tf = tile.querySelector('.vtk-tf').textContent;
    await expect(tf).toContain('computed from 1 run');
    await expect(tf).not.toMatch(/computed from 55 runs/);
    await expect(tf).toContain('n = 55');
  },
};
/** A bundle with no latest.runs (written before contract D): no run count at all, never n standing in for it. */
export const NoRunsNoCount = {
  name: 'V-01 · no latest.runs, no run count',
  render: render('latest {n: 55}, no runs', (f) => { const l = kpiRow(f, 'sppm').latest; l.n = 55; delete l.runs; }),
  play: async ({ canvasElement }) => {
    const tile = await head(canvasElement);
    await expect(tile.querySelector('.vtk-tf').textContent).not.toMatch(/computed from/);
  },
};

// ------------------------------------------------------------------ V-03: the one 'latest' is vt state's latest
/** vt state says not measured (latest null): no point is marked or labelled latest, and the chart says so. */
export const LatestNull = {
  name: 'V-03 · latest null: no latest mark',
  render: render('sppm latest null', (f) => { kpiRow(f, 'sppm').latest = null; }),
  play: async ({ canvasElement }) => {
    const tile = await head(canvasElement);
    await expect(tile.querySelector('.vtk-tv').textContent).toMatch(/not measured/);
    await expect(tile.querySelectorAll('.vtk-mk.latest').length).toBe(0);
    const aria = tile.querySelector('.vtk-mini-svg').getAttribute('aria-label');
    await expect(aria).not.toMatch(/latest \d/);
    await expect(aria).toMatch(/latest not measured/);
    const { el, chart } = await peek([{ type: 'kpi', id: 'sppm' }]);
    const labelled = chart.chart.getOption().series.filter((s) => /^lane-sppm-/.test(s.id)).flatMap((s) => s.data).filter((d) => d.label && d.label.show);
    await expect(labelled.length).toBe(0);
    await expect(el.querySelector('.vtk-dd-value').textContent).not.toMatch(/latest/);
  },
};
const CANDIDATES = [['2026-10-07T12:00:00-07:00', 9.5], ['2026-10-07T13:00:00-07:00', 8.1]];
/** headline_role champion, two weaker candidates logged after the champion: the latest mark and label sit on vt state's
 *  latest (the champion, its time written in UTC "Z" while the series keeps -07:00), the candidates hollow grey. */
export const HeadlineRole = {
  name: 'V-03 · headline_role: latest at the champion',
  render: render('headline_role champion + 2 later candidates', (f, rows) => {
    kpiRow(f, 'sppm').headline_role = 'champion';
    for (const [t, value] of CANDIDATES) rows.push({ schema: 'vt-kpi-point/1', kpi: 'sppm', t, value, n: 30, status: 'measured', labels: { model: 'M5.cand', role: 'candidate', lane: 'models' }, source: { run_ids: [] } });
  }),
  play: async ({ canvasElement }) => {
    const tile = await head(canvasElement);
    const latest = window.VT.B.track(TRACK).data.kpis.find((k) => k.id === 'sppm').latest;
    // the label is the champion's value as the tile writes it (14.3), not the last candidate's (8.1)
    await expect(tile.querySelector('.vtk-mini-svg .vtk-t1').textContent).toBe('14.3');
    await expect(tile.querySelectorAll('.vtk-mk.latest').length).toBe(1);
    await expect(tile.querySelectorAll('.vtk-mk.uncounted').length).toBe(CANDIDATES.length);
    const { el, chart } = await peek([{ type: 'kpi', id: 'sppm' }]);
    const labelled = chart.chart.getOption().series.filter((s) => /^lane-sppm-/.test(s.id)).flatMap((s) => s.data).filter((d) => d.label && d.label.show);
    await expect(labelled.length).toBe(1);
    await expect(ms(labelled[0].ref.t)).toBe(ms(latest.t));        // parsed: "…09:33:06-07:00" is "…16:33:06Z"
    await expect(labelled[0].value[1]).toBe(latest.value);
    await expect(el.querySelector('.vtk-legend').textContent).toContain('not counted (candidate)');
  },
};

// ------------------------------------------------------------------ V-04: level-2 KPIs, drawn per slice
const L2 = 'sppm_by_env';
/** A level-2 KPI vt state reports by slice only (latest null): listed in the drill-down, one click charts it, one lane
 *  per slice value drawn from the producer's own sliced points. */
export const Level2 = {
  name: 'V-04 · level-2 KPI, drawn per slice',
  render: render('a level-2 KPI with sliced points only', (f, rows) => {
    const sliced = rows.filter((p) => p.kpi === 'sppm' && p.slice && Object.keys(p.slice).length && !isRef(p));
    for (const p of sliced) rows.push(Object.assign(clone(p), { kpi: L2 }));
    const envs = [...new Set(sliced.map((p) => p.slice.env))];
    f.kpis.push({ id: L2, title: 'SPPM · by environment', level: 2, unit: 'picks/min', direction: 'higher', folder: 'producers/syn', latest: null, best: null, change: null,
      trend: null, target: null, slices: { env: envs.map((value) => ({ value, kpi_value: null, n_runs: null })) } });
  }),
  play: async ({ canvasElement }) => {
    await head(canvasElement);
    await expect(canvasElement.querySelector('[data-testid="vtk-l2s"] summary').textContent).toBe('1 level-2 KPI');
    const { el } = await peek([{ type: 'kpi', id: 'sppm' }]);
    const button = await until(() => el.querySelector(`[data-testid="vtk-l2"][data-id="${L2}"]`), 'the level-2 row');
    await expect(visible(button)).toBe(true);
    await userEvent.click(button);
    const chart = await until(() => { const c = el.querySelector('vt-kpi-progress'); return c && c.model && c.model.panels[0].id === L2 && c.dataset.state === 'ready' ? c : null; }, 'the level-2 chart');
    // the assembled document holds the producer's rows as written: the oracle below is counted from them
    const doc = window.VT.kpi.load(TRACK).data;
    const mine = doc.series.filter((p) => p.kpi === L2 && typeof p.value === 'number');
    await expect(JSON.parse(chart.dataset.points)[L2]).toBe(mine.length);
    const lanes = chart.chart.getOption().series.filter((s) => s.id.startsWith(`lane-${L2}-`));
    await expect(lanes.length).toBe(new Set(mine.map((p) => p.slice.env)).size);
    for (const s of lanes) await expect(s.endLabel && s.endLabel.show).toBe(true);
    await expect(el.querySelector('.vtk-table summary').textContent).toBe(`Table view: every point (${doc.series.filter((p) => p.kpi === L2).length})`);
  },
};

// ------------------------------------------------------------------ V-05: axis ticks never repeat
/** 120–122 checks and 99.1–99.4 %: every visible y label of both panels is distinct. */
export const DistinctTicks = {
  name: 'V-05 · distinct axis labels',
  render: render('narrow ranges', (f, rows) => {
    let i = 0, j = 0;
    for (const p of rows) {
      if (p.slice || isRef(p)) continue;
      if (p.kpi === 'sppm') p.value = 120 + (i++ % 3);
      if (p.kpi === 'success_rate') p.value = 0.991 + 0.001 * (j++ % 4);
    }
  }),
  play: async ({ canvasElement }) => {
    await head(canvasElement);
    // each KPI's own drill-down: the drill-down draws the focused KPI alone (Oct 27)
    for (const id of ['sppm', 'success_rate']) {
      const { chart } = await peekKpi(id);
      const labels = yLabels(chart, 0);
      await expect(labels.length).toBeGreaterThan(1);
      await expect(new Set(labels).size, `${id}: ${labels.join(' | ')}`).toBe(labels.length);
    }
  },
};

// ------------------------------------------------------------------ V-06: off-axis targets, coincident lines
/** sppm's target far above its points is an edge label; success_rate's gate and target at one value share one label. */
export const GatesAndTargets = {
  name: 'V-06 · edge label and one label per value',
  render: render('target 60 off-axis; gate and target both 0.55', (f) => {
    kpiRow(f, 'sppm').target = 60;
    kpiRow(f, 'success_rate').target = 0.55;
  }),
  play: async ({ canvasElement }) => {
    await head(canvasElement);
    const onePerValue = async (chart) => {
      const byValue = {};
      for (const s of chart.chart.getOption().series.filter((x) => /^frame-/.test(x.id))) {
        for (const d of s.markLine.data) if (d.yAxis != null) { const k = `${s.id}@${d.yAxis}`; byValue[k] = (byValue[k] || 0) + 1; }
      }
      await expect(Object.values(byValue).every((n) => n === 1)).toBe(true);
    };
    const sppm = (await peekKpi('sppm')).chart;
    const edges = JSON.parse(sppm.dataset.edges || '{}');
    await expect((edges.sppm || []).some((t) => /^↑ target 60/.test(t))).toBe(true);
    await onePerValue(sppm);
    // success_rate in its own drill-down (the drill-down draws the focused KPI alone)
    const { chart } = await peekKpi('success_rate');
    const frame = chart.chart.getOption().series.find((s) => s.id === 'frame-success_rate');
    const at = frame.markLine.data.filter((d) => d.yAxis === 0.55);
    await expect(at.length).toBe(1);
    await expect(at[0].label.formatter).toBe('gate ≥ 55.0 % · target 55.0 %');
    await onePerValue(chart);
  },
};

/** Every text the chart drew in panel i (ECharts 6 draws them as zrender 'tspan's), with its pixel box. */
function panelTexts(chart, i) {
  const g = chart.chart.getModel().getComponent('grid', i).coordinateSystem.getRect();
  const out = [];
  for (const el of chart.chart.getZr().storage.getDisplayList(true)) {
    if (!el.style || el.style.text == null || el.invisible || el.ignore) continue;
    const r = el.getBoundingRect().clone();
    if (el.transform) r.applyTransform(el.transform);
    if (r.y + r.height >= g.y - 4 && r.y <= g.y + g.height + 4) out.push({ text: String(el.style.text), x: r.x, y: r.y, w: r.width, h: r.height });
  }
  return out;
}
const meet = (a, b) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;
/** An oracle far above an L1 panel whose latest point is its highest, at the right, with more high points at the left
 *  (grasping's case): the edge label "↑ oracle …" hangs at the end away from the latest value's label, never on it. */
export const EdgeAvoidsLatest = {
  name: 'V-06 · an edge label never sits on the latest label',
  render: render('success_rate: latest highest at the right, oracle at 300 %', (f, rows) => {
    const mine = rows.filter((p) => p.kpi === 'success_rate' && !p.slice && !isRef(p)).sort((a, b) => ms(a.t) - ms(b.t));
    mine.forEach((p, i) => { p.value = i < 10 ? 0.7 : i === mine.length - 1 ? 0.71 : 0.55; });
    const last = mine[mine.length - 1];
    Object.assign(kpiRow(f, 'success_rate').latest, { t: new Date(ms(last.t)).toISOString().replace('.000Z', 'Z'), value: 0.71 });
    rows.push({ schema: 'vt-kpi-point/1', kpi: 'success_rate', t: mine[0].t, value: 3, status: 'measured', labels: { model: 'M1.oracle', role: 'reference' }, source: { run_ids: [] } });
  }),
  play: async ({ canvasElement }) => {
    await head(canvasElement);
    // success_rate's own drill-down: its panel is the only one (Oct 27)
    const { chart } = await peekKpi('success_rate');
    const i = chart.model.panels.findIndex((p) => p.id === 'success_rate');
    await expect(i).toBe(0);
    const edges = JSON.parse(chart.dataset.edges || '{}').success_rate || [];
    await expect(edges.some((t) => /^↑ (ceiling \()?oracle/.test(t)), JSON.stringify(edges)).toBe(true);
    const lane = chart.chart.getOption().series.filter((s) => /^lane-success_rate-/.test(s.id)).flatMap((s) => s.data).filter((d) => d.label && d.label.show);
    await expect(lane.length).toBe(1);
    const texts = panelTexts(chart, i);
    const latest = texts.filter((t) => t.text === lane[0].label.formatter && t.x > chart.chart.getModel().getComponent('grid', i).coordinateSystem.getRect().x + 20);
    const edge = texts.filter((t) => /^[↑↓] /.test(t.text));
    await expect(latest.length).toBeGreaterThan(0);
    await expect(edge.length).toBeGreaterThan(0);
    for (const l of latest) for (const e of edge) await expect(meet(l, e), `${l.text} @ ${Math.round(l.x)},${Math.round(l.y)} vs ${e.text} @ ${Math.round(e.x)},${Math.round(e.y)}`).toBe(false);
  },
};

// ------------------------------------------------------------------ V-07: the change is vt state's 7-day change
export const ChangeOver7Days = {
  name: 'V-07 · the change says 7 d',
  render: render('as computed', () => {}),
  play: async ({ canvasElement }) => {
    const tile = await head(canvasElement);
    const d = tile.querySelector('.vtk-delta');
    await expect(d.getAttribute('title')).toMatch(/over 7 d/);
    await expect(d.getAttribute('title')).not.toMatch(/previous build/);
    await expect(d.textContent).toMatch(/7 d/);
  },
};

// ------------------------------------------------------------------ V-08: unordered passing gates fold
const ORDERED = [
  { id: 'gate.sim_twin', title: 'Sim twin within 5 %', pass: true, t: '2026-10-07T16:33:06Z', order: 1, due: '2026-10-08', milestone: 'M1' },
  { id: 'gate.success_floor', title: 'Success rate ≥ 55 %', pass: false, t: '2026-10-07T16:33:06Z', order: 2, due: '2026-10-22', milestone: 'M2' },
  { id: 'gate.real_pick', title: 'One real pick', pass: null, t: null, order: 3, due: null, milestone: 'M3' },
];
const CHECKS = Array.from({ length: 60 }, (_, i) => ({ id: `check.${String(i).padStart(2, '0')}`, title: `Per-check gate ${i}: every check green`, pass: true, t: '2026-10-07T16:33:06Z', order: null, due: null, milestone: null }));
const LOOSE_FAIL = { id: 'check.loose_fail', title: 'An unordered gate that fails', pass: false, t: '2026-10-07T16:33:06Z', order: null, due: null, milestone: null };
export const GatesFold = {
  name: 'V-08 · unordered passing gates fold',
  render: render('3 ordered + 60 unordered passing + 1 unordered failing gate', (f) => { f.gates = ORDERED.concat(CHECKS, [LOOSE_FAIL]); }),
  play: async ({ canvasElement }) => {
    await head(canvasElement);
    await until(() => canvasElement.querySelector('[data-testid="vt-gates"]'), 'the ladder');
    const card = canvasElement.querySelector('[data-testid="vt-gates"]');
    const rows = [...card.querySelectorAll('[data-testid="vt-gate"]')].filter(visible);
    await expect(rows.map((r) => r.dataset.gateId)).toEqual(ORDERED.map((g) => g.id).concat([LOOSE_FAIL.id]));
    await expect(card.querySelector('[data-testid="vt-gates-more-count"]').textContent).toBe('60 more gates');
    await expect(card.getBoundingClientRect().height).toBeLessThan(420);
    // the next leg is still the first failing gate in order
    await expect(card.querySelector('[data-testid="vt-gate"][data-next="1"]').dataset.gateId).toBe('gate.success_floor');
    // the KPI head: chips for the failing gates only
    const chips = [...canvasElement.querySelectorAll('[data-testid="vtk-gates"] .vtk-gatechip')].filter(visible);
    await expect(chips.length).toBe(2);
    // one click opens the fold, and it stays open across the page's re-render. WHY the fold is read fresh and waited
    // on: a render that lands between reading `card` and the click (the KPI document arriving) replaces the element
    for (let k = 0; k < 5 && !canvasElement.querySelector('[data-testid="vt-gates-more"]').open; k++) {
      await userEvent.click(canvasElement.querySelector('[data-testid="vt-gates-more"] summary'));
      await new Promise((r) => setTimeout(r, 50));
    }
    await expect(canvasElement.querySelector('[data-testid="vt-gates-more"]').open).toBe(true);
    window.VT.render();
    const again = canvasElement.querySelector('[data-testid="vt-gates-more"]');
    await expect(again.open).toBe(true);
    await expect([...again.querySelectorAll('[data-testid="vt-gate"]')].filter(visible).length).toBe(CHECKS.length);
  },
};

// ------------------------------------------------------------------ Oct 27: the drill-down focuses on one KPI
// Zach: "I feel the drill in should really focus on just that one and help me add more information there". Each story
// below derives the synthetic bundle with the producer or vt state field a block reads, and measures what ECharts laid
// out for it.
const LATEST_T = '2026-10-07T09:33:06-07:00';
const wholeRows = (rows, id) => rows.filter((p) => p.kpi === id && !p.slice && !isRef(p));
const HIST = { edges: [0, 5, 10, 15, 20, 30], counts: [2, 6, 11, 8, 3], under: 1, over: 2, from: '2026-10-07T00:00:00Z', to: '2026-10-07T16:33:06Z', marks: { p50: 12.5, p95: 24 } };
const OLD_HIST = { edges: [0, 10, 20, 30], counts: [4, 4, 4], under: 0, over: 0, marks: { p50: 15 } };
/** A producer's `hist` on sppm's latest point (and an older, smaller one): the newest is drawn, one bar per count over
 *  its edges, each mark a line at its value; a point that carries one draws its own; a point without draws none. */
export const Distribution = {
  name: 'Drill-down · the latest distribution',
  render: render('hist on sppm\'s latest point and an older one', (f, rows, cat) => {
    const mine = wholeRows(rows, 'sppm').sort((a, b) => ms(a.t) - ms(b.t));
    mine[mine.length - 1].hist = HIST;
    mine[mine.length - 4].hist = OLD_HIST;
    cat.kpis.find((k) => k.id === 'sppm').histogram = { of: 'picks per minute of each synthetic run' };
  }),
  play: async ({ canvasElement }) => {
    await head(canvasElement);
    const { el } = await peekKpi('sppm');
    const ec = (await ecOf(el, 'vtk-hist')).chart;
    const bins = ec.getOption().series.find((s) => s.id === 'hist-bins');
    // one bar per count, spanning its own two edges, as tall as its count
    await expect(bins.markArea.data.length).toBe(HIST.counts.length);
    await expect(bins.markArea.data.map(([a, b]) => [a.xAxis, b.xAxis, b.yAxis])).toEqual(HIST.counts.map((c, i) => [HIST.edges[i], HIST.edges[i + 1], c]));
    const grid = ec.getModel().getComponent('grid', 0).coordinateSystem.getRect();
    const px = (v) => ec.convertToPixel({ xAxisIndex: 0 }, v);
    // the bars sit one after another across the plot, in edge order, from its left edge to its right (pixels)
    for (let i = 0; i < HIST.counts.length; i++) await expect(px(HIST.edges[i + 1])).toBeGreaterThan(px(HIST.edges[i]));
    await expect(px(HIST.edges[0])).toBeCloseTo(grid.x, 0);
    await expect(px(HIST.edges[HIST.counts.length])).toBeCloseTo(grid.x + grid.width, 0);
    // each mark a labelled vertical line at its value, inside the plot
    const lines = bins.markLine.data;
    await expect(lines.map((d) => [d.mark, d.xAxis])).toEqual(Object.entries(HIST.marks));
    for (const d of lines) {
      await expect(px(d.xAxis)).toBeGreaterThan(grid.x);
      await expect(px(d.xAxis)).toBeLessThan(grid.x + grid.width);
      await expect(d.name.startsWith(`${d.mark} `)).toBe(true);
    }
    const cap = el.querySelector('[data-testid="vtk-hist-caption"]').textContent;
    await expect(cap).toContain('33 samples (30 in the 5 bins + 1 under');
    await expect(cap).toContain('picks per minute of each synthetic run');
    // a catalog whose unit of iteration is the run: no agent-time chart; sppm's children are in other units: no breakdown
    await expect(el.querySelector('[data-testid="vtk-usage"]')).toBeNull();
    await expect(el.querySelector('[data-testid="vtk-breakdown-chart"]')).toBeNull();
    // the point that carries it draws its own; the point just before it carries none and draws none
    const pts = window.VT.kpi.load(TRACK).data.series.filter((p) => p.kpi === 'sppm' && !p.slice && !isRef(p)).sort((a, b) => ms(a.t) - ms(b.t));
    await peek([{ type: 'kpi', id: 'sppm' }, { type: 'point', id: `sppm@${pts[pts.length - 1].t}` }]);
    const own = await ecOf(el.querySelector('.vtk-dd-deep'), 'vtk-hist');
    await expect(own.chart.getOption().series[0].markArea.data.length).toBe(HIST.counts.length);
    const before = pts[pts.length - 2];
    await peek([{ type: 'kpi', id: 'sppm' }, { type: 'point', id: `sppm@${before.t}` }]);
    await until(() => el.dataset.level === 'point' && !el.querySelector('.vtk-dd-deep [data-testid="vtk-hist"]'), 'the earlier point, with no histogram');
    await expect(before.hist).toBeUndefined();
  },
};

const P50 = 'compute_p50_s', MS = 'compute_mean_ms';
/** compute_mean_s's children: compute_p95_s and a p50 in seconds (same unit, same reading times) beside it; one in
 *  milliseconds is left out. Grouped bars, never stacked: each child's bar beside its parent's, measured. */
export const Breakdown = {
  name: 'Drill-down · the KPIs under it, beside it',
  render: render('compute_mean_s with a p50 child in s and a child in ms', (f, rows, cat) => {
    for (const p of wholeRows(rows, 'compute_mean_s')) {
      rows.push(Object.assign(clone(p), { kpi: P50, value: p.value * 0.9 }));
      rows.push(Object.assign(clone(p), { kpi: MS, value: p.value * 1000 }));
    }
    const base = cat.kpis.find((k) => k.id === 'compute_p95_s');
    cat.kpis.push(Object.assign(clone(base), { id: P50, title: 'Computation time p50', parent: 'compute_mean_s', level: 2 }),
      Object.assign(clone(base), { id: MS, title: 'Computation time in ms', unit: 'ms', parent: 'compute_mean_s', level: 2 }));
    const row = kpiRow(f, 'compute_p95_s');
    f.kpis.push(Object.assign(clone(row), { id: P50, title: 'Computation time p50', level: 2 }), Object.assign(clone(row), { id: MS, title: 'Computation time in ms', unit: 'ms', level: 2 }));
  }),
  play: async ({ canvasElement }) => {
    await head(canvasElement);
    const { el } = await peekKpi('compute_mean_s');
    const ec = (await ecOf(el, 'vtk-breakdown-chart')).chart;
    await expect(el.querySelector('.vtk-dd-kids h3').textContent).toMatch(/^Grasp computation time beside the KPIs under it/);
    const series = ec.getOption().series;
    // the parent first, then each child in its unit; the child in ms is not among them
    await expect(series.map((s) => s.id)).toEqual(['kid-compute_mean_s', 'kid-compute_p95_s', `kid-${P50}`]);
    for (const s of series) await expect(s.stack).toBeUndefined();
    // the readings: the last 12 the parent shares with its children, each bar the producer's own value there
    const doc = window.VT.kpi.load(TRACK).data;
    const at = (id) => { const o = new Map(); for (const p of doc.series) if (p.kpi === id && !p.slice && !isRef(p) && !o.has(ms(p.t))) o.set(ms(p.t), p.value); return o; };
    const times = [...at('compute_mean_s').keys()].sort((a, b) => a - b).slice(-12);
    await expect(ec.getOption().xAxis[0].data.length).toBe(times.length);
    for (const s of series) await expect(s.data).toEqual(times.map((t) => at(s.id.slice(4)).get(t)));
    // side by side: within each reading, the bars' pixel spans never overlap and keep the series order
    for (let j = 0; j < times.length; j++) {
      const boxes = series.map((s, i) => ec.getModel().getSeriesByIndex(i).getData().getItemLayout(j));
      for (let i = 1; i < boxes.length; i++) await expect(boxes[i].x).toBeGreaterThanOrEqual(boxes[i - 1].x + boxes[i - 1].width - 0.5);
    }
  },
};

const HOURS = [3600, 7200, 0, 5400, 1800, 9000, 3600];
/** A KPI read once a day: vt state's worked_daily (7 local days) as bars in agent hours, the KPI's newest point of each
 *  UTC day as a line on its own axis, with a gap (never 0) on a day with no point. */
export const AgentTime = {
  name: 'Drill-down · agent time vs a per-day KPI',
  render: render('unit_of_iteration day; worked_daily of 7 days', (f, rows, cat) => {
    cat.unit_of_iteration = 'day';
    // the 7 days ending the day after sppm's latest point (UTC): that last day has no point
    const end = Date.parse(LATEST_T) + 86400000;
    f.worked_daily = HOURS.map((s, i) => ({ date: new Date(end - (6 - i) * 86400000).toISOString().slice(0, 10), s }));
  }),
  play: async ({ canvasElement }) => {
    await head(canvasElement);
    const { el } = await peekKpi('sppm');
    const ec = (await ecOf(el, 'vtk-usage')).chart;
    const days = window.VT.B.track(TRACK).data.worked_daily;
    const [bars, line] = ec.getOption().series;
    await expect(bars.name).toBe("agent hours (vt state's, not a KPI)");
    await expect(bars.data).toEqual(HOURS.map((s) => s / 3600));
    // each bar as tall as its hours on the left axis (pixels)
    const base = ec.convertToPixel({ yAxisIndex: 0 }, 0);
    for (let j = 0; j < 7; j++) {
      const box = ec.getModel().getSeriesByIndex(0).getData().getItemLayout(j);
      await expect(Math.abs(box.height)).toBeCloseTo(base - ec.convertToPixel({ yAxisIndex: 0 }, bars.data[j]), 0);
    }
    // the line: the newest counted point of each UTC day on the right axis, null (a gap, never 0) on a day with none
    const doc = window.VT.kpi.load(TRACK).data;
    const newest = {};
    for (const p of doc.series) if (p.kpi === 'sppm' && !p.slice && !isRef(p)) { const d = new Date(ms(p.t)).toISOString().slice(0, 10); if (!newest[d] || ms(p.t) >= ms(newest[d].t)) newest[d] = p; }
    await expect(line.data).toEqual(days.map((r) => (newest[r.date] ? newest[r.date].value : null)));
    await expect(line.yAxisIndex).toBe(1);
    await expect(line.connectNulls).toBe(false);
    const gaps = line.data.map((v, j) => (v == null ? j : -1)).filter((j) => j >= 0);
    await expect(gaps).toContain(6);
    await expect(line.data.some((v) => typeof v === 'number')).toBe(true);
    // laid out: the line's points (ECharts' flat [x0, y0, x1, y1, …]) put a measured day inside the plot and leave a
    // gap day's height NaN (no point, no segment through it)
    const pts = ec.getModel().getSeriesByIndex(1).getData().getLayout('points');
    const plot = ec.getModel().getComponent('grid', 0).coordinateSystem.getRect();
    await expect(pts.length).toBe(14);
    for (let j = 0; j < 7; j++) {
      const y = pts[2 * j + 1];
      await expect(gaps.includes(j) ? Number.isNaN(y) : y >= plot.y && y <= plot.y + plot.height, `day ${j}: y ${y}`).toBe(true);
    }
    await expect(el.querySelector('[data-testid="vtk-usage-caption"]').textContent).toMatch(/local calendar day.*UTC day/);
  },
};

// the synthetic runs file's last twelve run ids (fixtures/spaces/work/producers/syn/runs_table.jsonl)
const LATEST_IDS = ['r23-graspnet1b-seen', 'r23-graspnet1b-novel', 'r23-clutter6d-hard', 'r24-graspnet1b-seen', 'r24-graspnet1b-novel', 'r24-clutter6d-hard',
  'r25-graspnet1b-seen', 'r25-graspnet1b-novel', 'r25-clutter6d-hard', 'r26-graspnet1b-seen', 'r26-graspnet1b-novel', 'r26-clutter6d-hard'];
const MISSING = 'r-not-in-the-runs-file';
/** The runs behind the latest reading: exactly its source.run_ids the runs file has (one it lacks is never listed), ten
 *  rows, then how many more; a row opens that run. */
export const LatestRuns = {
  name: 'Drill-down · runs behind the latest reading',
  render: render('sppm\'s latest point names 12 runs of the file and one it lacks', (f, rows) => {
    wholeRows(rows, 'sppm').find((p) => ms(p.t) === ms(LATEST_T)).source.run_ids = LATEST_IDS.concat([MISSING]);
  }),
  play: async ({ canvasElement }) => {
    await head(canvasElement);
    const { el } = await peekKpi('sppm');
    const rows = await until(() => { const r = el.querySelectorAll('[data-testid="vtk-latest-runs"] [data-testid="vtk-run-row"]'); return r.length ? [...r] : null; }, 'the latest runs');
    // the runs file's rows those ids name, in its order: the missing id is never listed
    const found = window.VT.kpi.load(TRACK).data.runs.filter((r) => LATEST_IDS.includes(r.run_id) || r.run_id === MISSING).map((r) => r.run_id);
    await expect(found.length).toBe(LATEST_IDS.length);
    await expect(rows.map((r) => r.dataset.runId)).toEqual(found.slice(0, 10));
    await expect(el.querySelector('[data-testid="vtk-latest-runs-more"]').textContent).toBe(`${found.length - 10} more`);
    rows[0].querySelector('[data-vtk="run"]').click();
    const run = await until(() => el.querySelector('.vtk-dd-deep [data-testid="vtk-run"]'), 'the run');
    await expect(run.querySelector('h2').textContent).toBe(found[0]);
  },
};
