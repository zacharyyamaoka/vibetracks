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
const parse = (text) => String(text || '').split('\n').filter(Boolean).map((l) => JSON.parse(l));
const dump = (rows) => rows.map((r) => JSON.stringify(r)).join('\n') + '\n';
const isRef = (p) => (p.labels || {}).role === 'reference';
const ms = (t) => Date.parse(t);

/** The synthetic set with t-claim's track file and series changed by fn(file, rows), as vt state would write them. */
function variant(set, note, fn) {
  const file = clone(set.get(FILE));
  const rows = parse(set.get(SERIES));
  fn(file, rows);
  return derive(set, { [FILE]: file }, note, { [SERIES]: dump(rows) });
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
    const { chart } = await peek([{ type: 'kpi', id: 'sppm' }]);
    const order = chart.model.panels.map((p) => p.id);
    for (const id of ['sppm', 'success_rate']) {
      const labels = yLabels(chart, order.indexOf(id));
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
    const { chart } = await peek([{ type: 'kpi', id: 'sppm' }]);
    const edges = JSON.parse(chart.dataset.edges || '{}');
    await expect((edges.sppm || []).some((t) => /^↑ target 60/.test(t))).toBe(true);
    const frame = chart.chart.getOption().series.find((s) => s.id === 'frame-success_rate');
    const at = frame.markLine.data.filter((d) => d.yAxis === 0.55);
    await expect(at.length).toBe(1);
    await expect(at[0].label.formatter).toBe('gate ≥ 55.0 % · target 55.0 %');
    const byValue = {};
    for (const s of chart.chart.getOption().series.filter((x) => /^frame-/.test(x.id))) {
      for (const d of s.markLine.data) if (d.yAxis != null) { const k = `${s.id}@${d.yAxis}`; byValue[k] = (byValue[k] || 0) + 1; }
    }
    await expect(Object.values(byValue).every((n) => n === 1)).toBe(true);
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
    const { chart } = await peek([{ type: 'kpi', id: 'sppm' }]);
    const i = chart.model.panels.findIndex((p) => p.id === 'success_rate');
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
