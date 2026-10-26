// The Tests KPI group (docs/peps/0012 §2.2, round 5): truthful percents and readable minutes in the KPI parts, and the
// drill-down of a Tests point, which names its history window and opens the Spec tab's History view instead of an
// empty run list. Data: the golden fixture's t-history spec producer (synthetic), assembled the way kpi-chart.js
// assembles a track's KPI doc from its bundle.
import { expect } from 'storybook/test';
import { frame, until } from './_kpi.js';
import catalog from '../../../fixtures/spaces/work/producers/spec-t-history/kpi_catalog.json';
import seriesText from '../../../fixtures/spaces/work/producers/spec-t-history/kpi_series.jsonl?raw';
import track from '../../../fixtures/expected/bundle/tracks/t-history.json';

const series = seriesText.split('\n').filter(Boolean).map((l) => JSON.parse(l));
const T = series[0].t;
/** The doc kpi-chart.js's assemble() builds from tracks/t-history.json and the spec folder's refs. */
function doc() {
  const own = Object.fromEntries(catalog.kpis.map((k) => [k.id, k]));
  const kpis = track.kpis.map((k) => Object.assign({}, own[k.id], { id: k.id, title: k.title, level: k.level, unit: k.unit, direction: k.direction,
    target: k.target, folder: k.folder, headline_role: k.headline_role, group: k.group }));
  const summary = Object.fromEntries(track.kpis.map((k) => [k.id, { latest: k.latest, best: k.best == null ? null : { value: k.best }, change: k.change, trend: k.trend,
    slices: null, omitted: 0, moving: null, lines_by: null, lines: null, lines_omitted: 0 }]));
  return { track: 't-history', catalog: Object.assign({}, catalog, { kpis, gates: [] }), series, summary, runs: [], facets: {},
    sources: [{ kind: 'vt-kpi/1', folder: 'producers/spec-t-history', local_only: false }], activity: [], problems: [] };
}

let current = null;
window.addEventListener('hashchange', () => {
  if (!current || !window.VT.peek) return;
  const { stack } = window.VT.peek.state();
  if (stack.length) current.el.show(current.track, stack, current.doc);
});

export default {
  title: 'Patterns/Tests KPI',
  tags: ['autodocs'],
  parameters: { home: false, docs: { description: { component: 'The spec producer\'s KPIs as a track\'s "Tests" group: a share never rounds to 100 % or 0 % unless it is exactly that, time to signal reads in its largest unit, and a point\'s drill-down names its history window with one link to the History view.' } } },
};

/** VT.fmtKpi, VT.signedKpi and VT.fmtMinutes at the boundaries Zach's "render truthfully" draws. */
export const Formatting = {
  render: () => frame(560, 'formatting boundaries'),
  play: async () => {
    const VT = window.VT, pct = { format: 'percent' };
    await expect(VT.fmtKpi(489 / 490, pct)).toBe('99.8 %');          // ruckig's Checks passing read "100 %"
    await expect(VT.fmtKpi(0.9996, pct)).toBe('99.96 %');
    await expect(VT.fmtKpi(0.002, pct)).toBe('0.2 %');
    await expect(VT.fmtKpi(0.00004, pct)).toBe('0.004 %');
    await expect(VT.fmtKpi(1, pct)).toBe('100 %');
    await expect(VT.fmtKpi(0, pct)).toBe('0 %');
    await expect(VT.fmtKpi(0.5, pct)).toBe('50.0 %');
    await expect(VT.fmtKpi(0.00001, {})).not.toBe('0');
    await expect(VT.signedKpi(0.006, pct)).toBe('+0.6 pts');
    await expect(VT.signedKpi(-0.0002, pct)).toBe('−0.02 pts');            // a change that is not 0 never reads +0.0
    await expect(VT.fmtMinutes(6508.167)).toBe('4.5 d');
    await expect(VT.fmtMinutes(192)).toBe('3.2 h');
    await expect(VT.fmtMinutes(14)).toBe('14 min');
    await expect(VT.exactMinutes(6508)).toBe('6,508 min');
  },
};

function mount(stack) {
  try { history.replaceState(null, '', location.pathname + location.search); } catch (e) { /* ok */ }
  const el = document.createElement('vt-kpi-drilldown');
  el.dataset.testid = 'vtk-drilldown';
  const f = frame(760, 'golden · t-history · Tests group');
  f.appendChild(el);
  el.state = { window: 'all', x: 'run', by: '' };
  el.track = 't-history';
  const d = doc();
  current = { el, track: 't-history', doc: d };
  try { history.replaceState(null, '', window.VT.peek.hashFor(stack, false)); } catch (e) { /* ok */ }
  queueMicrotask(() => el.show('t-history', stack, d));
  return f;
}

/** A click on a Tests point (the chart's own vtk-point event, as ECharts sends it): the drill-down is not empty. It names
 *  the window's newest commit and opens the Spec tab's History view; it lists no runs. */
export const PointDrillDown = {
  name: 'Point drill-down · names its window',
  render: () => mount([{ type: 'kpi', id: 'main_green' }]),
  play: async ({ canvasElement }) => {
    const el = canvasElement.querySelector('vt-kpi-drilldown');
    const chart = await until(() => el.querySelector('vt-kpi-progress'));
    chart.dispatchEvent(new CustomEvent('vtk-point', { bubbles: true, detail: { id: `main_green@${T}`, kpi: 'main_green', t: T } }));
    const link = await until(() => el.querySelector('[data-testid="vtk-point-history"]'));
    await expect(link.getAttribute('href')).toBe('#/track/t-history?tab=spec&view=history');
    await expect(el.querySelector('[data-testid="vtk-point-sha"]').textContent).toBe('12aaaaa');
    await expect(el.querySelector('[data-testid="vtk-point-window"]').textContent).toMatch(/newest first-parent commits/);
    await expect(el.textContent).not.toMatch(/names no runs|Runs behind this point/);
    await expect(link.getBoundingClientRect().height).toBeGreaterThan(0);
  },
};
