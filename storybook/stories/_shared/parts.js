// Pattern stories: a home part rendered from its props alone (VT.ui.<part>(props) -> HTML string), in the page's own
// frame (main.main > .page.pg: the container queries and the .pg rules every part is styled by). The story's args ARE
// the props; nothing renders a page and plucks a node out of it. Pages/* still mount whole pages (_shared/page.js).
import { PATTERN } from './layers.js';
import { until, fixtureSet, useFixture } from './page.js';

export { until, fixtureSet, useFixture };

/** The clock every synthetic pattern story reads (VT.ago, ages): the synthetic fixture's generated_at, so "3 h ago"
 *  never drifts with the day the tests run. */
export const CLOCK = '2026-10-09T12:00:00-07:00';

/** A pattern meta's parameters: the padded canvas, a fixed clock, and axe as a gate.
 *  WHY color-contrast off and nothing else: the parts wear Claude Desktop's own muted ink (tokens.css, copied verbatim
 *  on Zach's Oct 9 instruction, "do not retune these by eye"), which axe flags below 4.5:1 on small labels; retuning
 *  it is Zach's call. Every other rule fails the gate. */
export const PART = {
  ...PATTERN.parameters,
  clock: CLOCK,
  a11y: { test: 'error', config: { rules: [{ id: 'color-contrast', enabled: false }] } },
};
/** PART with more axe rules off, each for a stated reason (a story names why, beside the call). */
export const partWithout = (...ids) => ({ ...PART, a11y: { test: 'error', config: { rules: ['color-contrast', ...ids].map((id) => ({ id, enabled: false })) } } });

/** The page frame a part sits in on the home: `area` is main's data-area (home, track, review). */
function shell(area) {
  const root = document.createElement('div');
  root.className = 'vlm sb-part';
  root.dataset.testid = 'sb-frame';
  root.innerHTML = `<main class="main" data-area="${area || 'track'}"><div class="page pg" style="margin:0;max-width:none"><div data-testid="sb-part"></div></div></main>`;
  return root;
}

/** A pure part: its HTML in the page frame. */
export function frame(html, opts) {
  const root = shell(opts && opts.area);
  const slot = root.querySelector('[data-testid="sb-part"]');
  if (opts && opts.width) slot.style.width = `${opts.width}px`;
  slot.style.maxWidth = '100%';
  slot.innerHTML = html;
  return root;
}

/**
 * A part that asks for a render itself (VT.render: a README that finished loading, a click on a data-act control): the
 * story's render function is called again and the frame re-drawn, the way app.js re-renders the page.
 * WHY skip identical markup: a re-render that changes nothing must not replace the nodes under the pointer. A click is
 * pointerdown, then pointerup, then click; a node swapped between them takes the click with it (the Readme story's
 * "waiting for the opened README" flake, Oct 14).
 */
export function live(render, opts) {
  const VT = window.VT;
  let root, slot;
  if (opts && opts.bare) {   // a part that is itself a page region (the sidebar): its own flex row, no page frame
    root = slot = document.createElement('div');
    root.className = 'vlm sb-part';
    root.dataset.testid = 'sb-frame';
  } else {
    root = shell(opts && opts.area);
    slot = root.querySelector('[data-testid="sb-part"]');
  }
  if (opts && opts.width) slot.style.width = `${opts.width}px`;
  slot.style.maxWidth = '100%';
  let last = null;
  const draw = () => {
    const html = render();
    if (html !== last) {
      const held = VT.keptFocus ? VT.keptFocus(slot) : null;   // as app.js's render: the field being typed in keeps focus
      slot.innerHTML = html; last = html;
      if (VT.refocus) VT.refocus(slot, held);
    }
    if (opts && opts.after) opts.after(slot);
  };
  root.addEventListener('click', (ev) => {
    const el = ev.target.closest('[data-act]');
    if (!el || !root.contains(el)) return;
    const fn = VT.actions[el.dataset.act];
    if (!fn) return;
    const again = fn(el, ev);
    ev.stopPropagation();
    if (el.tagName === 'A' || el.tagName === 'BUTTON') ev.preventDefault();
    if (again !== false) VT.render();
  });
  VT.render = draw;
  draw();
  return root;
}

/** The part's root once drawn (the slot's first element). */
export const part = (root) => root.querySelector('[data-testid="sb-part"] > *');

// ------------------------------------------------------------------ synthetic inputs (the documents' real shapes)
const ITER = ['W0', 'W1', 'W2', 'W3', 'W4', 'W5'];
const DATES = ['2026-10-01', '2026-10-03', '2026-10-05', '2026-10-07', '2026-10-08', '2026-10-09'];
/** A series in the track document's shape: values in iteration order, null = not measured that wave. */
export const series = (values, of) => values.map((v, i) => ({ iteration: ITER[i], date: DATES[i], value: v, of: of == null ? null : of, measured: v != null, note: null }));

/** A soft KPI (track document kpis.soft[]). */
export function softKpi(id, label, values, extra) {
  return Object.assign({ id, label, unit: null, direction: 'higher', target: null, baseline: null, status: null, note: null, north_star: false, series: series(values) }, extra || {});
}
/** A hard gate (track document kpis.gates[]): its last reading and the backend's pass / fail / unknown. */
export function gate(id, label, values, target, verdict, extra) {
  const last = [...values].reverse().find((v) => v != null);
  const i = values.lastIndexOf(last);
  return Object.assign({ id, label, unit: null, direction: 'lower', target, baseline: null, status: null, note: null, north_star: false, series: series(values),
    gate: Object.assign({ pass: verdict.pass, why: verdict.why, value: last == null ? null : last, of: null, iteration: last == null ? null : ITER[i] }) }, extra || {});
}

/** vt state's KPI summaries of a track file (kpis[]: latest, best, trend) as the KPI cards part's props: a story's
 *  stand-in for the legacy adapter tiles, which a bundle no longer carries (the page draws its KPIs with kpi-chart.js). */
function softFrom(file) {
  return (file.kpis || []).map((k) => ({
    id: k.id, label: k.title || k.id, unit: k.unit || null, direction: k.direction || 'higher', north_star: k.level === 0,
    target: k.target == null ? null : { value: k.target, label: `target ${k.target}` }, baseline: null, note: null, level: 'header',
    status: { word: k.trend ? `${k.trend} over 7 d` : 'trend unknown', tone: k.trend === 'worse' ? 'warn' : null },
    series: k.latest ? [{ iteration: null, date: k.latest.t, value: k.latest.value, of: null, measured: k.latest.value != null }] : [],
  }));
}
/** The fixture's richest track for which want(trackDoc, track) holds ("From the fixture" stories): the props the page
 *  itself would hand its parts (VT.trackDoc maps the track file; the summary is state.json's), with the clock set. */
export function fixtureTrack(ctx, want) {
  const set = fixtureSet(ctx.globals);
  useFixture(set);
  const VT = window.VT;
  let best = null, score = -1;
  for (const summary of set.doc.tracks || []) {
    const file = set.get(`tracks/${summary.id}.json`);
    const d0 = file ? VT.trackDoc(summary.id) : null;
    if (!d0) continue;
    const d = Object.assign({}, d0, { kpis: Object.assign({}, d0.kpis, { soft: softFrom(file) }) });
    const t = Object.assign({}, VT.findTrack(summary.id), { sessions: d.sessions });
    if (want && !want(d, t)) continue;
    const k = d.kpis || {};
    const s = (k.soft || []).length * 2 + (k.gates || []).length * 2 + Math.min(4, ((d.audits || {}).rounds || []).length) + Math.min(4, (d.timeline || []).length / 10) + t.sessions.length;
    if (s > score) { score = s; best = { set, track: t, doc: d, top: VT.topOf(t) }; }
  }
  return best;
}
/** The provenance chip a fixture story carries (which set its data came from). */
export function chip(root, label) {
  const el = document.createElement('div');
  el.className = 'sb-fixture';
  el.textContent = `fixture: ${label}`;
  root.style.position = 'relative';
  root.append(el);
  return root;
}
