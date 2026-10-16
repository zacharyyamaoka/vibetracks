// <vt-kpi-progress> (vibetracks/home/static/kpi-chart.js): the "How we got here" progress chart every vt-kpi/1 track
// shares (docs/peps/0005). Plays MEASURE what ECharts drew: the points per panel against the fixture, the reference
// lines, the axis type, the frame's width. Data: the synthetic documents the real read API wrote
// (storybook/scripts/make_kpi_fixtures.py), never a real bench.
import { expect } from 'storybook/test';
import { DOCS, clone, builds, onePoint, withNulls, manyPoints, frame, drawn, pressStrip } from './_kpi.js';

const STATES = { default: (d) => d, 'one point': onePoint, nulls: withNulls, 'many points': (d) => manyPoints(d, 400) };
const PANELS = { syn: ['sppm', 'success_rate', 'compute_mean_s', 'compute_p95_s'], ruck: ['wp_duration_ratio_geomean', 'wp_calc_time_ratio', 'p2p_calc_time_ratio'] };

export default {
  title: 'Patterns/KPI progress chart',
  tags: ['autodocs'],
  parameters: { home: false, docs: { description: { component: 'One panel per KPI on a shared x, a marker per point (shape = lane, hollow = estimate / stand-in / quick tier), the latest in blue, dashed gates and targets, the oracle as a dotted line at its latest value (a "ceiling" only when the catalog says it bounds) or an edge label when it is off the data\'s axis, the catalog\'s static reference lines dash-dot, a run strip under each panel (click or brush to list runs), bench separators, event rows, drag-to-zoom. Keeps its ECharts instance and zoom across data updates.' } } },
  argTypes: {
    track: { control: 'inline-radio', options: ['syn', 'ruck'], description: 'which synthetic producer: the grasp-bench fixture or the ruckig-history sample' },
    state: { control: 'select', options: Object.keys(STATES), description: 'the data state' },
    window: { control: 'inline-radio', options: ['7d', '30d', 'all'], description: 'time-window preset (7 / 30 days before the latest point, or everything)' },
    x: { control: 'inline-radio', options: ['run', 'time'], description: 'x axis: run order or time' },
    focus: { control: 'select', options: [...PANELS.syn, ...PANELS.ruck], description: 'the focused (larger, first) panel' },
    panels: { control: 'check', options: [...PANELS.syn, ...PANELS.ruck], description: 'the KPIs drawn, one panel each (ids of the other producer are ignored)' },
    focusHeight: { control: { type: 'number', min: 160, max: 520, step: 20 }, description: 'the focused plot height, px' },
    panelHeight: { control: { type: 'number', min: 80, max: 320, step: 10 }, description: 'every other plot height, px' },
    width: { control: { type: 'number', min: 320, max: 1400, step: 10 }, description: 'the frame width, px (0 = the canvas width)' },
  },
  args: { track: 'syn', state: 'default', window: 'all', x: 'run', focus: 'sppm', panels: PANELS.syn, focusHeight: 300, panelHeight: 140, width: 0 },
  render: (args) => {
    const doc = STATES[args.state](clone(DOCS[args.track]));
    const panels = (args.panels || []).filter((id) => PANELS[args.track].includes(id));
    const el = document.createElement('vt-kpi-progress');
    el.dataset.testid = 'vtk-progress';
    el.update(doc, { panels: panels.length ? panels : PANELS[args.track], focus: PANELS[args.track].includes(args.focus) ? args.focus : PANELS[args.track][0],
      window: args.window, x: args.x, focusHeight: args.focusHeight, panelHeight: args.panelHeight });
    const f = frame(args.width, `synthetic · ${args.track} · ${args.state}`);
    f.appendChild(el);
    return f;
  },
};

const chartOf = (root) => drawn(root.querySelector('vt-kpi-progress'));
const lanePoints = (el, kpi) => el.chart.getOption().series.filter((s) => s.id && s.id.startsWith(`lane-${kpi}-`)).reduce((n, s) => n + s.data.length, 0);
const wholeNonRef = (doc, kpi) => doc.series.filter((p) => p.kpi === kpi && !p.slice && (p.labels || {}).role !== 'reference');

export const Default = {
  play: async ({ canvasElement }) => {
    const el = await chartOf(canvasElement);
    const want = wholeNonRef(DOCS.syn, 'sppm').filter((p) => p.value != null).length;
    await expect(lanePoints(el, 'sppm')).toBe(want);
    await expect(JSON.parse(el.dataset.points).sppm).toBe(want);
    await expect(el.model.panels.length).toBe(4);
    // the gate is a dashed line on its KPI's panel, the target too
    const frameSr = el.chart.getOption().series.find((s) => s.id === 'frame-success_rate');
    await expect(frameSr.markLine.data.map((d) => d.yAxis).filter((v) => v != null).sort()).toEqual([0.55, 0.8]);
    // the latest point is the accent and is labelled
    const latest = el.chart.getOption().series.filter((s) => s.id.startsWith('lane-sppm-')).flatMap((s) => s.data).find((d) => d.label && d.label.show);
    await expect(latest.ref.t).toBe(builds(DOCS.syn).pop());
  },
};

export const OnePoint = {
  name: 'One point',
  args: { state: 'one point' },
  play: async ({ canvasElement }) => {
    const el = await chartOf(canvasElement);
    for (const id of PANELS.syn) await expect(JSON.parse(el.dataset.points)[id]).toBe(1);
  },
};

export const Nulls = {
  name: 'Nulls (not measured)',
  args: { state: 'nulls' },
  play: async ({ canvasElement }) => {
    const el = await chartOf(canvasElement);
    const doc = withNulls(DOCS.syn);
    // a null is not drawn (never as 0): the p95 panel draws nothing and says so; the mean draws only its measured points
    await expect(JSON.parse(el.dataset.points).compute_p95_s).toBe(0);
    await expect(lanePoints(el, 'compute_mean_s')).toBe(wholeNonRef(doc, 'compute_mean_s').filter((p) => p.value != null).length);
    const title = el.chart.getOption().graphic[0].elements.find((g) => g.id === 'title-3');
    await expect(title.style.text).toMatch(/not measured in this window/);
  },
};

export const LogScale = {
  name: 'Log scale (ruckig sample)',
  args: { track: 'ruck', focus: 'wp_calc_time_ratio', panels: PANELS.ruck },
  play: async ({ canvasElement }) => {
    const el = await chartOf(canvasElement);
    await expect(el.chart.getOption().yAxis[0].type).toBe('log');
    await expect(lanePoints(el, 'wp_calc_time_ratio')).toBe(10);
    // quick-tier marks are hollow (the catalog's marks.hollow_by): filled with the surface colour
    const surface = getComputedStyle(el).getPropertyValue('--surface').trim();
    const hollow = el.chart.getOption().series.filter((s) => s.id.startsWith('lane-wp_calc_time_ratio-')).flatMap((s) => s.data).filter((d) => d.itemStyle.color === surface);
    await expect(hollow.length).toBe(DOCS.ruck.series.filter((p) => p.kpi === 'wp_calc_time_ratio' && p.labels.tier === 'quick').length);
    // ruckig's runs are its points (one per build): no run strip
    await expect(el.dataset.runs).toBe('0');
  },
};

export const ManyPoints = {
  name: 'Many points (400 builds)',
  args: { state: 'many points' },
  play: async ({ canvasElement }) => {
    const el = await chartOf(canvasElement);
    await expect(lanePoints(el, 'sppm')).toBe(400);
  },
};

// ---------------------------------------------------------------- lane K2: the oracle, static lines, the run strip
const option = (el) => el.chart.getOption();
const edgesOf = (el, kpi) => JSON.parse(el.dataset.edges || '{}')[kpi] || [];
const panelIndex = (el, kpi) => el.model.panels.findIndex((p) => p.id === kpi);

export const Oracle = {
  name: 'Oracle or ceiling (reference.is_bound)',
  args: { panels: ['sppm', 'success_rate'] },
  play: async ({ canvasElement }) => {
    const el = await chartOf(canvasElement);
    // the slow oracle's SPPM is far under the champion's: an edge label that says "oracle", never "ceiling" (is_bound
    // false), and no line stretching the axis down to it
    const sppm = edgesOf(el, 'sppm').find((t) => t.includes('oracle'));
    await expect(sppm).toMatch(/^↓ oracle 1\.23 picks\/min$/);
    await expect(option(el).series.find((s) => s.id === 'ref-sppm')).toBeUndefined();
    await expect(option(el).yAxis[panelIndex(el, 'sppm')].min).toBeGreaterThan(5);
    // success rate's catalog says is_bound: the label says "ceiling (oracle)"
    await expect(edgesOf(el, 'success_rate')).toContain('↑ ceiling (oracle) 90.0 %');
    // the oracle is a line or a label, never a point: the panel's points are exactly the champion's
    await expect(lanePoints(el, 'sppm')).toBe(wholeNonRef(DOCS.syn, 'sppm').length);
  },
};

export const SlowOracle = {
  name: 'Slow oracle (edge label, the axis keeps the data)',
  args: { focus: 'compute_mean_s' },
  play: async ({ canvasElement }) => {
    const el = await chartOf(canvasElement);
    const i = panelIndex(el, 'compute_mean_s');
    const rect = el.chart.getModel().getComponent('grid', i).coordinateSystem.getRect();
    const ys = option(el).series.filter((s) => s.id.startsWith('lane-compute_mean_s-')).flatMap((s) => s.data)
      .map((d) => el.chart.convertToPixel({ xAxisIndex: i, yAxisIndex: i }, d.value)[1]);
    // the measured points span at least 40 % of the plot (a slow oracle once squashed them flat against 0)
    await expect((Math.max(...ys) - Math.min(...ys)) / rect.height).toBeGreaterThanOrEqual(0.4);
    await expect(edgesOf(el, 'compute_mean_s')).toContain('↑ oracle 44 s');
    // the static line far outside the domain (600 s) is an edge label too, never a stretched axis
    await expect(edgesOf(el, 'compute_mean_s').some((t) => t.startsWith('↑ a person sorting by hand'))).toBe(true);
    await expect(option(el).yAxis[i].max).toBeLessThan(5);
  },
};

export const OracleSteps = {
  name: 'Oracle line: its latest value, steps where it changed',
  args: { focus: 'compute_p95_s' },
  play: async ({ canvasElement }) => {
    const el = await chartOf(canvasElement);
    const ref = option(el).series.find((s) => s.id === 'ref-compute_p95_s');
    await expect(ref.symbol).toBe('none');
    // three bench versions, three values: verticals only where the value changed (builds 13 and 27, at x − 0.5)
    const verticals = ref.data.filter((d, k) => k > 0 && d[0] === ref.data[k - 1][0] && d[1] !== ref.data[k - 1][1]).map((d) => d[0]);
    await expect(verticals).toEqual([12.5, 26.5]);
    // it ends flat at its latest value at the right edge: no drop there
    const [a, b] = ref.data.slice(-2);
    await expect([a[1], b[1], b[0]]).toEqual([2.8, 2.8, builds(DOCS.syn).length - 0.5]);
    await expect(ref.endLabel.formatter()).toBe('oracle 2.8 s');
  },
};

export const ReferenceLines = {
  name: 'Static reference lines',
  args: { panels: ['sppm', 'compute_mean_s'] },
  play: async ({ canvasElement }) => {
    const el = await chartOf(canvasElement);
    const lines = option(el).series.find((s) => s.id === 'frame-sppm').markLine.data.filter((d) => d.name === 'reference-line');
    await expect(lines.map((d) => [d.yAxis, d.label.formatter])).toEqual([[30, 'one robot at a 2 s cycle · 30 picks/min']]);
    // dash-dot: the same family as the gate and target, distinct from both
    await expect(lines[0].lineStyle.type).toEqual([6, 3, 1, 3]);
    // inside the domain, so the axis reaches it
    await expect(option(el).yAxis[panelIndex(el, 'sppm')].max).toBeGreaterThanOrEqual(30);
  },
};

export const RunStrip = {
  name: 'Run strip: a click lists that run, a brush lists a range',
  play: async ({ canvasElement }) => {
    const el = await chartOf(canvasElement);
    // every run with a time is a mark, on every panel's strip
    const ticks = option(el).series.filter((s) => s.id.startsWith('strip-sppm-')).reduce((n, s) => n + s.data.length, 0);
    await expect(ticks).toBe(DOCS.syn.activity.length);
    await expect(Number(el.dataset.runs)).toBe(120);
    const click = await pressStrip(el);
    await expect(click.detail.ids).toEqual(click.want);
    await expect(click.detail.from).toBeUndefined();
    const brush = await pressStrip(el, [0.3, 0.6]);
    await expect(brush.want.length).toBeGreaterThan(1);
    await expect(brush.detail.ids.slice().sort()).toEqual(brush.want.slice().sort());
    // a brush on the strip lists runs; it never zooms the chart
    await expect(el.dataset.zoomed).toBe('false');
  },
};

export const BenchSlice = {
  name: 'A bench_version slice is no bench change',
  play: async ({ canvasElement }) => {
    const el = await chartOf(canvasElement);
    // the fixture's sealed header reading ({bench_version: v2} during v3) is a slice: two separators, v1→v2, v2→v3
    await expect(DOCS.syn.series.some((p) => p.slice && p.slice.bench_version === 'v2')).toBe(true);
    await expect(el.model.benches.map((b) => b.label)).toEqual(['bench v2', 'bench v3']);
  },
};

export const SevenDays = {
  name: 'Window · 7 d',
  args: { window: '7d' },
  play: async ({ canvasElement }) => {
    const el = await chartOf(canvasElement);
    const pts = wholeNonRef(DOCS.syn, 'sppm');
    const latest = Math.max(...pts.map((p) => Date.parse(p.t)));
    await expect(lanePoints(el, 'sppm')).toBe(pts.filter((p) => Date.parse(p.t) >= latest - 7 * 86400000).length);
  },
};

export const Phone390 = {
  name: '390 px',
  args: { width: 390 },
  play: async ({ canvasElement }) => {
    const el = await chartOf(canvasElement);
    const canvas = el.querySelector('canvas');
    await expect(canvas.getBoundingClientRect().width).toBeLessThanOrEqual(390);
    await expect(el.chart.getModel().getComponent('grid', 0).coordinateSystem.getRect().height).toBeGreaterThanOrEqual(300);
  },
};
