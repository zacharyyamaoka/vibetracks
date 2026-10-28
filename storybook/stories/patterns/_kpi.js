// The KPI stories' shared harness: the home's real KPI files, the synthetic documents the real read API wrote
// (storybook/scripts/make_kpi_fixtures.py), a fetch shim answering ../kpi/* from them, and the doc variants the states
// need (one point, nulls, many points). Nothing here draws: every pixel comes from kpi-chart.js and ECharts.
import '@home/vt-peek.css';
import '@home/kpi-chart.css';
// WHY the vendored file itself: the live page loads exactly this file lazily (kpi-chart.js K.echarts); a side-effect
// import sets window.echarts first, so the stories run the same build with no network.
import '@home/vendor/echarts/echarts.common.min.js';
import '@home/vt-peek.js';
import '@home/evidence.js';
import '@home/kpi-chart.js';
import '@home/kpi-live.css';
import '@home/kpi-live.js';
import docSyn from '../../fixtures/synthetic/kpi-doc.syn.json';
import docRuck from '../../fixtures/synthetic/kpi-doc.ruck.json';
import api from '../../fixtures/synthetic/kpi-api.syn.json';

const media = import.meta.glob('../../fixtures/synthetic/kpi-media/*.png', { eager: true, query: '?url', import: 'default' });
const MEDIA = Object.fromEntries(Object.entries(media).map(([path, url]) => [`kpi-media/${path.split('/').pop()}`, url]));
/** The fixtures name media as kpi-media/<file>; the story serves the copied PNG at Vite's URL. */
const withMedia = (body) => JSON.parse(JSON.stringify(body).replace(/kpi-media\/scene-\d+\.png/g, (m) => MEDIA[m] || m));

export const clone = (x) => JSON.parse(JSON.stringify(x));
/** The synthetic documents in the shape the page's drill-down now reads (kpi-chart.js answer(), PEP 0011 §6): the run
 *  rows, the items of each run, and vt state's slices of each KPI's latest point. Built from what the read API wrote
 *  for the same producer (kpi-api.syn.json), so every drill level shows the same data as before; nothing invented. */
function asBundle(doc) {
  const d = clone(doc);
  const all = (api['runs?all'] && api['runs?all'].runs) || [];
  d.runs = all.map((r) => withMedia(r));
  d.items = {};
  for (const [key, body] of Object.entries(api)) {
    const m = /^items\?run=(.+)$/.exec(key);
    if (m && body && Array.isArray(body.items)) d.items[m[1]] = withMedia(body.items);
  }
  const kpis = Object.fromEntries((d.catalog.kpis || []).map((k) => [k.id, k]));
  for (const id of Object.keys(d.summary || {})) {
    const pts = d.series.filter((p) => p.kpi === id && !p.slice && (p.labels || {}).role !== 'reference');
    const last = pts[pts.length - 1];
    const ids = last && last.source ? (last.source.run_ids || []).join(',') : '';
    const slices = {};
    for (const f of ((kpis[id] || {}).facets || [])) {
      const body = api[`slice?kpi=${id}&by=${f}&ids=${ids}`];
      if (body && Array.isArray(body.rows)) slices[f] = body.rows;
    }
    if (Object.keys(slices).length) d.summary[id] = Object.assign({}, d.summary[id], { slices });
  }
  return d;
}
// syn: the read API wrote its runs, items and slices (kpi-api.syn.json); ruck has none, so it keeps its document as is
export const DOCS = { syn: asBundle(docSyn), ruck: docRuck };

// ------------------------------------------------------------------ ../kpi/* answered from the fixture
const before = window.fetch.bind(window);
export const kpiCalls = [];
window.fetch = (input, init) => {
  const url = typeof input === 'string' ? input : input && input.url;
  const m = /^\.\.\/kpi\/(runs|items|slice|doc)\?(.*)$/.exec(url || '');
  if (!m) return before(input, init);
  kpiCalls.push(url);
  const q = new URLSearchParams(m[2]);
  let key = null, body = null;
  if (m[1] === 'doc') body = DOCS[q.get('track')] || null;
  else if (m[1] === 'runs') key = `runs?ids=${q.get('ids')}`;
  else if (m[1] === 'items') key = `items?run=${q.get('run')}`;
  else key = `slice?kpi=${q.get('kpi')}${q.get('by') ? '&by=' + q.get('by') : ''}&ids=${q.get('ids')}`;
  if (key) body = api[key] || null;
  // a run-strip pick (lane K2): any ids or a brushed from~to, filtered from every run as /kpi/runs does
  if (!body && m[1] === 'runs' && api['runs?all']) {
    const ids = (q.get('ids') || '').split(',').filter(Boolean);
    const lo = q.get('from') ? Date.parse(q.get('from')) : -Infinity, hi = q.get('to') ? Date.parse(q.get('to')) : Infinity;
    const runs = api['runs?all'].runs.filter((r) => (ids.length ? ids.includes(r.run_id) : true) && Date.parse(r.t) >= lo && Date.parse(r.t) <= hi);
    body = { track: q.get('track'), total: runs.length, runs };
  }
  const status = body ? 200 : 404;
  return Promise.resolve(new Response(JSON.stringify(body ? withMedia(body) : { error: `storybook: no fixture for ${url}` }),
    { status, headers: { 'Content-Type': 'application/json' } }));
};

// ------------------------------------------------------------------ doc variants for the states
const whole = (p) => !p.slice;
const isRef = (p) => (p.labels || {}).role === 'reference';
export const builds = (doc) => [...new Set(doc.series.filter((p) => whole(p) && !isRef(p)).map((p) => p.t))].sort((a, b) => Date.parse(a) - Date.parse(b));

/** Only the last build (and the gate evaluations at it): a track that has measured once. */
export function onePoint(doc) {
  const d = clone(doc), last = builds(d).pop();
  d.series = d.series.filter((p) => p.t === last && !isRef(p));
  for (const k of Object.keys(d.summary)) Object.assign(d.summary[k], { previous: null, change: null, n_points: 1, reference: null });
  return d;
}
/** Every point of one KPI null (not measured) and a few nulls in another: the chart must say so, never draw 0. */
export function withNulls(doc) {
  const d = clone(doc);
  d.series.forEach((p, i) => {
    if (p.kpi === 'compute_p95_s') p.value = null;
    if (p.kpi === 'compute_mean_s' && i % 7 === 0) p.value = null;
  });
  if (d.summary.compute_p95_s) Object.assign(d.summary.compute_p95_s, { latest: Object.assign({}, d.summary.compute_p95_s.latest, { value: null }), best: null, change: null });
  return d;
}
/** n builds, three lanes, deterministic (a linear congruential generator), climbing with noise; for density. */
export function manyPoints(doc, n) {
  const d = clone(doc);
  let seed = 7;
  const rnd = () => { seed = (seed * 1103515245 + 12345) % 2147483648; return seed / 2147483648; };
  const t0 = Date.parse('2026-06-01T09:00:00-07:00');
  const lanes = ['models', 'envs', 'ruler'];
  const series = [];
  for (let i = 0; i < n; i++) {
    const t = new Date(t0 + i * 8 * 3600000).toISOString();
    const lane = lanes[Math.floor(rnd() * 3)], status = rnd() < 0.2 ? 'estimate' : 'measured';
    const sr = Math.min(0.95, 0.45 + 0.35 * (i / n) + (rnd() - 0.5) * 0.06), cm = 2.6 - 0.8 * (i / n) + (rnd() - 0.5) * 0.15;
    const labels = { lane, model: `M${1 + Math.floor((4 * i) / n)}`, role: 'champion', ...(i % 60 === 0 && i ? { event: `champion → M${1 + Math.floor((4 * i) / n)}` } : {}) };
    const source = { code_sha: (0x1000000 + i * 7919).toString(16), bench_version: `v${1 + Math.floor((3 * i) / n)}`, run_ids: [] };
    series.push({ kpi: 'sppm', t, value: (60 * sr) / cm, status, labels, source }, { kpi: 'success_rate', t, value: sr, status, labels, source },
      { kpi: 'compute_mean_s', t, value: cm, status, labels, source }, { kpi: 'compute_p95_s', t, value: cm * 1.25, status, labels, source });
  }
  d.series = series;
  d.activity = [];   // the invented builds have no runs behind them: no run strip
  return d;
}

/** Presses on a run-strip mark of a chart, as a pointer would (the strip handles its own pointer events, lane K2):
 *  a click on a mark no other shares a pixel with (a click lists the nearest one), or a drag across a fraction [a, b]
 *  of the strip for a brush. Resolves with the vtk-runs detail and the runs the press should pick. */
export function pressStrip(el, brush) {
  const g = el._strips[0];
  const runs = el._stripRuns(g).sort((p, q) => p.px - q.px);
  const rect = el.chart.getModel().getComponent('grid', g).coordinateSystem.getRect();
  const box = el._host.getBoundingClientRect();
  const y = box.top + rect.y + rect.height / 2;
  let x0, x1, want;
  if (!brush) {
    const lone = runs.find((q, k) => (k === 0 || q.px - runs[k - 1].px > 0.5) && (k === runs.length - 1 || runs[k + 1].px - q.px > 0.5));
    x0 = x1 = box.left + lone.px; want = [lone.r.id];
  } else {
    const [a, b] = brush.map((f) => rect.x + rect.width * f);
    x0 = box.left + a; x1 = box.left + b; want = runs.filter((q) => q.px >= a && q.px <= b).map((q) => q.r.id);
  }
  const got = new Promise((resolve) => el.addEventListener('vtk-runs', (e) => resolve(e.detail), { once: true }));
  const target = el.querySelector('canvas') || el._host;
  target.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, cancelable: true, composed: true, button: 0, clientX: x0, clientY: y }));
  window.dispatchEvent(new PointerEvent('pointermove', { bubbles: true, clientX: x1, clientY: y }));
  window.dispatchEvent(new PointerEvent('pointerup', { bubbles: true, button: 0, clientX: x1, clientY: y }));
  return got.then((detail) => ({ detail, want }));
}

/** A frame of a given width with a fixture chip, like the other story files. */
export function frame(width, chip) {
  const el = document.createElement('div');
  el.className = 'sb-pad';
  el.style.width = width ? `${width}px` : '';
  el.style.maxWidth = '100%';
  if (chip) el.innerHTML = `<div class="sb-fixture">${chip}</div>`;
  return el;
}

/** Resolves when the progress chart has drawn (data-state="ready"). */
export async function drawn(el, timeout = 8000) {
  const t0 = Date.now();
  while (el.dataset.state !== 'ready') {
    if (Date.now() - t0 > timeout) throw new Error(`chart not ready: ${el.dataset.state}`);
    await new Promise((r) => setTimeout(r, 30));
  }
  return el;
}
export async function until(fn, timeout = 8000) {
  const t0 = Date.now();
  for (;;) {
    const v = fn();
    if (v) return v;
    if (Date.now() - t0 > timeout) throw new Error('timed out');
    await new Promise((r) => setTimeout(r, 30));
  }
}
