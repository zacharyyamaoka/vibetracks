// The polish round's views items (W-01 … W-12), each found by round 2's provers on the real spaces (rig, grasping,
// aruco-studio, ruckig, kincal, fivebar, vibetracks, bernini3d, the top-level tracks) and written here on the committed
// SYNTHETIC bundle (this repo is public): each story derives t-claim / t-subagent the way vt state would write the case,
// mounts the real page, and MEASURES what was drawn (rects, chart option data, zrender text boxes), never DOM presence
// alone. Zach's bar: "make sure that like its actually working etc (the graphs are tracking, the tests run, etc.)";
// P6: the browser only displays: it never computes a state word, a headline, a slice ranking or a count.
import { expect } from 'storybook/test';
import '@home/spec.css';
import '@home/panel.css';
import '@home/spec.js';
import '@home/panel.js';
import { page, derive, clone, until, HOME } from '../_shared/page.js';
import { PAGE, PHONE } from '../_shared/layers.js';
import { cleanup } from '../patterns/_tabs.js';
// WHY the vendored ECharts itself: the page loads exactly this file lazily (kpi-chart.js K.echarts); importing it sets
// window.echarts first, so the drill-down draws with the same build and no network
import '@home/vendor/echarts/echarts.common.min.js';

const TRACK = 't-claim';
const FILE = `tracks/${TRACK}.json`;
const SYN = 'f/work/self/producers/syn';
const SERIES = `${SYN}/kpi_series.jsonl`;
const CATALOG = `${SYN}/kpi_catalog.json`;
const parse = (text) => String(text || '').split('\n').filter(Boolean).map((l) => JSON.parse(l));
const dump = (rows) => rows.map((r) => JSON.stringify(r)).join('\n') + '\n';
const isRef = (p) => (p.labels || {}).role === 'reference';
const whole = (p) => !p.slice || !Object.keys(p.slice).length;
const ms = (t) => Date.parse(t);
const text = (el) => (el ? el.textContent.replace(/\s+/g, ' ').trim() : '');
// WHY checkVisibility too: a closed <details> hides its content with content-visibility, and a rect read inside it
// forces a layout and comes back non-zero
const visible = (el) => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0 && (!el.checkVisibility || el.checkVisibility()); };
const noSideScroll = () => document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1;

/** The synthetic set with state.json, track files, the producer's series and catalog changed by fn, as vt state (and the
 *  producer) would write them for the case. */
function variant(set, note, fn) {
  const state = clone(set.get('state.json'));
  const files = {};
  const file = (id) => (files[`tracks/${id}.json`] = files[`tracks/${id}.json`] || clone(set.get(`tracks/${id}.json`)));
  const rows = parse(set.get(SERIES));
  const catalog = JSON.parse(set.get(CATALOG));
  const extra = {};
  fn({ state, file, rows, catalog, text: extra, summary: (id) => state.tracks.find((t) => t.id === id) });
  return derive(set, Object.assign({ 'state.json': state }, files), note, Object.assign({ [SERIES]: dump(rows), [CATALOG]: JSON.stringify(catalog) }, extra));
}
const at = (route) => (note, fn) => (args, ctx) => {
  if (window.VT.kpi && window.VT.kpi.drilldowns) delete window.VT.kpi.drilldowns[TRACK];
  try { history.replaceState(null, '', location.pathname + location.search); } catch (e) { /* ok */ }
  // a fresh route each render: a tab switch writes route.query.tab, which must not carry into the next story
  return page(ctx, (set) => ({ set: variant(set, note, fn), route: clone(route) }));
};
const overview = at({ name: 'track', id: TRACK, query: {} });
const kpiRow = (f, id) => f.kpis.find((k) => k.id === id);

/** The KPI head once THIS story's document is assembled (the page keeps the last one on screen while a new one is). */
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

// ------------------------------------------------------------------ measuring labels (W-03, W-12)
const meet = (a, b) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;
const rectOf = (el) => { const r = el.getBoundingClientRect(); return { x: r.left, y: r.top, w: r.width, h: r.height }; };
/** The mini chart's labels and marks, as the browser laid them out. */
function miniBoxes(tile) {
  const svg = tile.querySelector('.vtk-mini-svg');
  return { svg, texts: [...svg.querySelectorAll('text')].map((t) => Object.assign(rectOf(t), { text: t.textContent, el: t })),
    marks: [...svg.querySelectorAll('.vtk-mk')].map((m) => Object.assign(rectOf(m), { latest: m.classList.contains('latest') })) };
}
/** Every pair that overprints: label on label, label on mark. */
function overprints({ texts, marks }) {
  const out = [];
  for (let i = 0; i < texts.length; i++) {
    for (let j = i + 1; j < texts.length; j++) if (meet(texts[i], texts[j])) out.push(`"${texts[i].text}" on "${texts[j].text}"`);
    for (const m of marks) if (meet(texts[i], m)) out.push(`"${texts[i].text}" on a mark at ${Math.round(m.x)},${Math.round(m.y)}`);
  }
  return out;
}
/** Panel i of a drill-down chart: the texts ECharts drew inside its plot (and its right margin), and its marks. */
function panelBoxes(chart, i) {
  const ec = chart.chart;
  const g = ec.getModel().getComponent('grid', i).coordinateSystem.getRect();
  const texts = [];
  for (const el of ec.getZr().storage.getDisplayList(true)) {
    if (!el.style || el.style.text == null || el.invisible || el.ignore || String(el.style.text) === '') continue;
    const r = el.getBoundingRect().clone();
    if (el.transform) r.applyTransform(el.transform);
    // the plot and its right margin: the y-axis labels sit left of the plot, the title above it, the dates below
    if (r.y + r.height > g.y + 1 && r.y < g.y + g.height - 1 && r.x >= g.x - 1) texts.push({ text: String(el.style.text), x: r.x, y: r.y, w: r.width, h: r.height });
  }
  const marks = [];
  for (const s of ec.getOption().series) {
    if (!/^(lane|line)-/.test(s.id) || s.xAxisIndex !== i) continue;
    for (const d of s.data) {
      const [x, y] = ec.convertToPixel({ xAxisIndex: i, yAxisIndex: i }, Array.isArray(d) ? d : d.value);
      const size = (d && d.symbolSize) || s.symbolSize || 8;
      if (x >= g.x - 1 && x <= g.x + g.width + 1) marks.push({ x: x - size / 2, y: y - size / 2, w: size, h: size });
    }
  }
  return { texts, marks };
}

export default {
  title: 'Pages/Track · Polish (views)',
  tags: ['autodocs'],
  parameters: { ...PAGE.parameters, ...HOME, data: 'synthetic', docs: { ...HOME.docs, description: { component: 'The polish round\'s views items, each measured on the real page over a synthetic bundle derived for the case: the L0 tile is vt state\'s headline, labels never overprint, every point is a table row, moving slices are vt state\'s, a share\'s axis stays within 0–100 %, problems read as words, host-local refs by name, the footer says what hollow means, live unknown reads unknown, a spec run in progress shows, the target line is labelled, and the page reflows beside the side panel.' } } },
  beforeEach: () => { const undo = cleanup(); return () => { unpeek(); undo(); }; },
};

// ------------------------------------------------------------------ W-01: the L0 tile is vt state's headline
/** Two level-0 KPIs and vibe-headline on the second (rig: twin_gap first, stations_twinned the headline): the tile
 *  labelled "the track's headline KPI" draws state's headline, the first L0 moves among the other tiles. */
export const W01HeadlineTile = {
  name: 'W-01 · the L0 tile is state\'s headline',
  render: overview('two L0 KPIs, headline on the second', ({ file, summary }) => {
    const f = file(TRACK);
    kpiRow(f, 'success_rate').level = 0;
    const sr = kpiRow(f, 'success_rate');
    for (const s of [summary(TRACK), f.summary]) {
      s.headline = { kpi: 'success_rate', title: 'Grasp success rate', value: sr.latest.value, unit: '', status: 'measured', t: sr.latest.t,
        delta_7d: sr.change, direction: 'higher', target: 0.8, format: 'percent' };
      s.answer.improving = Object.assign({}, s.answer.improving, { kpi: 'success_rate', from: sr.latest.value - sr.change, to: sr.latest.value });
    }
  }),
  play: async ({ canvasElement }) => {
    const tile = await head(canvasElement);
    const VT = window.VT;
    const t = VT.findTrack(TRACK);
    await expect(t.headline.kpi).toBe('success_rate');
    await expect(tile.dataset.kpiId).toBe(t.headline.kpi);
    await expect(text(tile.querySelector('.vtk-tv'))).toContain(VT.kpi.fmt(t.headline.value, { format: 'percent' }));
    await expect(tile.querySelector('.vtk-mini-svg').getAttribute('aria-label')).toMatch(/^Grasp success rate:/);
    // the first L0 is one of the other tiles now, never dropped
    await expect([...canvasElement.querySelectorAll('[data-testid="vtk-l1"]')].map((b) => b.dataset.kpiId)).toContain('sppm');
  },
};

// ------------------------------------------------------------------ W-03: labels never overprint
const CANDIDATES = [[10, 14.25], [20, 14.31], [30, 14.27]];
/** headline_role champion and three candidates logged right after the champion at nearly its value (ruckig: four lane
 *  points after the release point): the latest label sits on no later mark, on the Overview and in the drill-down. */
export const W03LatestOverLaterPoints = {
  name: 'W-03 · the latest label never sits on later points',
  render: overview('headline_role champion + 3 near candidates after it', ({ file, rows }) => {
    const f = file(TRACK);
    kpiRow(f, 'sppm').headline_role = 'champion';
    const lt = ms(kpiRow(f, 'sppm').latest.t);
    for (const [min, value] of CANDIDATES) rows.push({ schema: 'vt-kpi-point/1', kpi: 'sppm', t: new Date(lt + min * 60000).toISOString(), value, n: 30, status: 'measured', labels: { model: 'M5.cand', role: 'candidate', lane: 'models' }, source: { run_ids: [] } });
  }),
  play: async ({ canvasElement }) => {
    const tile = await head(canvasElement);
    const mini = miniBoxes(tile);
    await expect(mini.texts.some((t) => t.el.dataset.testid === 'vtk-mini-latest')).toBe(true);
    await expect(overprints(mini), 'the mini chart').toEqual([]);
    const { chart } = await peek([{ type: 'kpi', id: 'sppm' }]);
    const drill = panelBoxes(chart, 0);
    await expect(drill.texts.some((t) => t.text === window.VT.kpi.fmt(kpiRow(window.VT.B.track(TRACK).data, 'sppm').latest.value, {}))).toBe(true);
    await expect(overprints(drill), 'the drill-down').toEqual([]);
  },
};
/** The oracle (labels.role reference) re-measured at the latest build at nearly the latest value (grasping: its latest value printed over the oracle's word):
 *  the oracle's label and the latest label never overprint. */
export const W03OracleNearLatest = {
  name: 'W-03 · the oracle label and the latest label apart',
  render: overview('oracle 14.4 at the latest build', ({ file, rows }) => {
    const f = file(TRACK);
    rows.push({ schema: 'vt-kpi-point/1', kpi: 'sppm', t: kpiRow(f, 'sppm').latest.t, value: 14.4, status: 'measured', labels: { model: 'M1.oracle_exact', role: 'reference' }, source: { run_ids: [] } });
  }),
  play: async ({ canvasElement }) => {
    const tile = await head(canvasElement);
    const mini = miniBoxes(tile);
    await expect(mini.texts.some((t) => /oracle/.test(t.text))).toBe(true);
    await expect(overprints(mini), 'the mini chart').toEqual([]);
    const { chart } = await peek([{ type: 'kpi', id: 'sppm' }]);
    const drill = panelBoxes(chart, 0);
    await expect(drill.texts.some((t) => /oracle/.test(t.text))).toBe(true);
    await expect(overprints(drill), 'the drill-down').toEqual([]);
  },
};
/** A static reference line inside the points (aruco-studio's suggested threshold): its label sits on no mark and
 *  under no other label. */
export const W03ReferenceLine = {
  name: 'W-03 · a reference line\'s label sits on no mark',
  render: overview('reference line at 13.2, a long label', ({ catalog }) => {
    catalog.kpis.find((k) => k.id === 'sppm').reference_lines = [{ value: 13.2, label: 'feels instant: a long suggested line, not a gate' }];
  }),
  play: async ({ canvasElement }) => {
    const tile = await head(canvasElement);
    const mini = miniBoxes(tile);
    await expect(mini.texts.some((t) => /feels instant/.test(t.text))).toBe(true);
    await expect(overprints(mini), 'the mini chart').toEqual([]);
    const { chart } = await peek([{ type: 'kpi', id: 'sppm' }]);
    const drill = panelBoxes(chart, 0);
    await expect(drill.texts.some((t) => /feels instant/.test(t.text))).toBe(true);
    await expect(overprints(drill), 'the drill-down').toEqual([]);
  },
};

// ------------------------------------------------------------------ W-04: one table row per point
/** A candidate logged at the champion's own time (grasping: two headline points at one t): the table lists both. */
export const W04EveryPoint = {
  name: 'W-04 · the table view keeps points that share a time',
  render: overview('a second sppm point at the latest t', ({ file, rows }) => {
    const f = file(TRACK);
    rows.push({ schema: 'vt-kpi-point/1', kpi: 'sppm', t: kpiRow(f, 'sppm').latest.t, value: 13.01, n: 30, status: 'measured', labels: { model: 'M5.cand', role: 'candidate', lane: 'models' }, source: { run_ids: [] } });
  }),
  play: async ({ canvasElement }) => {
    await head(canvasElement);
    const { el, chart } = await peek([{ type: 'kpi', id: 'sppm' }]);
    const doc = window.VT.kpi.load(TRACK).data;
    const mine = doc.series.filter((p) => p.kpi === 'sppm' && whole(p) && !isRef(p));
    await expect(JSON.parse(chart.dataset.points).sppm).toBe(mine.filter((p) => typeof p.value === 'number').length);
    const table = el.querySelector('.vtk-table');
    const n = Number((/every point \((\d+)\)/.exec(text(table.querySelector('summary'))) || [])[1]);
    const rowsDrawn = [...table.querySelectorAll('tbody tr')];
    await expect(n).toBe(rowsDrawn.length);
    // the focused KPI's column: one value per point (the 13.01 candidate among them)
    const col = [...table.querySelectorAll('thead th')].findIndex((th) => text(th) === 'Successful picks per minute');
    const cells = rowsDrawn.map((r) => text(r.children[col])).filter((s) => s && s !== '—');
    await expect(cells.length).toBe(mine.length);
    await expect(cells).toContain(window.VT.kpi.fmt(13.01, { unit: 'picks/min' }));
  },
};

// ------------------------------------------------------------------ W-05: moving slices are vt state's
/** The drill-down's "Moving slices" are the track file's kpis[].moving, in vt state's order, with its numbers. */
export const W05MovingFromState = {
  name: 'W-05 · moving slices from vt state',
  render: overview('as vt state wrote it', () => {}),
  play: async ({ canvasElement }) => {
    await head(canvasElement);
    const { el } = await peek([{ type: 'kpi', id: 'sppm' }]);
    const moving = kpiRow(window.VT.B.track(TRACK).data, 'sppm').moving;
    await expect(moving.slices.length).toBeGreaterThan(1);
    const items = [...el.querySelectorAll('[data-testid="vtk-moving-item"]')];
    await expect(items.map((b) => `${b.dataset.facet}=${b.dataset.value}`)).toEqual(moving.slices.map((s) => `${s.facet}=${s.value}`));
    const K = window.VT.kpi;
    const unit = { unit: 'picks/min' };
    for (const [i, s] of moving.slices.entries()) {
      await expect(Number(items[i].dataset.change)).toBe(s.change);
      await expect(text(items[i])).toContain(`${K.fmt(s.from, unit)} → ${K.fmt(s.to, unit)}`);
      await expect(items[i].getAttribute('title')).toContain(`${s.points} point`);
    }
  },
};
/** A track file with no moving field (an older bundle, or no counted slice points): nothing is shown, never a list the
 *  browser worked out from the rows. */
export const W05NoMovingNoList = {
  name: 'W-05 · no moving field: no list',
  render: overview('kpis[].moving absent', ({ file }) => { delete kpiRow(file(TRACK), 'sppm').moving; }),
  play: async ({ canvasElement }) => {
    await head(canvasElement);
    const { el } = await peek([{ type: 'kpi', id: 'sppm' }]);
    const host = el.querySelector('[data-testid="vtk-moving"]');
    await expect(el.querySelectorAll('[data-testid="vtk-moving-item"]').length).toBe(0);
    await expect(host.dataset.count).toBe('0');
  },
};
/** Twelve kept and four omitted: five shown, the rest one click away, and the four vt state left out said as such. */
export const W05MovingCapped = {
  name: 'W-05 · moving slices past the cap',
  render: overview('7 moving slices, 4 omitted', ({ file }) => {
    const mv = kpiRow(file(TRACK), 'sppm').moving;
    const base = mv.slices[0];
    mv.slices = Array.from({ length: 7 }, (_, i) => Object.assign(clone(base), { slice: { env: `env-${i}` }, value: `env-${i}`, from: 10 + i, to: 12 + i, change: 2 - i * 0.1 }));
    mv.omitted = 4;
  }),
  play: async ({ canvasElement }) => {
    await head(canvasElement);
    const { el } = await peek([{ type: 'kpi', id: 'sppm' }]);
    const shown = [...el.querySelectorAll('[data-testid="vtk-moving-item"]')].filter(visible);
    await expect(shown.map((b) => b.dataset.value)).toEqual(['env-0', 'env-1', 'env-2', 'env-3', 'env-4']);
    await expect(el.querySelectorAll('[data-testid="vtk-moving-item"]').length).toBe(7);
    await expect(text(el.querySelector('[data-testid="vtk-moving"]'))).toContain('4 more');
  },
};

// ------------------------------------------------------------------ W-06: a share's axis stays within 0–100 %
/** Every success_rate point at 100 % (vibetracks' "Backend tests": an axis of 90–110 %): the axis never passes 100 %. */
export const W06ShareAxis = {
  name: 'W-06 · a share\'s axis stays within 0–100 %',
  render: overview('success_rate 100 % at every point', ({ file, rows }) => {
    for (const p of rows) if (p.kpi === 'success_rate' && whole(p) && !isRef(p)) p.value = 1;
    Object.assign(kpiRow(file(TRACK), 'success_rate'), { latest: Object.assign(kpiRow(file(TRACK), 'success_rate').latest, { value: 1 }), best: 1, change: 0, trend: 'flat' });
  }),
  play: async ({ canvasElement }) => {
    await head(canvasElement);
    const { chart } = await peek([{ type: 'kpi', id: 'success_rate' }]);
    const axis = chart.chart.getModel().getComponent('yAxis', 0).axis;
    const [lo, hi] = axis.scale.getExtent();
    await expect(hi).toBeLessThanOrEqual(1 + 1e-9);
    await expect(lo).toBeGreaterThanOrEqual(0);
    const labels = axis.getViewLabels().map((l) => l.formattedLabel).filter(Boolean);
    for (const l of labels) await expect(parseFloat(l)).toBeLessThanOrEqual(100);
  },
};

// ------------------------------------------------------------------ W-07: a problem reads "where: what"
export const W07ProblemWords = {
  name: 'W-07 · a state problem reads as words',
  render: overview('a problem object', ({ file }) => {
    file(TRACK).problems = [{ where: 'tracks/t-claim.md', what: "vibe-parent 'nowhere' is no track in space work; shown at top level" }];
  }),
  play: async ({ canvasElement }) => {
    const banner = await until(() => canvasElement.querySelector('[data-testid="vt-track-files-problem"]'), 'the problem banner');
    await expect(text(banner)).toBe("tracks/t-claim.md: vibe-parent 'nowhere' is no track in space work; shown at top level");
    await expect(text(banner)).not.toMatch(/[{}"]/);
  },
};

/** The sibling path: state.json's own problems in the Home's footer read as words too. */
export const W07HomeProblemWords = {
  name: 'W-07 · a state problem reads as words on the Home',
  render: at({ name: 'home' })('a state.json problem object', ({ state }) => {
    state.problems = [{ where: 'space.yaml', what: 'writer host not pinned on this machine' }];
  }),
  play: async ({ canvasElement }) => {
    const foot = await until(() => canvasElement.querySelector('[data-testid="vt-home-foot"]'), 'the footer');
    await expect(text(foot)).toContain('1 problem: space.yaml: writer host not pinned on this machine');
    await expect(text(foot)).not.toMatch(/[{}"]/);
  },
};

// ------------------------------------------------------------------ W-08: host-local refs by name
const KEY = { readme: 'f/local/0123456789abcdef', report: 'f/local/fedcba9876543210', tab: 'f/local/00112233aabbccdd' };
const localRefs = (names) => ({ file, text: extra }) => {
  const f = file(TRACK);
  f.refs = Object.assign({}, f.refs, { readme: KEY.readme, reports: [KEY.report], tabs: [{ title: 'Matrix', ref: KEY.tab }] });
  if (names) f.refs.names = { [KEY.readme]: 'README.md', [KEY.report]: 'roadmap-2026-10-04.html', [KEY.tab]: 'matrix.html' };
  else delete f.refs.names;
  extra[KEY.readme] = '# A local README\n\nRead on this machine only.\n';
  extra[KEY.report] = '<!doctype html><title>r</title><p>a report</p>';
  extra[KEY.tab] = '<!doctype html><title>t</title><p>a tab</p>';
};
const hasKey = (s) => /[0-9a-f]{16}/.test(s);
/** A README, a report and a custom tab declared {local}: each named by its file name and "on this machine only", never
 *  by its opaque key. */
export const W08LocalNames = {
  name: 'W-08 · host-local refs by name',
  render: overview('readme, report and tab {local}, refs.names given', localRefs(true)),
  play: async ({ canvasElement }) => {
    const VT = window.VT;
    const src = await until(() => canvasElement.querySelector('[data-testid="vt-readme"] .vt-rd-src'), 'the README head');
    await expect(text(src)).toBe('README.md · on this machine only');
    await expect(hasKey(text(src)) || hasKey(src.getAttribute('title') || '')).toBe(false);
    VT.actions.pgtab({ dataset: { id: 'reports' } }); VT.render();
    const row = await until(() => canvasElement.querySelector('[data-testid="vt-report"]'), 'the report row');
    await expect(text(row)).toContain('roadmap-2026-10-04.html');
    await expect(text(row)).toContain('on this machine only');
    await expect(hasKey(text(row))).toBe(false);
    VT.actions.pgtab({ dataset: { id: 'custom-0' } }); VT.render();
    const note = await until(() => canvasElement.querySelector('.pg-body .pg-note'), 'the custom tab note');
    await expect(text(note)).toContain('matrix.html · on this machine only');
    await expect(hasKey(text(note))).toBe(false);
  },
};
/** The same refs from a bundle with no refs.names: still never the key ("a file on this machine only"). */
export const W08LocalNoNames = {
  name: 'W-08 · host-local refs with no names: never the key',
  render: overview('readme, report and tab {local}, no refs.names', localRefs(false)),
  play: async ({ canvasElement }) => {
    const VT = window.VT;
    const src = await until(() => canvasElement.querySelector('[data-testid="vt-readme"] .vt-rd-src'), 'the README head');
    await expect(text(src)).toContain('on this machine only');
    await expect(hasKey(text(src))).toBe(false);
    VT.actions.pgtab({ dataset: { id: 'reports' } }); VT.render();
    const row = await until(() => canvasElement.querySelector('[data-testid="vt-report"]'), 'the report row');
    await expect(hasKey(text(row))).toBe(false);
    await expect(text(row)).toContain('on this machine only');
  },
};

// ------------------------------------------------------------------ W-09: the footer says what hollow means
/** headline_role release while every point is a lane run (vibetracks: 34 hollow marks, the footer blaming a dirty
 *  tree): the footer names "not counted (champion)", and the catalog's own legend words for filled and hollow. */
export const W09FooterNotCounted = {
  name: 'W-09 · the footer says not counted',
  render: overview('headline_role release; catalog legend clean / dirty tree', ({ file, catalog }) => {
    kpiRow(file(TRACK), 'sppm').headline_role = 'release';
    catalog.marks = { shape_by: 'lane', legend: { filled: 'clean tree', hollow: 'dirty tree (a claim)' } };
  }),
  play: async ({ canvasElement }) => {
    const tile = await head(canvasElement);
    const foot = await until(() => canvasElement.querySelector('[data-testid="vt-kpi-computed"] > p.pg-note'), 'the footer');
    await expect(tile.querySelectorAll('.vtk-mk.uncounted').length).toBeGreaterThan(0);
    await expect(text(foot)).toContain('not counted (champion)');
    await expect(text(foot)).toContain('clean tree');
    await expect(text(foot)).toContain('dirty tree (a claim)');
  },
};

// ------------------------------------------------------------------ W-12: the mini chart's target line is labelled
/** A target inside the points (kincal: a dashed line with only a hover title): the line carries a visible label with its
 *  unit, beside it, on no mark. */
export const W12TargetLabel = {
  name: 'W-12 · the mini chart labels its target line',
  render: overview('sppm target 12.5 (inside the points)', ({ file }) => { kpiRow(file(TRACK), 'sppm').target = 12.5; }),
  play: async ({ canvasElement }) => {
    const tile = await head(canvasElement);
    const mini = miniBoxes(tile);
    const line = mini.svg.querySelector('line.vtk-gate[data-line="target"]');
    await expect(line).not.toBeNull();
    const label = mini.texts.find((t) => /^target 12\.5 picks\/min$/.test(t.text));
    await expect(label, mini.texts.map((t) => t.text).join(' | ')).toBeTruthy();
    const ly = line.getBoundingClientRect().top;
    await expect(Math.abs(label.y + label.h / 2 - ly)).toBeLessThan(14);
    await expect(overprints(mini)).toEqual([]);
  },
};

// ------------------------------------------------------------------ W-10: live unknown, not ingested
const agentsAt = (id) => at({ name: 'track', id, query: { tab: 'agents' } });
const LIVE_WHY = 'live unknown: the live file of fixture-host is from 2026-10-09 15:00Z, past its ttl 600 s';
const NOT_INGESTED = 'no agent events ingested on this machine yet (vt serve or vt tick ingests)';
/** K-07: a host's live file past its ttl: sessions.live and .working are null with a why. The Agents tab says "live
 *  unknown" in its label and above its rows, the Home's Agents column says "live unknown", never "no agents". */
const staleLive = ({ state }) => {
  for (const t of state.tracks) t.sessions = { live: null, working: null, total_7d: t.sessions ? t.sessions.total_7d : 0, why: LIVE_WHY };
  for (const i of state.inputs || []) i.live_fresh = false;
};
export const W10LiveUnknownAgents = {
  name: 'W-10 · live unknown: the Agents tab',
  render: agentsAt('t-subagent')('live file past its ttl', staleLive),
  play: async ({ canvasElement }) => {
    const tab = await until(() => canvasElement.querySelector('[data-testid="vt-track-tab-agents"]'), 'the Agents tab');
    await expect(text(tab)).toBe('Agents live unknown');
    const why = await until(() => canvasElement.querySelector('[data-testid="vt-agents-live-why"]'), 'the live line');
    await expect(text(why)).toContain(LIVE_WHY);
    await expect(canvasElement.querySelectorAll('[data-testid="vt-track-agent"]').length).toBeGreaterThan(0);
  },
};
export const W10LiveUnknownHome = {
  name: 'W-10 · live unknown: the Home',
  render: at({ name: 'home' })('live file past its ttl', staleLive),
  play: async ({ canvasElement }) => {
    const rows = await until(() => { const r = [...canvasElement.querySelectorAll('[data-testid="vt-home-track"]')]; return r.length ? r : null; }, 'the rows');
    for (const r of rows) {
      const a = r.querySelector('[data-testid="vt-home-agents"]');
      await expect(text(a), r.dataset.trackId).toBe('live unknown');
      await expect(a.getAttribute('title'), r.dataset.trackId).toBe(LIVE_WHY);
    }
  },
};
/** K-07 with nothing ingested (state.inputs [], every count null with the not-ingested why): the Home says "not
 *  ingested", never "agents unknown" or "no agents". */
export const W10NotIngestedHome = {
  name: 'W-10 · nothing ingested (K-07 shape): the Home',
  render: at({ name: 'home' })('inputs [], counts null', ({ state, file }) => {
    state.inputs = [];
    for (const t of state.tracks) { t.sessions = { live: null, working: null, total_7d: null, why: NOT_INGESTED }; file(t.id).sessions = []; }
  }),
  play: async ({ canvasElement }) => {
    const rows = await until(() => { const r = [...canvasElement.querySelectorAll('[data-testid="vt-home-track"]')]; return r.length ? r : null; }, 'the rows');
    for (const r of rows) await expect(text(r.querySelector('[data-testid="vt-home-agents"]')), r.dataset.trackId).toBe('not ingested');
  },
};
/** The summary says nothing was ingested (total_7d null with its why) while state.json carries no inputs list: the
 *  Agents tab reads the summary, "not ingested", never "No agent matched this track". */
export const W10NotIngestedAgents = {
  name: 'W-10 · nothing ingested, no inputs list: the Agents tab',
  render: agentsAt('t-needs')('no inputs key; counts null', ({ state, file }) => {
    delete state.inputs;
    for (const t of state.tracks) { t.sessions = { live: null, working: null, total_7d: null, why: NOT_INGESTED }; file(t.id).sessions = []; }
  }),
  play: async ({ canvasElement }) => {
    const empty = await until(() => canvasElement.querySelector('[data-testid="vt-agents-empty"]'), 'the empty state');
    await expect(text(empty)).toContain('No agent events ingested on this machine yet');
    await expect(text(empty)).not.toContain('No agent matched');
  },
};

// ------------------------------------------------------------------ W-11: a spec run from the writer shows
const TREE = 'f/work/self/producers/spec-claim/tree.json';
function specTree() {
  const check = { id: 'unit:tests/test_claim.py::test_floor', kind: 'check', title: 'test_floor', suite: 'unit', file: 'tests/test_claim.py', line: 7,
    status: 'pass', state: 'pass', stale: false, purpose: 'The success floor holds', run_id: 'spec-20261009T170000-0a1b2c-unit', sha: 'a1b2c3d4e5f6', dirty: false, children: [], bugs: {}, bug: null };
  const counts = (n) => Object.assign(n, { state: 'pass', total: 1, passed: 1, failed: 0, skipped: 0, stale: 0, suites: ['unit'], bugs: { total: 0, failing: 0 } });
  const root = counts({ id: 'track', kind: 'track', title: 'Claim fixture', children: [counts({ id: 'area:claim', kind: 'area', title: 'Claim', children: [check] })] });
  return { schema: 'vt-spec-tree/1', root, counts: { checks: 1, passed: 1, failed: 0, features: 0, features_with_checks: 0, unlinked: 1 },
    suites: [{ id: 'unit', title: 'Unit tests', state: 'pass', run: null }], head: { sha: 'a1b2c3d4e5f6', branch: 'main', dirty: false },
    results: 'producers/spec-claim', generated_at: '2026-10-09T17:00:00Z', problems: [] };
}
const SPEC = { pass: 1, fail: 0, notrun: 0, notests: 0, sha: 'a1b2c3d4e5f6', branch: 'main', t: '2026-10-09T17:00:00Z', lane_runs: 0, lane: null, failing: [], tree: TREE };
/** The process vt spec run registers: kind "spec-run", as vibetracks/spec/cli.py and api.py write it. */
const proc = (state, ended) => ({ id: `spec-20261009T185500-${state}`, kind: 'spec-run', label: 'Claim fixture · unit · headless', track: TRACK, state,
  started_at: '2026-10-09T18:59:30Z', ended_at: ended || null, log_url: null, results_url: null, cancel: null });
function panelWith(list) {
  const host = document.createElement('div');
  host.style.cssText = 'position:absolute;left:-9999px;top:0;width:420px;height:400px;overflow:hidden';
  document.body.append(host);
  window.VT.panel.mount({ host, embed: true, source: { processes: async () => list, results: async () => ({}), log: async () => ({ start: 0, size: 0, bytes: new Uint8Array() }) } });
  window.VT.panel.close();
  return host;
}
const specAt = (list) => (args, ctx) => {
  panelWith(list);
  return page(ctx, (set) => {
    const file = clone(set.get(FILE));
    file.spec = clone(SPEC);
    return { set: derive(set, { [FILE]: file }, 'spec + tree; vt serve lists a spec-run process', { [TREE]: JSON.stringify(specTree()) }), route: { name: 'track', id: TRACK, query: { tab: 'spec' } } };
  });
};
export const W11SpecRunGoing = {
  name: 'W-11 · a spec-run in progress shows',
  render: specAt([proc('running')]),
  play: async ({ canvasElement }) => {
    await until(() => (window.VT.panel.state().list || []).length, 'the panel to read the processes');
    window.VT.render();
    const busy = await until(() => canvasElement.querySelector('[data-testid="vt-spec-busy"]'), 'the run status');
    await expect(visible(busy)).toBe(true);
    await expect(text(busy)).toContain('Running Claim fixture · unit · headless');
  },
};
export const W11SpecRunLast = {
  name: 'W-11 · the last spec-run shows',
  render: specAt([proc('passed', '2026-10-09T19:01:00Z')]),
  play: async ({ canvasElement }) => {
    await until(() => (window.VT.panel.state().list || []).length, 'the panel to read the processes');
    window.VT.render();
    const last = await until(() => canvasElement.querySelector('[data-testid="vt-spec-last"]'), 'the last run');
    await expect(text(last)).toContain('Claim fixture · unit · headless, passed');
  },
};

// ------------------------------------------------------------------ W-02: the page reflows beside the side panel
/** The page's own side panel (V2, Claude's), mounted on <body> as app.js does, opened at a width. */
function openPanel(w) {
  const VT = window.VT;
  VT.panel.mount({ source: { processes: async () => [], results: async () => ({}), log: async () => ({ start: 0, size: 0, bytes: new Uint8Array() }) } });
  VT.panel.setSize({ w });
  VT.panel.open({ tab: 'results' });
  return document.querySelector('vt-panel');
}
function closePanel() {
  const VT = window.VT;
  VT.panel.setSize({ w: 420 });
  VT.panel.close();
  for (const el of document.querySelectorAll('vt-panel')) el.remove();
  document.documentElement.classList.remove('vpn-open');
}
/** Every cell of a grid table: shown cells are wider than a word's first letters, and none reaches under the panel. */
async function reflowed(table, panelLeft, what) {
  const cells = [...table.querySelectorAll('.pg-th > div, .pg-tr > div')].filter((c) => getComputedStyle(c).display !== 'none');
  for (const c of cells) {
    const r = c.getBoundingClientRect();
    await expect(r.right, `${what}: "${text(c).slice(0, 30)}" under the panel`).toBeLessThanOrEqual(panelLeft + 0.5);
    if (text(c)) await expect(r.width, `${what}: "${text(c).slice(0, 30)}" squashed`).toBeGreaterThanOrEqual(40);
  }
}
const DESKTOP = { globals: { viewport: { value: 'desktop', isRotated: false } } };
/** rig at 1440 px with the V2 side panel open (420 px): the Agents table's columns measured 0 px and Open sat under the
 *  panel. Every shown column keeps a usable width and stays left of the panel; nothing scrolls sideways. */
export const W02AgentsBesidePanel = {
  name: 'W-02 · the Agents table beside the side panel',
  ...DESKTOP,
  render: agentsAt('t-subagent')('as computed', () => {}),
  play: async ({ canvasElement }) => {
    await expect(window.innerWidth).toBeGreaterThanOrEqual(1400);
    const panel = openPanel(420);
    try {
      await until(() => document.documentElement.classList.contains('vpn-open'), 'the panel open');
      window.VT.render();
      const table = await until(() => canvasElement.querySelector('[data-testid="vt-track-agents"]'), 'the Agents table');
      const left = panel.getBoundingClientRect().left;
      await expect(left).toBeLessThan(window.innerWidth - 300);
      await reflowed(table, left, 'agents at 420');
      for (const t of table.querySelectorAll('[data-testid="vt-track-agent"] .nm .t')) await expect(t.getBoundingClientRect().width).toBeGreaterThan(20);
      await expect(noSideScroll()).toBe(true);
      // a narrower panel (320 px): the same rules
      window.VT.panel.setSize({ w: 320 });
      window.VT.render();
      await reflowed(canvasElement.querySelector('[data-testid="vt-track-agents"]'), document.querySelector('vt-panel').getBoundingClientRect().left, 'agents at 320');
    } finally { closePanel(); }
  },
};
/** A parent's Sub-tracks beside the open panel (bam-robotics' old ledger: every track title measured 0 px). Since Oct 25
 *  the parent's page is the track page every track has, and its sub-tracks table carries the ledger's columns (PEP 0011
 *  §14), so it holds the same rule: every shown cell keeps a usable width and stays left of the panel. */
export const W02SubtracksBesidePanel = {
  name: 'W-02 · a parent\'s sub-tracks beside the side panel',
  ...DESKTOP,
  render: at({ name: 'track', id: 'fixture-robotics', query: {} })('as computed', () => {}),
  play: async ({ canvasElement }) => {
    const panel = openPanel(420);
    try {
      await until(() => document.documentElement.classList.contains('vpn-open'), 'the panel open');
      window.VT.render();
      const table = await until(() => canvasElement.querySelector('[data-testid="vt-subtracks"]'), 'the sub-tracks');
      await reflowed(table, panel.getBoundingClientRect().left, 'sub-tracks at 420');
      for (const t of table.querySelectorAll('[data-testid="vt-subtrack"] .nm .t')) await expect(t.getBoundingClientRect().width).toBeGreaterThan(20);
      await expect(noSideScroll()).toBe(true);
    } finally { closePanel(); }
  },
};
/** The Spec tab's tree on a phone (vibetracks at 390 px scrolled sideways to 688 px): long rows fit the window. */
function bigTree() {
  const t = specTree();
  const area = t.root.children[0];
  const check = area.children[0];
  Object.assign(area, { title: 'An area with a long title that must shrink on a phone', bugs: { total: 1, failing: 0 } });
  Object.assign(t.root, { total: 1523, passed: 1521, failed: 2, bugs: { total: 1, failing: 0 } });
  Object.assign(check, { title: 'test_a_check_with_a_rather_long_name_that_runs_on', stale: true, sha: '6bfe2c8aa' });
  const feature = { id: 'feature:CL-2', kind: 'feature', title: 'A feature with a long title that runs past the window', feature: { id: 'CL-2', status: 'review', path: 'features/CL-2.md' },
    children: [Object.assign(clone(check), { id: 'unit:tests/test_claim.py::test_two' })], state: 'pass', total: 3, passed: 3, failed: 0, skipped: 0, stale: 0, suites: ['unit'], bugs: { total: 1, failing: 0 } };
  area.children.push(feature);
  // a tree problem naming a long test id with no break in it (the real vibetracks tree's ran 250 px past a phone)
  t.problems = ['12 checks name CL-9, which has no feature note: tests/test_a_rather_long_module_name.py::TestTheWholeThing::test_one_thing_and_another'];
  return t;
}
export const W02SpecPhone = {
  name: 'W-02 · the Spec tree on a phone',
  ...PHONE,
  render: (args, ctx) => page(ctx, (set) => {
    const file = clone(set.get(FILE));
    file.spec = clone(SPEC);
    return { set: derive(set, { [FILE]: file }, 'spec + a tree with long rows', { [TREE]: JSON.stringify(bigTree()) }), route: { name: 'track', id: TRACK, query: { tab: 'spec' } } };
  }),
  play: async ({ canvasElement }) => {
    await expect(window.innerWidth).toBeLessThanOrEqual(400);
    const rows = await until(() => { const r = canvasElement.querySelectorAll('[data-testid="vt-spec-row"]'); return r.length >= 3 ? r : null; }, 'the tree');
    for (const r of rows) {
      await expect(r.getBoundingClientRect().right).toBeLessThanOrEqual(window.innerWidth + 0.5);
      for (const c of r.children) if (getComputedStyle(c).display !== 'none' && visible(c)) await expect(c.getBoundingClientRect().right, text(c)).toBeLessThanOrEqual(window.innerWidth + 0.5);
      const title = r.querySelector('.vst-t');
      await expect(title.getBoundingClientRect().width, text(title)).toBeGreaterThan(40);
    }
    await expect(noSideScroll()).toBe(true);
  },
};
