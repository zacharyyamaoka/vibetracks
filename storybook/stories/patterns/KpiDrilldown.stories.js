// <vt-kpi-drilldown> (vibetracks/home/static/kpi-chart.js): the side peek's KPI view, Track › KPI › point › run › item
// (docs/peps/0005). In the home it lives inside <vt-peek> and the hash holds its stack; here the story mounts it bare
// and follows the same hash (VT.peek.push), so a click drills exactly as on the page. ../kpi/* is answered from the
// synthetic documents the real read API wrote (_kpi.js); plays check what each level lists against those documents.
import { expect } from 'storybook/test';
import { DOCS, clone, builds, onePoint, withNulls, manyPoints, frame, drawn, until, pressStrip } from './_kpi.js';

const STATES = { default: (d) => d, 'one point': onePoint, nulls: withNulls, 'many points': (d) => manyPoints(d, 400) };
const LEVELS = ['kpi', 'point', 'run', 'item'];

/** The stack for a level: the latest build of the synthetic bench, its first run, that run's first item. */
function stackFor(track, kpi, level, doc) {
  const stack = [{ type: 'kpi', id: kpi }];
  if (level === 'kpi') return stack;
  const t = builds(doc).pop();
  stack.push({ type: 'point', id: `${kpi}@${t}` });
  if (level === 'point') return stack;
  const p = doc.series.find((x) => x.kpi === kpi && x.t === t && !x.slice);
  const run = ((p && p.source && p.source.run_ids) || [])[0] || 'none';
  stack.push({ type: 'run', id: run });
  if (level === 'run') return stack;
  stack.push({ type: 'item', id: '01' });
  return stack;
}

let current = null;
// The story's peek: the hash's stack goes to the mounted drill-down, as vt-peek.js does on the page.
window.addEventListener('hashchange', () => {
  if (!current || !window.VT.peek) return;
  const { stack } = window.VT.peek.state();
  if (stack.length) current.el.show(current.track, stack, current.doc);
});

const meta = {
  title: 'Patterns/KPI drill-down',
  tags: ['autodocs'],
  parameters: { home: false, docs: { description: { component: 'The KPI view inside the side peek: the focused KPI\'s panel alone (Compare with… adds one more under it), presets, run order ↔ time, slice-by with a breakdown, the formula line, the runs behind the latest reading, then a point\'s runs, a run\'s items with media, an item.' } } },
  argTypes: {
    track: { control: 'inline-radio', options: ['syn', 'ruck'], description: 'synthetic producer' },
    kpi: { control: 'select', options: ['sppm', 'success_rate', 'compute_mean_s', 'compute_p95_s', 'wp_duration_ratio_geomean', 'wp_calc_time_ratio', 'p2p_calc_time_ratio'], description: 'the KPI the peek opened at (its panel is focused)' },
    level: { control: 'inline-radio', options: LEVELS, description: 'drill level: the KPI, its latest point, that point\'s first run, that run\'s first item' },
    state: { control: 'select', options: Object.keys(STATES), description: 'the data state' },
    window: { control: 'inline-radio', options: ['7d', '30d', 'all'], description: 'time-window preset' },
    x: { control: 'inline-radio', options: ['run', 'time'], description: 'x axis' },
    by: { control: 'select', options: ['', 'env', 'tier', 'object_class', 'bench_version'], description: 'slice-by facet (empty: no breakdown)' },
    width: { control: { type: 'number', min: 320, max: 1400, step: 10 }, description: 'the frame width, px (the side peek is about 750 px at 1440)' },
  },
  args: { track: 'syn', kpi: 'sppm', level: 'kpi', state: 'default', window: 'all', x: 'run', by: '', width: 760 },
  render: (args) => {
    try { history.replaceState(null, '', location.pathname + location.search); } catch (e) { /* ok */ }
    const doc = STATES[args.state](clone(DOCS[args.track]));
    const kpis = doc.catalog.kpis.map((k) => k.id);
    const kpi = kpis.includes(args.kpi) ? args.kpi : kpis[0];
    const el = document.createElement('vt-kpi-drilldown');
    el.dataset.testid = 'vtk-drilldown';
    const f = frame(args.width, `synthetic · ${args.track} · ${args.state} · ${args.level}`);
    f.appendChild(el);
    el.state = { window: args.window, x: args.x, by: args.by };
    el.track = args.track;   // same track: show() keeps the state above
    const stack = stackFor(args.track, kpi, args.level, doc);
    current = { el, track: args.track, doc };
    // the hash holds the stack, as on the page, so a click inside pushes one level onto it
    try { history.replaceState(null, '', window.VT.peek.hashFor(stack, false)); } catch (e) { /* ok */ }
    queueMicrotask(() => el.show(args.track, stack, doc));
    return f;
  },
};
export default meta;

const drill = (root) => root.querySelector('vt-kpi-drilldown');

const columns = (el) => [...el.querySelectorAll('.vtk-table thead th')].map((th) => th.textContent);
const titleOf = (id) => DOCS.syn.catalog.kpis.find((k) => k.id === id).title;

export const KpiLevel = {
  name: 'KPI · one panel and controls',
  play: async ({ canvasElement }) => {
    const el = drill(canvasElement);
    const chart = await drawn(await until(() => el.querySelector('vt-kpi-progress')));
    // the focused KPI alone (Zach, Oct 27): no other L0/L1 panel, and no other KPI's column in the table
    await expect(chart.model.panels.map((p) => p.id)).toEqual(['sppm']);
    await expect(chart.chart.getOption().grid.length).toBe(chart.model.strip ? 2 : 1);
    const others = DOCS.syn.catalog.kpis.filter((k) => k.id !== 'sppm').map((k) => k.title);
    await expect(columns(el)).toContain(titleOf('sppm'));
    for (const t of others) await expect(columns(el)).not.toContain(t);
    await expect(chart.chart.getModel().getComponent('grid', 0).coordinateSystem.getRect().height).toBeGreaterThanOrEqual(300);
    // the point's runs and the KPI's formula as the catalog writes it; the recomputed parts ("60 × … = …") came from the
    // retired /kpi/slice route and no bundle carries them (PEP 0011 §6: the page recomputes nothing)
    await until(() => /computed from 3 runs/.test(el.querySelector('[data-testid="vtk-formula"]').textContent));
    await expect(el.querySelectorAll('[data-testid^="vtk-window-"]').length).toBe(3);
    await expect(el.querySelector('[data-testid="vtk-legend-oracle"]')).not.toBeNull();
  },
};

/** "Compare with…": one more KPI's panel under the focused one on the shared x, and its column; none takes it away. */
export const CompareWith = {
  name: 'KPI · compare with one other KPI',
  play: async ({ canvasElement }) => {
    const el = drill(canvasElement);
    const chart = await drawn(await until(() => el.querySelector('vt-kpi-progress')));
    const pick = async (value) => {
      const sel = el.querySelector('[data-testid="vtk-compare"]');
      sel.value = value;
      sel.dispatchEvent(new Event('change', { bubbles: true }));
    };
    // the other KPIs, L0 then L1 then L2, by title; none picked
    const sel = el.querySelector('[data-testid="vtk-compare"]');
    await expect(sel.value).toBe('');
    const want = DOCS.syn.catalog.kpis.filter((k) => k.id !== 'sppm').sort((a, b) => a.level - b.level || a.title.localeCompare(b.title)).map((k) => k.id);
    await expect([...sel.options].map((o) => o.value)).toEqual([''].concat(want));
    await pick('success_rate');
    await until(() => chart.model && chart.model.panels.length === 2 && chart.dataset.state === 'ready');
    await expect(chart.model.panels.map((p) => p.id)).toEqual(['sppm', 'success_rate']);
    // both panels drawn, one under the other on one x range
    const g0 = chart.chart.getModel().getComponent('grid', 0).coordinateSystem.getRect(), g1 = chart.chart.getModel().getComponent('grid', 1).coordinateSystem.getRect();
    await expect(g1.y).toBeGreaterThan(g0.y + g0.height);
    await expect(g1.x).toBe(g0.x);
    await expect(g1.width).toBe(g0.width);
    await until(() => columns(el).includes(titleOf('success_rate')));
    await expect(columns(el)).not.toContain(titleOf('compute_mean_s'));
    await expect(el.querySelector('[data-testid="vtk-compare"]').value).toBe('success_rate');
    await pick('');
    await until(() => chart.model.panels.length === 1);
    await expect(chart.model.panels[0].id).toBe('sppm');
    await until(() => !columns(el).includes(titleOf('success_rate')));
  },
};

export const SliceByEnv = {
  name: 'KPI · slice by env',
  args: { by: 'env' },
  play: async ({ canvasElement }) => {
    const el = drill(canvasElement);
    const rows = await until(() => { const r = el.querySelectorAll('[data-testid="vtk-breakdown-row"]'); return r.length ? [...r] : null; });
    const api = await (await fetch(`../kpi/slice?track=syn&kpi=sppm&by=env&ids=${DOCS.syn.series.filter((p) => p.kpi === 'sppm' && !p.slice && p.labels.role !== 'reference').pop().source.run_ids.join(',')}`)).json();
    await expect(rows.map((r) => r.dataset.value).sort()).toEqual(api.rows.map((r) => r.value).sort());
    for (const r of api.rows) await expect(+rows.find((x) => x.dataset.value === r.value).dataset.kpiValue).toBeCloseTo(r.kpi_value, 9);
  },
};

// ---------------------------------------------------------------- lane K2: moving slices, a bench_version slice, the run strip
const moving = (el) => [...el.querySelectorAll('.vtk-moving > [data-testid="vtk-moving-item"]')];

// vt state's kpis[].moving for the synthetic sppm (K-08), as the track file carries it: the 7-day window's counted slice
// series, ranked by vt state by relative change (graspnet1b/seen 14.67 → 17.24 moved most, clutter6d/hard least).
// WHY the doc carries it and the drill ranks nothing (polish W-05, P6): this story used to check the browser's own
// first → last ranking over the rows, which the polish round deleted; the list is now vt state's, shown as written.
const MOVING = { window_d: 7, slices: [
  { slice: { env: 'graspnet1b/seen' }, facet: 'env', value: 'graspnet1b/seen', from: 14.67, to: 17.24, change: 2.57, from_t: '2026-10-02T03:27:10-07:00', to_t: '2026-10-07T09:33:06-07:00', points: 9, model: 'M4.dense-ft' },
  { slice: { env: 'graspnet1b/novel' }, facet: 'env', value: 'graspnet1b/novel', from: 14.1, to: 15.95, change: 1.85, from_t: '2026-10-02T03:27:10-07:00', to_t: '2026-10-07T09:33:06-07:00', points: 9, model: 'M4.dense-ft' },
  { slice: { env: 'clutter6d/hard' }, facet: 'env', value: 'clutter6d/hard', from: 14.46, to: 14.61, change: 0.15, from_t: '2026-10-02T03:27:10-07:00', to_t: '2026-10-07T09:33:06-07:00', points: 9, model: 'M4.dense-ft' }] };
export const MovingSlices = {
  name: 'KPI · moving slices',
  render: (args, ctx) => {
    const syn = DOCS.syn;
    const had = syn.summary.sppm.moving;
    syn.summary.sppm.moving = MOVING;
    try { return meta.render(args, ctx); } finally { if (had === undefined) delete syn.summary.sppm.moving; else syn.summary.sppm.moving = had; }
  },
  play: async ({ canvasElement }) => {
    const el = drill(canvasElement);
    await drawn(await until(() => el.querySelector('vt-kpi-progress')));
    // vt state's list, in its order and with its numbers
    await expect(moving(el).map((b) => b.dataset.value)).toEqual(MOVING.slices.map((s) => s.value));
    await expect(moving(el)[0].textContent.replace(/\s+/g, ' ').trim()).toBe('env graspnet1b/seen · M4.dense-ft 14.7 → 17.2 picks/min');
    // the drill's window preset re-ranks nothing: vt state's list is its own 7-day window
    el.querySelector('[data-testid="vtk-window-7d"]').click();
    await until(() => el.querySelector('[data-testid="vtk-window-7d"]').getAttribute('aria-pressed') === 'true');
    await expect(moving(el).map((b) => b.dataset.value)).toEqual(MOVING.slices.map((s) => s.value));
    // one click slices by that facet and value: the breakdown row is picked and its emitted series listed
    moving(el)[0].click();
    await until(() => el.querySelector('[data-testid="vtk-slice-series"]'));
    await expect(el.querySelector('[data-testid="vtk-by"]').value).toBe('env');
    const sel = await until(() => el.querySelector('[data-testid="vtk-breakdown-row"][data-selected="true"]'));
    await expect(sel.dataset.value).toBe('graspnet1b/seen');
    await expect(el.querySelectorAll('[data-testid="vtk-slice-series"] tbody tr').length).toBe(14);
  },
};

export const BenchVersionSlice = {
  name: 'KPI · slice by bench_version (a slice value)',
  args: { by: 'bench_version' },
  play: async ({ canvasElement }) => {
    const el = drill(canvasElement);
    await drawn(await until(() => el.querySelector('vt-kpi-progress')));
    // the runs carry no bench_version facet: the producer's own slice is offered, and listed as it emitted it
    await expect([...el.querySelectorAll('[data-testid="vtk-by"] option')].map((o) => o.value)).toContain('bench_version');
    const rows = await until(() => { const r = el.querySelectorAll('[data-testid="vtk-breakdown-row"]'); return r.length ? [...r] : null; });
    const sealed = DOCS.syn.series.find((p) => p.kpi === 'sppm' && p.slice && p.slice.bench_version);
    await expect(rows.map((r) => [r.dataset.value, +r.dataset.kpiValue])).toEqual([['v2', sealed.value]]);
  },
};

export const RunStripPick = {
  name: 'KPI · a run picked on the strip',
  play: async ({ canvasElement }) => {
    const el = drill(canvasElement);
    const chart = await drawn(await until(() => el.querySelector('vt-kpi-progress')));
    const { want } = await pressStrip(chart);
    // the peek drills to exactly that run, then to its items
    const rows = await until(() => { const r = el.querySelectorAll('.vtk-dd-deep [data-testid="vtk-run-row"]'); return r.length ? [...r] : null; });
    await expect(rows.map((r) => r.dataset.runId)).toEqual(want);
    await expect(el.dataset.level).toBe('runs');
    rows[0].querySelector('[data-vtk="run"]').click();
    await until(() => el.querySelector('[data-testid="vtk-run"]'));
  },
};

export const RunStripBrush = {
  name: 'KPI · runs brushed on the strip',
  play: async ({ canvasElement }) => {
    const el = drill(canvasElement);
    const chart = await drawn(await until(() => el.querySelector('vt-kpi-progress')));
    const { detail, want } = await pressStrip(chart, [0.4, 0.7]);
    await expect(detail.from < detail.to).toBe(true);
    const rows = await until(() => { const r = el.querySelectorAll('.vtk-dd-deep [data-testid="vtk-run-row"]'); return r.length ? [...r] : null; });
    // a brush is a time range, both ends included: exactly the runs under it
    await expect(rows.map((r) => r.dataset.runId).sort()).toEqual(want.slice().sort());
  },
};

export const PointLevel = {
  name: 'Point · its runs',
  args: { level: 'point' },
  play: async ({ canvasElement }) => {
    const el = drill(canvasElement);
    const rows = await until(() => { const r = el.querySelectorAll('[data-testid="vtk-run-row"]'); return r.length ? [...r] : null; });
    const t = builds(DOCS.syn).pop();
    const p = DOCS.syn.series.find((x) => x.kpi === 'sppm' && x.t === t && !x.slice);
    await expect(rows.map((r) => r.dataset.runId).sort()).toEqual(p.source.run_ids.slice().sort());
    await expect(el.querySelector('[data-entity^="model:"]')).not.toBeNull();
  },
};

export const RunLevel = {
  name: 'Run · items with media',
  args: { level: 'run' },
  play: async ({ canvasElement }) => {
    const el = drill(canvasElement);
    await until(() => el.querySelectorAll('[data-testid="vtk-item-row"]').length);
    await until(() => [...el.querySelectorAll('img')].some((i) => i.complete && i.naturalWidth > 0));
    // a click on an item drills one level, through the hash, exactly as in the peek
    el.querySelector('[data-testid="vtk-item-row"] [data-vtk="item"]').click();
    await until(() => el.querySelector('[data-testid="vtk-item"]'));
  },
};

export const ItemLevel = {
  name: 'Item',
  args: { level: 'item' },
  play: async ({ canvasElement }) => {
    const el = drill(canvasElement);
    const card = await until(() => el.querySelector('[data-testid="vtk-item"]'));
    await expect(card.querySelector('[data-testid="vtk-item-link"]').getAttribute('href')).toMatch(/^https:\/\/example\.invalid\//);
  },
};

export const OnePoint = { name: 'One point', args: { state: 'one point' },
  play: async ({ canvasElement }) => { const c = await drawn(await until(() => drill(canvasElement).querySelector('vt-kpi-progress'))); await expect(JSON.parse(c.dataset.points).sppm).toBe(1); } };

export const Nulls = {
  name: 'Nulls (not measured)',
  args: { state: 'nulls', kpi: 'compute_p95_s' },
  play: async ({ canvasElement }) => {
    const el = drill(canvasElement);
    await drawn(await until(() => el.querySelector('vt-kpi-progress')));
    await expect(el.querySelector('.vtk-dd-value').textContent).toMatch(/not measured/);
    await expect(el.querySelector('.vtk-dd-value b')).toBeNull();
  },
};

export const LogScale = { name: 'Log scale (ruckig sample)', args: { track: 'ruck', kpi: 'wp_calc_time_ratio' },
  play: async ({ canvasElement }) => { const c = await drawn(await until(() => drill(canvasElement).querySelector('vt-kpi-progress'))); await expect(c.chart.getOption().yAxis[0].type).toBe('log'); } };

export const ManyPoints = { name: 'Many points (400 builds)', args: { state: 'many points' },
  play: async ({ canvasElement }) => { const c = await drawn(await until(() => drill(canvasElement).querySelector('vt-kpi-progress'))); await expect(JSON.parse(c.dataset.points).sppm).toBe(400); } };

export const Phone390 = {
  name: '390 px',
  args: { width: 390, level: 'run' },
  play: async ({ canvasElement }) => {
    const el = drill(canvasElement);
    await until(() => el.querySelectorAll('[data-testid="vtk-item-row"]').length);
    // the table scrolls inside its own box; the drill-down never widens the frame
    await expect(el.getBoundingClientRect().width).toBeLessThanOrEqual(390);
  },
};
