// A KPI's distribution: track.js + kpi-chart.js over vt state's own bundle of fixtures/hist (a bench beside an app's
// own live timings; storybook/fixtures/bundle-hist, written by scripts/make_bundle.py). Zach, Oct 27: "I can see like a
// distribution histogram for how long things actually are taking! And then maybe like a line chart of the median ...
// or the p95 value". Every play MEASURES what was drawn (the chart's option data, the pixel each mark and bar sits at)
// against the producer's own hist, never DOM presence alone; the oracle numbers are fixtures/hist/make_hist.py's, by hand.
import { expect } from 'storybook/test';
import { page, until, HOME } from '../_shared/page.js';
import { PAGE, PHONE } from '../_shared/layers.js';
import { cleanup } from '../patterns/_tabs.js';
// WHY the vendored ECharts itself: the page loads exactly this file lazily (kpi-chart.js K.echarts)
import '@home/vendor/echarts/echarts.common.min.js';

const TRACK = 't-speed';
// fixtures/hist/make_hist.py, 10-09: [0, 0, 420, 450, 470, 480, 510, 520, 640, 900, 1100, 2400] on 400 … 1500 ms
const EDGES = [400, 500, 600, 800, 1000, 1200, 1500];
const NEWEST = { counts: [4, 2, 1, 1, 1, 0], under: 2, over: 1 };
// 10-07: [420, 450, 480, 510, 640, 900]: nothing under or over
const OLDEST = { counts: [3, 1, 1, 1, 0, 0] };

const render = (args, ctx) => {
  if (window.VT.kpi && window.VT.kpi.drilldowns) delete window.VT.kpi.drilldowns[TRACK];
  try { history.replaceState(null, '', location.pathname + location.search); } catch (e) { /* ok */ }
  return page(ctx, { route: { name: 'track', id: TRACK, query: {} } });
};
async function head(root) {
  await until(() => { const VT = window.VT; const e = VT.kpi.load(TRACK); return e.data && !e.inflight && e.of === VT.B.track(TRACK).data; }, 'this story\'s KPI document');
  window.VT.render();
  return until(() => root.querySelector('[data-testid="vtk-l0"]'), 'the KPI head');
}
async function peek(stack) {
  history.replaceState(null, '', window.VT.peek.hashFor(stack, false));
  window.VT.peek.sync();
  return until(() => document.querySelector('vt-peek:not([hidden]) vt-kpi-drilldown'), 'the drill-down');
}
function unpeek() {
  try { history.replaceState(null, '', location.pathname + location.search); } catch (e) { /* ok */ }
  if (window.VT.peek) window.VT.peek.sync();
}
const ready = (root, sel = '[data-testid="vtk-hist"]') => until(() => { const h = root.querySelector(sel); return h && h.dataset.state === 'ready' && h.chart ? h : null; }, 'the histogram');
const noSideScroll = () => document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1 && document.body.scrollWidth <= window.innerWidth + 1;
/** The bins as drawn: [left edge, right edge, height] of each of the chart's rectangles. */
const binsOf = (hist) => hist.chart.getOption().series.find((x) => x.id === 'hist-bins').markArea.data.map(([a, b]) => [a.xAxis, b.xAxis, b.yAxis]);

export default {
  title: 'Pages/Track · KPI histogram',
  tags: ['autodocs'],
  parameters: { ...PAGE.parameters, ...HOME, data: 'hist',
    docs: { ...HOME.docs, description: { component: 'A KPI whose catalog declares histogram carries, on its points, hist: its producer\'s bins of the samples behind the point. The drill-down draws the newest one (one rectangle a bin over its own edges, the samples under and over them said in the caption, the p50 and p95 as dashed lines at their values); a point\'s page draws its own, or its sibling\'s at the same time. A producer folder with a group is drawn as its own head, never the track\'s headline; one with activity false (an app\'s own telemetry) never makes the track working. The data is vt state\'s bundle of fixtures/hist.' } } },
  beforeEach: () => { const undo = cleanup(); return () => { unpeek(); undo(); }; },
  render,
};

/** The track's own head leads with the bench (its headline, though the live folder is listed first); the live timings
 *  are a group of their own, led by their level 0. */
export const Overview = {
  name: 'Overview · the live timings are a group of their own',
  play: async ({ canvasElement }) => {
    await head(canvasElement);
    const heads = [...canvasElement.querySelectorAll('[data-testid="vtk-head"]')];
    await expect(heads.map((h) => h.dataset.group || '')).toEqual(['', 'Live timings']);
    await expect(heads[0].querySelector('[data-testid="vtk-l0"]').dataset.kpiId).toBe('build_s');
    await expect(heads[1].querySelector('[data-testid="vtk-l0"]').dataset.kpiId).toBe('open_ms');
    const group = canvasElement.querySelector('[data-testid="vtk-group"][data-group="Live timings"]');
    await expect(group.querySelector('.vtk-gt').textContent).toMatch(/Live timings/);
    // the state word reads the bench's write, never the live one ten minutes before the clock
    await expect(window.VT.B.state.tracks.find((t) => t.id === TRACK).state.word).toBe('idle');
  },
};

/** The KPI's page: the newest point's distribution, bin for bin the producer's counts over its own edges on the log
 *  axis the catalog declares, each mark a line at its value; the samples outside the edges are said, never clipped. */
export const Distribution = {
  name: 'Drill-down · the newest point\'s distribution',
  play: async ({ canvasElement }) => {
    await head(canvasElement);
    const el = await peek([{ type: 'kpi', id: 'open_ms' }]);
    const hist = await ready(el);
    await expect(binsOf(hist)).toEqual(NEWEST.counts.map((c, i) => [EDGES[i], EDGES[i + 1], c]));
    await expect(hist.chart.getOption().xAxis[0].type).toBe('log');
    const lines = hist.chart.getOption().series.find((x) => x.id === 'hist-bins').markLine.data;
    await expect(lines.map((d) => [d.mark, d.xAxis])).toEqual([['p50', 480], ['p95', 2400]]);
    // the marks, measured: p50 (480 ms) inside the 400-500 bin, (ln 480 - ln 400) / (ln 500 - ln 400) of the way across
    // on the log axis; p95 (2,400 ms) past the last edge, where the axis reaches to show it
    const px = (v) => hist.chart.convertToPixel({ xAxisIndex: 0 }, v);
    await expect((px(480) - px(400)) / (px(500) - px(400))).toBeCloseTo(Math.log(480 / 400) / Math.log(500 / 400), 1);
    await expect(px(2400)).toBeGreaterThan(px(1500));
    const cap = el.querySelector('[data-testid="vtk-hist-caption"]').textContent;
    await expect(cap).toContain(`12 samples (9 in the 6 bins + ${NEWEST.under} under`);
    await expect(cap).toContain(`${NEWEST.over} over`);
    // a KPI whose points carry no hist has no distribution block
    const plain = await peek([{ type: 'kpi', id: 'build_s' }]);
    await until(() => plain.querySelector('.vtk-dd-title h2') && /Build time/.test(plain.querySelector('.vtk-dd-title h2').textContent), 'the bench KPI');
    await expect(plain.querySelector('[data-testid="vtk-hist"]')).toBeNull();
  },
};

/** A point's page: its window's distribution (a p95 point shows the one its p50 sibling carries at the same time). */
export const PointDistribution = {
  name: 'Point · its own window\'s distribution',
  play: async ({ canvasElement }) => {
    await head(canvasElement);
    const el = await peek([{ type: 'kpi', id: 'open_ms' }, { type: 'point', id: 'open_ms@2026-10-07T17:00:00Z|stat p95' }]);
    const card = await until(() => el.querySelector('[data-testid="vtk-point"]'), 'the point view');
    await expect(card.textContent).toMatch(/900 ms/);
    const deep = el.querySelector('.vtk-dd-deep');
    const hist = await ready(deep);
    await expect(binsOf(hist).map(([, , count]) => count)).toEqual(OLDEST.counts);
    await expect(deep.querySelector('[data-testid="vtk-hist-caption"]').textContent).toContain('6 samples');
  },
};

/** A phone: the distribution fits the window and the page never scrolls sideways. */
export const Phone390 = {
  name: 'Phone · 390',
  ...PHONE,
  play: async ({ canvasElement }) => {
    await head(canvasElement);
    await expect(window.innerWidth).toBeLessThanOrEqual(400);
    const el = await peek([{ type: 'kpi', id: 'open_ms' }]);
    const hist = await ready(el);
    await expect(hist.querySelector('canvas').getBoundingClientRect().right).toBeLessThanOrEqual(window.innerWidth + 0.5);
    await expect(noSideScroll()).toBe(true);
  },
};
