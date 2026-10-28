// <vt-kpi-live> (vibetracks/home/static/kpi-live.js, PEP 0015): one KPI read like a system monitor. Zach, 2026-10-28:
// "the X axis etc are not clear ... These graphs should feel like system monitor in that sense that they are like real
// time". Each play MEASURES what ECharts was given and laid out (the option, the axis's own labels) and the words the
// page wrote, on synthetic documents in the shape kpi-chart.js assembles from a bundle. The clock is pinned (the
// chart reads VT.live.now), so every range and age is exact.
import { expect } from 'storybook/test';
import '@home/vendor/echarts/echarts.common.min.js';
import '@home/kpi-chart.css';
import '@home/kpi-live.css';
import '@home/kpi-chart.js';
import '@home/kpi-live.js';
import { frame } from './_kpi.js';

const NOW = Date.parse('2026-10-28T16:30:00Z');
const MIN = 60000, HOUR = 3600000, DAY = 86400000;
const clock = { now: NOW };
const iso = (t) => new Date(t).toISOString().replace('.000Z', 'Z');
const dayStart = (t) => Date.UTC(new Date(t).getUTCFullYear(), new Date(t).getUTCMonth(), new Date(t).getUTCDate());

/** A doc as kpi-chart.js's assemble() builds it: catalog.kpis, the (settled) series, vt state's summary. */
function docOf(kpi, series, summary) {
  const settled = window.VT.live.settle(series);
  return { track: 't-live', catalog: { kpis: [kpi], gates: [] }, series: settled, summary: { [kpi.id]: summary }, runs: [], facets: {}, activity: [], sources: [], problems: [] };
}
const point = (kpi, t, value, extra) => Object.assign({ schema: 'vt-kpi-point/1', kpi, t: iso(t), value, status: 'measured' }, extra || {});

/** A per-UTC-day KPI (blocked minutes): ten finished days, and today's running value written twice (the later wins). */
function daily({ fresh, partial = true } = {}) {
  const kpi = { id: 'blocked_minutes', title: 'Blocked agent minutes', unit: 'min', direction: 'lower', level: 0, unit_of_iteration: 'day' };
  const today = dayStart(NOW);
  const series = [];
  for (let d = 10; d >= 1; d--) series.push(point(kpi.id, today - d * DAY, 400 + ((d * 137) % 700)));
  if (partial) {
    series.push(point(kpi.id, today, 120, { status: 'estimate', labels: { partial: true, as_of: iso(NOW - 40 * MIN) } }));
    series.push(point(kpi.id, today, 345, { status: 'estimate', labels: { partial: true, as_of: iso(NOW - 10 * MIN) } }));
  }
  const last = series[series.length - 1];
  return docOf(kpi, series, { latest: Object.assign({ t: last.t, value: last.value, status: last.status }, partial ? { partial: true, as_of: last.labels.as_of } : {}),
    change: -200, fresh: fresh || { last_write: iso(NOW - 10 * MIN), cadence_s: 900, state: 'fresh' } });
}
/** A 5-minute bucket series over the last day and a half (a sub-daily KPI): drawn as a live strip. */
function strip() {
  const kpi = { id: 'blocked_5m', title: 'Blocked agent minutes, per 5 min', unit: 'min', direction: 'lower', level: 1 };
  const series = [];
  for (let t = NOW - 36 * HOUR; t <= NOW - 5 * MIN; t += 5 * MIN) series.push(point(kpi.id, t, Math.max(0, Math.round(10 * Math.sin(t / (3 * HOUR)) + 4))));
  const last = series[series.length - 1];
  return docOf(kpi, series, { latest: { t: last.t, value: last.value, status: 'measured' }, fresh: { last_write: last.t, cadence_s: 300, state: 'fresh' } });
}
/** Hourly readings over 45 days: every range has readings, so each axis is measured on real ticks. */
function hourly() {
  const kpi = { id: 'queue_s', title: 'Queue wait', unit: 's', direction: 'lower', level: 0 };
  const series = [];
  for (let t = NOW - 45 * DAY; t <= NOW - 5 * MIN; t += HOUR) series.push(point(kpi.id, t, 30 + (Math.round(t / HOUR) % 17)));
  const last = series[series.length - 1];
  return docOf(kpi, series, { latest: { t: last.t, value: last.value, status: 'measured' }, fresh: { last_write: last.t, cadence_s: 3600, state: 'fresh' } });
}

const CASES = { partial: () => daily(), late: () => daily({ partial: false, fresh: { last_write: iso(NOW - 40 * MIN), cadence_s: 900, state: 'late' } }),
  stale: () => daily({ partial: false, fresh: { last_write: iso(NOW - 4 * DAY), cadence_s: null, state: 'stale' } }), strip, hourly };

export default {
  title: 'Patterns/KPI live chart',
  tags: ['autodocs'],
  parameters: { home: false, docs: { description: { component: 'A KPI on a real time axis that ends at now: labelled ticks (hours under two days, day names under two weeks, dates beyond; UTC days for a per-day KPI), a now line, ranges 1 h · 24 h · 7 d · 30 d · All, the running value hollow on a dashed segment ("today so far · as of HH:MM"), "updated N ago" ticking every second and amber only when vt state says late or stale, a zero baseline for counts and durations, a crosshair with the exact value and time. Redraws in place.' } } },
  argTypes: {
    data: { control: 'select', options: Object.keys(CASES), description: 'the synthetic case' },
    range: { control: 'inline-radio', options: ['', '1h', '24h', '7d', '30d', 'all'], description: 'the range picked (empty: the default for the series)' },
    width: { control: { type: 'number', min: 320, max: 1400, step: 10 }, description: 'the frame width, px (0 = the canvas width)' },
  },
  args: { data: 'partial', range: '', width: 760 },
  beforeEach() {
    const L = window.VT.live;
    const before = L.now;
    clock.now = NOW;
    L.now = () => clock.now;
    return () => { L.now = before; };
  },
  render: (args) => {
    const doc = CASES[args.data]();
    const id = doc.catalog.kpis[0].id;
    if (args.range) window.VT.live.ranges[id] = args.range; else delete window.VT.live.ranges[id];
    const el = document.createElement('vt-kpi-live');
    const f = frame(args.width, `synthetic · ${args.data}`);
    f.appendChild(el);
    el.show(doc, id, { height: 240 });
    return f;
  },
};

async function ready(root) {
  const el = root.querySelector('vt-kpi-live');
  for (let i = 0; i < 300 && !(el.dataset.state === 'ready' || el.dataset.state === 'empty'); i++) await new Promise((r) => setTimeout(r, 20));
  await expect(el.dataset.state).toBe('ready');
  return el;
}
/** The x labels ECharts laid out (its own tick placement, our formatter). */
const xLabels = (el) => {
  // the labels drawn: the axis's own min and max labels are laid out but hidden (showMinLabel / showMaxLabel: false)
  const x = el.chart.getOption().xAxis[0];
  return el.chart.getModel().getComponent('xAxis', 0).axis.getViewLabels().filter((l) => { const v = l.tick && typeof l.tick === "object" ? l.tick.value : l.tickValue; return Math.abs(v - x.min) > 1000 && Math.abs(v - x.max) > 1000; }).map((l) => l.formattedLabel).filter(Boolean);
};
const opt = (el) => el.chart.getOption();
const seriesById = (el, id) => opt(el).series.find((s) => s.id === id);

export const PartialPoint = {
  name: 'Partial point (today so far)',
  play: async ({ canvasElement }) => {
    const el = await ready(canvasElement);
    await expect(el.dataset.partial).toBe('true');
    // the later running line won (345, as of 10 min ago); the earlier one (120) is gone from the drawing
    const p = seriesById(el, 'p:0');
    const end = p.data[p.data.length - 1];
    await expect(end.value[1]).toBe(345);
    await expect(end.label.formatter).toBe('today so far');
    await expect(el.querySelector('[data-testid="vt-live-partial"]').textContent).toBe(`today so far · as of ${window.VT.live.clock(NOW - 10 * MIN)}`);
    await expect(p.lineStyle.type).toEqual([5, 4]);                       // dashed
    await expect(end.itemStyle.borderWidth).toBe(2);                       // hollow ring
    await expect(opt(el).series.flatMap((s) => s.data).some((d) => d.value[1] === 120)).toBe(false);
    // a per-day KPI: UTC days, a zero baseline for minutes, the unit named, now at the right
    await expect(opt(el).useUTC).toBe(true);
    await expect(opt(el).yAxis[0].min).toBe(0);
    await expect(opt(el).yAxis[0].name).toBe('min');
    await expect(seriesById(el, 'm:0').markLine.data[0].xAxis).toBe(NOW);
    await expect(el.dataset.range).toBe('7d');
    for (const l of xLabels(el)) await expect(l).toMatch(/^(Sun|Mon|Tue|Wed|Thu|Fri|Sat) \d{1,2}$/);
    await expect(el.querySelector('.vt-live-cap').textContent).toMatch(/UTC/);
    // calm: fresh is no colour
    const ago = el.querySelector('.vt-ago');
    await expect(ago.dataset.tone).toBeUndefined();
    await expect(ago.textContent).toBe('updated 10 min ago');
  },
};

export const Late = {
  args: { data: 'late' },
  play: async ({ canvasElement }) => {
    const el = await ready(canvasElement);
    const ago = el.querySelector('.vt-ago');
    await expect(ago.dataset.tone).toBe('late');
    await expect(ago.textContent).toBe('late · updated 40 min ago · expected every 15 min');
    // amber words: the theme's own warning ink, measured against a probe painted with the token
    const probe = document.createElement('span');
    probe.style.color = 'var(--warn-ink, #734500)';
    canvasElement.appendChild(probe);
    await expect(getComputedStyle(ago).color).toBe(getComputedStyle(probe).color);
    probe.remove();
    // the gap since the last write is shaded, from the write to now
    const area = seriesById(el, 'm:0').markArea;
    await expect(area.data[0][0].xAxis).toBe(NOW - 40 * MIN);
    await expect(area.data[0][1].xAxis).toBe(NOW);
    // the age ticks on its own: a minute later the words say so, without a redraw
    const chart = el.chart;
    clock.now = NOW + 60000;
    window.VT.live.tickAges(canvasElement);
    await expect(ago.textContent).toBe('late · updated 41 min ago · expected every 15 min');
    await expect(el.chart).toBe(chart);
    await expect(el.dataset.partial).toBe('false');
  },
};

export const Stale = {
  args: { data: 'stale' },
  play: async ({ canvasElement }) => {
    const el = await ready(canvasElement);
    const ago = el.querySelector('.vt-ago');
    await expect(ago.dataset.tone).toBe('stale');
    await expect(ago.textContent).toBe('stale · updated 4 d ago · expected daily');
    await expect(el.dataset.freshness).toBe('stale');
    await expect(seriesById(el, 'm:0').markArea.label.formatter).toMatch(/^no update since /);
  },
};

export const SubDailyStrip = {
  name: 'Sub-daily strip',
  args: { data: 'strip' },
  play: async ({ canvasElement }) => {
    const el = await ready(canvasElement);
    await expect(el.dataset.range).toBe('24h');                                   // the default for a sub-daily series
    const m = seriesById(el, 'm:0');
    await expect(m.areaStyle).toBeTruthy();                                        // a strip: a filled line
    await expect(m.showSymbol).toBe(false);
    const lo = window.VT.live.floor(NOW - DAY, HOUR, false);                       // 24 h back, to the whole hour
    await expect(Number(el.dataset.points)).toBe(strip().series.filter((p) => Date.parse(p.t) >= lo).length);
    await expect(Number(el.dataset.points)).toBeGreaterThanOrEqual(288);          // every 5-min reading of the day
    await expect(opt(el).xAxis[0].min).toBe(window.VT.live.floor(NOW - DAY, HOUR, false));
    await expect(opt(el).useUTC).toBe(false);
    await expect(xLabels(el).length).toBeGreaterThan(3);
    await expect(xLabels(el).every((l) => /^\d\d:\d\d$|^(Sun|Mon|Tue|Wed|Thu|Fri|Sat) \d{1,2}$/.test(l))).toBe(true);
    await expect(el.querySelector('.vt-live-cap').textContent).toMatch(/local time/);
  },
};

/** One story per range: the axis spans now minus the range to now, and its labels are of that span's kind. */
const axisAt = (range, pattern, span) => ({
  name: `Axis · ${range}`,
  args: { data: 'hourly', range },
  play: async ({ canvasElement }) => {
    const el = await ready(canvasElement);
    await expect(el.dataset.range).toBe(range);
    const x = opt(el).xAxis[0];
    // the range back from now, floored to a whole hour (under two days) or a whole local day
    const want = window.VT.live.floor(span ? NOW - span : NOW - 45 * DAY, (span || 45 * DAY) <= 2 * DAY ? HOUR : DAY, false);
    await expect(x.min).toBe(want);
    await expect(NOW - x.min).toBeLessThan((span || 45 * DAY) + DAY);
    await expect(x.max).toBeGreaterThan(NOW);                                     // the now line is inside
    const labels = xLabels(el);
    await expect(labels.length).toBeGreaterThan(1);
    for (const l of labels) await expect(l).toMatch(pattern);
    // the y axis: seconds, from zero (a duration)
    await expect(opt(el).yAxis[0].min).toBe(0);
    await expect(opt(el).yAxis[0].name).toBe('s');
    // the range control says which is on
    await expect(el.querySelector(`[data-live-range="${range}"]`).getAttribute('aria-pressed')).toBe('true');
  },
});
export const Axis1h = axisAt('1h', /^\d\d:\d\d$|^(Sun|Mon|Tue|Wed|Thu|Fri|Sat) \d{1,2}$/, HOUR);
export const Axis24h = axisAt('24h', /^\d\d:\d\d$|^(Sun|Mon|Tue|Wed|Thu|Fri|Sat) \d{1,2}$/, DAY);
export const Axis7d = axisAt('7d', /^(Sun|Mon|Tue|Wed|Thu|Fri|Sat) \d{1,2}$|^\d\d:\d\d$/, 7 * DAY);
export const Axis30d = axisAt('30d', /^(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) \d{1,4}$/, 30 * DAY);
export const AxisAll = axisAt('all', /^(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) \d{1,4}$/, null);

export const RangeAndPoll = {
  name: 'Range click and the 10 s poll (no flicker)',
  args: { data: 'hourly' },
  play: async ({ canvasElement }) => {
    const el = await ready(canvasElement);
    const chart = el.chart;
    el.querySelector('[data-live-range="30d"]').click();
    await expect(el.dataset.range).toBe('30d');
    await expect(opt(el).xAxis[0].min).toBe(window.VT.live.floor(NOW - 30 * DAY, DAY, false));
    // a poll brings one more reading: the same ECharts instance, the range kept, the reading drawn
    const doc = hourly();
    doc.series.push(point('queue_s', NOW - MIN, 99));
    doc.summary.queue_s.latest = { t: iso(NOW - MIN), value: 99, status: 'measured' };
    el.show(doc, 'queue_s', { height: 240 });
    for (let i = 0; i < 100 && !opt(el).series[0].data.some((d) => d.value[1] === 99); i++) await new Promise((r) => setTimeout(r, 20));
    await expect(opt(el).series[0].data.some((d) => d.value[1] === 99)).toBe(true);
    await expect(el.chart).toBe(chart);
    await expect(el.dataset.range).toBe('30d');
  },
};
