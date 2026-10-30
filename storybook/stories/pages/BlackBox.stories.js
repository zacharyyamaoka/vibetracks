// PEP 0019 §6: the four-tab track page. Overview · Spec · Feedback · Iterations lead; every other tab is under "More ▾".
// The Overview leads with the score chart (Evo's: kept filled green, discarded grey, failed hollow red, the best so far an
// orange step line), y switchable between the shall % and the ruler's objective; Iterations is the chart larger with
// data-ui's table and side peek; Spec leads with the requirements (spec items) in four orders; Feedback says what each
// row became. The data is storybook/fixtures/bundle-iterations, vt state over fixtures/iterations (make_iterations.py's
// tables). Each play MEASURES what was drawn against that track file: point counts, colours, positions and the step
// line against the numbers, the peek's width as it is dragged and remembered, the act/feedback body a pick sends.
// Synthetic data only.
import { expect, userEvent } from 'storybook/test';
import { page, until, HOME } from '../_shared/page.js';
import { fetchLog } from '../../lib/home.js';
import { PAGE, PHONE } from '../_shared/layers.js';
import { cleanup } from '../patterns/_tabs.js';
import '@home/tabs.css';
import '@home/keep.js';
import '@home/spec.css';
import '@home/spec.js';
import '@home/feedback.css';
import '@home/feedback.js';
import '@home/iterations.css';
import '@home/iterations.js';

// the kit from Storybook's static dirs (.storybook/main.js), as vt serve's /vendor serves it
window.VT_KIT_BASE = new URL('/vendor/data-ui/', location.href).href;
const PEEK_KEY = 'data-ui/panel-width/peek:vt-iterations-views';
const TRACK = 't-chart';

const box = (el) => el.getBoundingClientRect();
const shown = (el) => !!el && box(el).height > 0 && (!el.checkVisibility || el.checkVisibility());
const file = () => window.VT.B.track(TRACK).data;
const block = () => file().iterations;
const writes = () => fetchLog.filter((c) => c.method === 'POST');
/** The track page on a tab, this viewer's choices forgotten (the metric, the peek width, the spec's order). */
const render = (tab, opts = {}) => (args, ctx) => {
  const VT = window.VT;
  VT.feedback.reset();
  VT.iterations.reset();
  VT.iterations.prefs.metric = {};
  try {
    for (const k of ['vt-iterations', PEEK_KEY, 'vt-spec-view']) localStorage.removeItem(k);
    if (opts.metric) localStorage.setItem('vt-iterations', JSON.stringify({ metric: { [TRACK]: opts.metric } }));
    if (opts.metric) VT.iterations.prefs.metric[TRACK] = opts.metric;
  } catch (e) { /* ok */ }
  VT.pop = null;
  return page(ctx, () => ({ route: { name: 'track', id: opts.track || TRACK, query: Object.assign(tab ? { tab } : {}, opts.query || {}) } }));
};
/** A part once the page has settled: the track file's late render replaces the page's nodes, so a play acts only on
 *  a node that stayed the same for 400 ms. */
function settled(root, sel, what) {
  let last = null, since = 0;
  return until(() => {
    const el = root.querySelector(sel);
    if (el !== last) { last = el; since = performance.now(); return null; }
    return el && performance.now() - since > 400 ? el : null;
  }, what || sel, 15000);
}
const tabIds = (root) => [...root.querySelectorAll('.pg-tabs [role="tab"]')].map((b) => b.dataset.id);
const pageTab = (root) => root.querySelector('[data-testid="vt-track-page"]').dataset.tab;
/** A CSS colour as the page resolves it (a token, or a token's mix). */
const ink = (root, value) => { const probe = document.createElement('span'); probe.style.color = value; root.append(probe); const c = getComputedStyle(probe).color; probe.remove(); return c; };
/** The step line's vertices, in percent of the plot: [[x, y], ...] from its M/H/V path. */
function steps(d) {
  const out = [];
  let x = 0, y = 0;
  for (const m of d.matchAll(/([MHV])([\d.]+)(?:\s([\d.]+))?/g)) {
    if (m[1] === 'M') { x = +m[2]; y = +m[3]; } else if (m[1] === 'H') x = +m[2]; else y = +m[2];
    out.push([x, y]);
  }
  return out;
}

export default {
  title: 'Pages/Black box (four tabs)',
  tags: ['autodocs'],
  parameters: { ...PAGE.parameters, ...HOME, data: 'iterations', docs: { ...HOME.docs, description: { component: 'PEP 0019 §6: Overview · Spec · Feedback · Iterations lead every track; Results, Activity, Agents, Auditor, Reports and the note\'s own tabs are under More ▾, still routed by ?tab=. The Overview leads with the score chart over the iterations (Evo\'s colours and best-so-far step line, y switchable between the shall % and the objective); Iterations adds data-ui\'s table and resizable side peek; Spec leads with the requirements in four orders; Feedback says which spec item each row became.' } } },
  beforeEach: () => { const undo = cleanup(); return () => { undo(); window.VT.feedback.reset(); window.VT.iterations.reset(); window.VT.pop = null; }; },
};

/** The four tabs lead, More ▾ holds the rest; the keyboard reaches every one: arrows along the tabs (onto More without
 *  opening it), Enter opens its menu on the first item, ↓ moves, Enter picks; Escape closes and returns to More. */
export const FourTabs = {
  name: 'Tabs · four lead, the rest under More (keyboard)',
  render: render('overview'),
  play: async ({ canvasElement }) => {
    await settled(canvasElement, '[data-testid="vt-it-chart"]', 'the overview chart');
    await expect(tabIds(canvasElement)).toEqual(['overview', 'spec', 'feedback', 'iterations', 'pgmore']);
    const more = canvasElement.querySelector('[data-testid="vt-track-more"]');
    await expect(more.textContent.trim()).toBe('More ▾');
    await expect(more.getAttribute('aria-haspopup')).toBe('menu');
    await expect(more.getAttribute('aria-expanded')).toBe('false');
    // arrows: End lands on More and selects nothing
    canvasElement.querySelector('[data-testid="vt-track-tab-overview"]').focus();
    await userEvent.keyboard('{End}');
    await until(() => document.activeElement && document.activeElement.dataset.testid === 'vt-track-more', 'focus on More');
    await expect(pageTab(canvasElement)).toBe('overview');
    // Enter opens the menu on its first item: every other tab, in order
    await userEvent.keyboard('{Enter}');
    const menu = await until(() => canvasElement.querySelector('[data-testid="vt-more-menu"]'), 'the More menu');
    const items = [...menu.querySelectorAll('[role="menuitem"]')].map((b) => b.dataset.id);
    await expect(items).toEqual(['results', 'activity', 'agents', 'auditor']);
    await until(() => document.activeElement && document.activeElement.dataset.id === 'results', 'focus on Results');
    await expect(canvasElement.querySelector('[data-testid="vt-track-more"]').getAttribute('aria-expanded')).toBe('true');
    // under More, its left edge on More's
    await expect(Math.abs(box(menu).left - box(canvasElement.querySelector('[data-testid="vt-track-more"]')).left)).toBeLessThanOrEqual(1);
    await userEvent.keyboard('{ArrowDown}');
    await expect(document.activeElement.dataset.id).toBe('activity');
    await userEvent.keyboard('{Enter}');
    await until(() => pageTab(canvasElement) === 'activity', 'the Activity tab');
    await expect(canvasElement.querySelector('[data-testid="vt-more-menu"]')).toBeNull();
    // the open one shows in the list, selected, before More; focus is on it; the URL says it
    await expect(tabIds(canvasElement)).toEqual(['overview', 'spec', 'feedback', 'iterations', 'activity', 'pgmore']);
    await until(() => document.activeElement && document.activeElement.dataset.testid === 'vt-track-tab-activity', 'focus on Activity');
    await expect(location.hash).toContain('tab=activity');
    // Escape closes the menu and gives focus back to More
    canvasElement.querySelector('[data-testid="vt-track-more"]').focus();
    await userEvent.keyboard('{ArrowDown}');
    await until(() => canvasElement.querySelector('[data-testid="vt-more-menu"]'), 'the menu again');
    await userEvent.keyboard('{Escape}');
    await until(() => !canvasElement.querySelector('[data-testid="vt-more-menu"]'), 'the menu closed');
    await until(() => document.activeElement && document.activeElement.dataset.testid === 'vt-track-more', 'focus back on More');
    // a click elsewhere closes it too
    await userEvent.click(canvasElement.querySelector('[data-testid="vt-track-more"]'));
    await until(() => canvasElement.querySelector('[data-testid="vt-more-menu"]'), 'opened by a click');
    await userEvent.click(canvasElement.querySelector('.pg-body'));
    await until(() => !canvasElement.querySelector('[data-testid="vt-more-menu"]'), 'closed by a click outside');
  },
};

/** An old link still opens its tab: ?tab=sessions (before r3) is Agents, shown in the list while open. */
export const OldLink = {
  name: 'Tabs · an old ?tab= link still opens its tab',
  render: render('sessions'),
  play: async ({ canvasElement }) => {
    await settled(canvasElement, '[data-testid="vt-track-tab-agents"]', 'the Agents tab');
    await expect(pageTab(canvasElement)).toBe('agents');
    await expect(canvasElement.querySelector('[data-testid="vt-track-tab-agents"]').getAttribute('aria-selected')).toBe('true');
  },
};

/** The Overview's lead: the answer in one line, then one point per iteration, coloured by its verdict, at its
 *  generation's x and its shall % (parallel variants of G5 side by side), and the best so far as an orange step line
 *  through vt state's best_so_far values. */
export const OverviewChart = {
  name: 'Overview · the score chart, points and best line vs the data',
  render: render('overview'),
  play: async ({ canvasElement }) => {
    const chart = await settled(canvasElement, '[data-testid="vt-it-chart"]', 'the overview chart');
    // the chart leads: before the hero and the KPIs
    const secs = [...canvasElement.querySelectorAll('.pg-body > .pg-sec')].map((s) => s.dataset.section);
    await expect(secs.indexOf('score')).toBeLessThan(secs.indexOf('hero') === -1 ? 99 : secs.indexOf('hero'));
    await expect(secs.indexOf('score')).toBeLessThan(secs.indexOf('kpis'));
    await expect(canvasElement.querySelector('[data-testid="vt-it-answer"]').textContent).toBe('Best G6-2 · 57.1% of shalls · Chart draw time 205 ms ↓');
    await expect(canvasElement.querySelector('[data-testid="vt-it-spec"]').textContent).toBe('4 of 7 shalls pass · 1 objective · 9 iterations');
    const items = block().items;
    const pts = [...chart.querySelectorAll('[data-testid="vt-it-pt"]')];
    await expect(pts.map((p) => p.dataset.id)).toEqual(items.map((x) => x.id));
    await expect(pts.length).toBe(9);
    const area = box(chart.querySelector('[data-testid="vt-it-area"]'));
    const fill = (p) => getComputedStyle(p, '::after');
    const kept = ink(chart, 'var(--it-kept)'), danger = ink(chart, 'var(--danger)'), grey = ink(chart, 'var(--ink-3)');
    for (const [i, x] of items.entries()) {
      const p = pts[i];
      await expect(p.dataset.verdict).toBe(x.verdict);
      if (x.verdict === 'kept') await expect(fill(p).backgroundColor).toBe(kept);
      if (x.verdict === 'discarded') await expect(fill(p).backgroundColor).toBe(grey);
      if (x.verdict === 'failed') { await expect(fill(p).borderTopColor).toBe(danger); await expect(fill(p).backgroundColor).toBe(ink(chart, 'var(--surface)')); }
      // y: the shall %, 0 at the bottom of the plot and 100 at its top
      const cy = box(p).top + box(p).height / 2;
      await expect(Math.abs(cy - (area.bottom - (x.score.shall_pct / 100) * area.height))).toBeLessThanOrEqual(1.5);
    }
    // x: one column per generation, left to right; G5's three variants side by side, within 15 px of their column
    const cx = (id) => { const b = box(pts[items.findIndex((x) => x.id === id)]); return b.left + b.width / 2; };
    const gens = [...new Set(items.map((x) => x.gen))];
    const col = gens.map((g) => cx(items.find((x) => x.gen === g && x.variant === 1).id));
    await expect(col).toEqual(col.slice().sort((a, b) => a - b));
    await expect(cx('G5-1')).toBeLessThan(cx('G5-2'));
    await expect(cx('G5-2')).toBeLessThan(cx('G5-3'));
    await expect(cx('G5-3') - cx('G5-1')).toBeLessThanOrEqual(30);
    // the step line: orange, one level per generation from the first kept one, each at the best so far's shall %
    const line = chart.querySelector('[data-testid="vt-it-best"]');
    await expect(getComputedStyle(line).stroke).toBe(ink(chart, 'var(--it-best)'));
    const levels = [...new Set(steps(line.getAttribute('d')).map(([, y]) => +(100 - y).toFixed(1)))];
    const last = new Map();
    for (const b of block().best_so_far) last.set(items.find((x) => x.id === b.id).gen, b.shall_pct);
    const want = [...new Set([...last.values()].filter((v) => v != null))];
    await expect(levels).toEqual(want);
    await expect(want).toEqual([71.4, 57.1]);
    // the holders of the best wear the orange ring
    const holders = new Set(block().best_so_far.map((b) => b.holder).filter(Boolean));
    await expect(pts.filter((p) => p.classList.contains('holder')).map((p) => p.dataset.id)).toEqual(items.filter((x) => holders.has(x.id)).map((x) => x.id));
    // one Tab stop: the newest point
    await expect(pts.filter((p) => p.tabIndex === 0).map((p) => p.dataset.id)).toEqual(['G6-2']);
  },
};

/** The y switch: Objective draws the ruler's objective (chart_ms, lower is better) and its best line through vt state's
 *  values; the pick is remembered for this track. */
export const MetricSwitch = {
  name: 'Overview · y switches to the objective, remembered',
  render: render('overview'),
  play: async ({ canvasElement }) => {
    await settled(canvasElement, '[data-testid="vt-it-chart"]', 'the overview chart');
    await expect(canvasElement.querySelector('[data-testid="vt-it-axis"]').textContent).toBe('Shalls passing, % (higher is better)');
    await userEvent.click(canvasElement.querySelector('[data-testid="vt-it-metric-objective"]'));
    const chart = await until(() => canvasElement.querySelector('[data-testid="vt-it-chart"][data-metric="objective"]'), 'the objective chart');
    await expect(canvasElement.querySelector('[data-testid="vt-it-axis"]').textContent).toBe('Chart draw time, ms (lower is better)');
    await expect(canvasElement.querySelector('[data-testid="vt-it-metric-objective"]').getAttribute('aria-pressed')).toBe('true');
    const pts = [...chart.querySelectorAll('[data-testid="vt-it-pt"]')];
    await expect(pts.map((p) => +p.dataset.y)).toEqual(block().items.map((x) => x.score.objective));
    // lower is drawn lower: G1-1 (410 ms) above G6-2 (205 ms)
    const y = (id) => box(pts.find((p) => p.dataset.id === id)).top;
    await expect(y('G1-1')).toBeLessThan(y('G6-2'));
    // the step line ends at the best value, 205, level with G6-2
    const line = chart.querySelector('[data-testid="vt-it-best"]');
    const v = steps(line.getAttribute('d'));
    const area = box(chart.querySelector('[data-testid="vt-it-area"]'));
    const endY = area.top + (v[v.length - 1][1] / 100) * area.height;
    const g62 = box(pts.find((p) => p.dataset.id === 'G6-2'));
    await expect(Math.abs(endY - (g62.top + g62.height / 2))).toBeLessThanOrEqual(1.5);
    await until(() => JSON.parse(localStorage.getItem('vt-iterations') || '{}').metric[TRACK] === 'objective', 'the pick remembered');
  },
};

/** Hover or focus a point: its tooltip (id, verdict, why, commits, score); arrows move along the points and the
 *  tooltip follows. */
export const Tooltip = {
  name: 'Overview · tooltip on hover and focus, arrows move',
  render: render('overview'),
  play: async ({ canvasElement }) => {
    const chart = await settled(canvasElement, '[data-testid="vt-it-chart"]', 'the overview chart');
    const tip = chart.querySelector('[data-testid="vt-it-tip"]');
    await expect(tip.hidden).toBe(true);
    const g61 = chart.querySelector('[data-testid="vt-it-pt"][data-id="G6-1"]');
    g61.dispatchEvent(new MouseEvent('mouseover', { bubbles: true }));
    await expect(shown(tip)).toBe(true);
    const x = block().items.find((i) => i.id === 'G6-1');
    for (const want of ['G6-1', 'Failed', x.why, 'commits a11ce0000005', '42.9% of shalls (3 of 7)', 'Chart draw time 260 ms', '2026-10-08 09:00 UTC']) await expect(tip.textContent).toContain(want);
    // beside its point, inside the chart
    await expect(box(tip).right).toBeLessThanOrEqual(box(chart).right + 1);
    g61.dispatchEvent(new MouseEvent('mouseout', { bubbles: true }));
    await expect(tip.hidden).toBe(true);
    // keyboard: focus shows it; → moves to the next point in time order
    const g53 = chart.querySelector('[data-testid="vt-it-pt"][data-id="G5-3"]');
    g53.focus();
    await expect(tip.textContent).toContain('G5-3');
    await expect(tip.textContent).toContain('Canvas, no frame cap');
    await userEvent.keyboard('{ArrowRight}');
    await expect(document.activeElement.dataset.id).toBe('G6-1');
    await expect(tip.textContent).toContain('G6-1');
    await expect(document.activeElement.tabIndex).toBe(0);
    await userEvent.keyboard('{Home}');
    await expect(document.activeElement.dataset.id).toBe('G1-1');
  },
};

/** A click on a point opens the Iterations tab with that iteration in the side peek. */
export const ClickThrough = {
  name: 'Overview · a point opens its iteration on the Iterations tab',
  render: render('overview'),
  play: async ({ canvasElement }) => {
    const chart = await settled(canvasElement, '[data-testid="vt-it-chart"]', 'the overview chart');
    chart.querySelector('[data-testid="vt-it-pt"][data-id="G5-3"]').click();
    await until(() => pageTab(canvasElement) === 'iterations', 'the Iterations tab');
    const peek = await until(() => { const el = window.VT.iterations.element(); const p = el && el.querySelector('.dv-peek'); return shown(p) && p.textContent.includes('G5-3') ? p : null; }, 'the G5-3 peek', 20000);
    await expect(peek.textContent).toContain('Canvas, no frame cap');
    await expect(window.VT.iterations.element().peeked.id).toBe('G5-3');
    // the chart there marks it
    await until(() => canvasElement.querySelector('.it-chart.large [data-testid="vt-it-pt"].sel[data-id="G5-3"]'), 'the point marked');
  },
};

/** Live pushes re-render the page whole: the chart keeps its exact box, and what follows it does not move. */
export const NoLayoutShift = {
  name: 'Overview · no layout shift across a re-render',
  render: render('overview'),
  play: async ({ canvasElement }) => {
    await settled(canvasElement, '[data-testid="vt-it-chart"]', 'the overview chart');
    const measure = () => {
      const c = box(canvasElement.querySelector('[data-testid="vt-it-overview"]'));
      const next = canvasElement.querySelector('.pg-sec[data-section="score"] + .pg-sec');
      return [c.top, c.height, c.width, next ? box(next).top : null];
    };
    const before = measure();
    await expect(before[3]).not.toBeNull();
    for (let i = 0; i < 3; i++) {
      window.VT.render();
      await new Promise((r) => requestAnimationFrame(() => r()));
      await expect(measure()).toEqual(before);
    }
    // the metric switch changes the drawing, never the box
    await userEvent.click(canvasElement.querySelector('[data-testid="vt-it-metric-objective"]'));
    await until(() => canvasElement.querySelector('[data-testid="vt-it-chart"][data-metric="objective"]'), 'the objective chart');
    await expect(measure()).toEqual(before);
  },
};

/** The Iterations tab: the chart larger, the ruler in one line, data-ui's table newest first, and the verdict chips
 *  (All · Kept · Discarded · Failed) each showing exactly its rows. */
export const IterationsTable = {
  name: 'Iterations · table newest first, filter chips',
  render: render('iterations'),
  play: async ({ canvasElement }) => {
    await settled(canvasElement, '[data-testid="vt-it-tab"]', 'the Iterations tab');
    const large = canvasElement.querySelector('.it-chart.large');
    await expect(box(large.querySelector('[data-testid="vt-it-area"]')).height).toBeGreaterThan(200);
    await expect(canvasElement.querySelector('[data-testid="vt-it-ruler"]').textContent).toContain('hash 954747dbcd27');
    const drawnIds = () => { const el = window.VT.iterations.element(); return el ? [...el.querySelectorAll('.dv-view [data-id]')].filter(shown).map((r) => r.dataset.id) : []; };
    const newest = block().items.map((x) => x.id).reverse();
    await until(() => drawnIds().length === newest.length, 'the table drawn', 20000);
    await expect(drawnIds()).toEqual(newest);
    const row = window.VT.iterations.element().querySelector('.dv-view [data-id="G6-2"]');
    for (const want of ['G6-2', 'Kept', 'Lazy axis labels', '57.1', '205', 'G5-1', '205 beats the best so far, 210']) await expect(row.textContent).toContain(want);
    const chip = (name) => [...canvasElement.querySelectorAll('[data-testid="vt-it-filter"]')].find((b) => b.textContent.trim().startsWith(name));
    for (const [name, verdict] of [['Kept', 'kept'], ['Discarded', 'discarded'], ['Failed', 'failed'], ['All', null]]) {
      await userEvent.click(chip(name));
      const want = block().items.filter((x) => !verdict || x.verdict === verdict).map((x) => x.id).reverse();
      await expect(chip(name).textContent.trim()).toBe(`${name} ${block().items.filter((x) => !verdict || x.verdict === verdict).length}`);
      await until(() => JSON.stringify(drawnIds()) === JSON.stringify(want), `the ${name} rows`, 10000);
      await expect(chip(name).getAttribute('aria-pressed')).toBe('true');
    }
  },
};

/** One iteration's peek: data-ui's side peek with its score per KPI term, the failing shalls named, its commits; the
 *  edge resizes (keyboard here, 16 px a press) and the width is remembered under data-ui's own key. */
export const Peek = {
  name: 'Iterations · the peek: terms, failing shalls, commits; resizes and remembers',
  render: render('iterations'),
  play: async ({ canvasElement }) => {
    await settled(canvasElement, '[data-testid="vt-it-tab"]', 'the Iterations tab');
    const el = await until(() => { const v = window.VT.iterations.element(); return v && v.querySelector('.dv-view [data-id="G6-1"]') ? v : null; }, 'the table', 20000);
    const cell = el.querySelector('.dv-view [data-id="G6-1"] td, .dv-view [data-id="G6-1"] [role="cell"]');
    await userEvent.click(cell || el.querySelector('.dv-view [data-id="G6-1"]'));
    const peek = await until(() => { const p = el.querySelector('.dv-peek'); return shown(p) && p.textContent.includes('G6-1') ? p : null; }, 'the peek');
    const statement = file().spec_items.find((x) => x.id === 'BB-010.5').statement;
    for (const want of ['Failed', 'breaks 2 shalls', 'Chart draw time (ms) · term ×1', '260', 'Page bundle size (kB)', '812', 'Frames per second while panning (fps)', '24',
      `BB-010.5 · ${statement}`, 'BB-010.3 ·', 'a11ce0000005']) {
      await expect(peek.textContent).toContain(want);
    }
    // inside the list's box, docked beside it from 1000 px of list (data-ui's rule), an overlay below that
    await expect(el.classList.contains('dv-split')).toBe(box(el).width >= 1000);
    await expect(box(peek).right).toBeLessThanOrEqual(box(el).right + 0.5);
    const handle = await until(() => { const h = el.querySelector('.dv-splitter'); return shown(h) ? h : null; }, "the peek's drag handle");
    const before = box(peek).width;
    handle.focus();
    await userEvent.keyboard('{ArrowLeft}{ArrowLeft}');
    await until(() => box(peek).width >= before + 31, 'the peek 32 px wider');
    await expect(Math.round(box(peek).width - before)).toBe(32);
    await until(() => Number(localStorage.getItem(PEEK_KEY)) === Math.round(box(peek).width), 'the width remembered');
    // the remembered width comes back with the next peek
    const width = Math.round(box(peek).width);
    el.closePeek();
    await userEvent.click(el.querySelector('.dv-view [data-id="G3-1"] td') || el.querySelector('.dv-view [data-id="G3-1"]'));
    const again = await until(() => { const p = el.querySelector('.dv-peek'); return shown(p) && p.textContent.includes('G3-1') ? p : null; }, 'the G3-1 peek');
    await until(() => Math.abs(box(again).width - width) <= 1, 'the remembered width');
  },
};

/** The Requirements (the Spec tab's default with spec items): the head, then the items in each of four orders; shalls
 *  first, the Future folded at the bottom. Every result is vt state's. */
export const Requirements = {
  name: 'Spec · requirements in four orders, shalls first, Future folded',
  render: render('spec'),
  play: async ({ canvasElement }) => {
    const req = await settled(canvasElement, '[data-testid="vt-req"]', 'the requirements');
    await expect(canvasElement.querySelector('[data-testid="vt-spec-part-req"]').getAttribute('aria-pressed')).toBe('true');
    await expect(canvasElement.querySelector('[data-testid="vt-req-head"] b').textContent).toBe('4 of 7 shalls pass · 57.1 %');
    const items = file().spec_items;
    const live = items.filter((x) => x.status !== 'deferred');
    const ids = (root) => [...root.querySelectorAll('[data-testid="vt-req-row"]')].map((r) => r.dataset.id);
    const shownIds = () => [...canvasElement.querySelectorAll('[data-testid="vt-req-row"]')].filter((r) => !r.closest('.rq-future')).map((r) => r.dataset.id);
    // By feature: one group per feature, in id order; in each, the shalls first
    const groups = [...req.querySelectorAll('[data-testid="vt-req-group"]')];
    await expect(groups.map((g) => g.dataset.feature)).toEqual(['BB-010', 'BB-020', 'BB-030']);
    await expect(ids(groups[0])).toEqual(['BB-010.1', 'BB-010.2', 'BB-010.3', 'BB-010.5', 'BB-010.4']);
    await expect(ids(groups[1])).toEqual(['BB-020.2', 'BB-020.1']);
    // each row: id, the verb, the statement as written, the method, vt state's result
    for (const x of live) {
      const row = req.querySelector(`[data-testid="vt-req-row"][data-id="${x.id}"]`);
      await expect(row.querySelector('.rq-verb').textContent).toBe(x.verb.toUpperCase());
      await expect(row.querySelector('.rq-st').textContent).toBe(x.statement);
      await expect(row.dataset.result).toBe(x.result);
    }
    await expect(req.querySelector('[data-id="BB-010.4"] [data-testid="vt-req-result"]').textContent).toBe('812 kB ↓');
    const failRes = req.querySelector('[data-id="BB-010.5"] [data-testid="vt-req-result"]');
    await expect(getComputedStyle(failRes).color).toBe(ink(req, 'var(--danger-ink)'));
    // the Future: folded, at the bottom, holding the deferred item
    const future = req.querySelector('[data-testid="vt-req-future"]');
    await expect(future.open).toBe(false);
    await expect(future.querySelector('[data-testid="vt-req-row"]').dataset.id).toBe('BB-040.1');
    await expect(box(future).top).toBeGreaterThan(box(groups[2]).bottom - 1);
    const order = async (name) => {
      await userEvent.click([...canvasElement.querySelectorAll('[data-testid="vt-req-order"]')].find((b) => b.textContent === name));
      await until(() => canvasElement.querySelector(`[data-testid="vt-req"][data-order]`) && [...canvasElement.querySelectorAll('[data-testid="vt-req-order"]')].find((b) => b.textContent === name).getAttribute('aria-pressed') === 'true', name);
    };
    // Flat: shalls first, each in id order
    await order('Flat');
    await expect(shownIds()).toEqual(['BB-010.1', 'BB-010.2', 'BB-010.3', 'BB-010.5', 'BB-020.2', 'BB-030.1', 'BB-030.2', 'BB-010.4', 'BB-020.1']);
    // By date added: newest first
    await order('By date added');
    await expect(shownIds()).toEqual(live.slice().sort((a, b) => Date.parse(b.added) - Date.parse(a.added)).map((x) => x.id));
    // Failing first: fail, unverified, measured, pass; shalls first within each
    await order('Failing first');
    await expect(shownIds()).toEqual(['BB-010.5', 'BB-020.2', 'BB-030.2', 'BB-010.4', 'BB-010.1', 'BB-010.2', 'BB-010.3', 'BB-030.1', 'BB-020.1']);
    await expect(JSON.parse(localStorage.getItem('vt-spec-view')).order).toBe('failing');
    // the tests are one switch away (the feature tree, PEP 0007)
    await userEvent.click(canvasElement.querySelector('[data-testid="vt-spec-part-tests"]'));
    await until(() => canvasElement.querySelector('[data-testid="vt-spec-tab"]').dataset.part !== 'req', 'the tests');
    await expect(canvasElement.querySelector('[data-testid="vt-req"]')).toBeNull();
    await expect(canvasElement.querySelector('[data-testid="vt-spec-state"], [data-testid="vt-spec-views"], [data-testid="vt-spec-notree"]')).not.toBeNull();
  },
};

/** A requirement's sources: a feedback row opens on the Feedback tab, marked; a quote carries its words in its
 *  tooltip; a URL is a link. */
export const Sources = {
  name: 'Spec · sources link to feedback rows, quotes, URLs',
  // ?item= opens the Requirements on an item (a feedback row's Became does this), whatever this viewer last picked
  render: render('spec', { query: { item: 'BB-010.1' } }),
  play: async ({ canvasElement }) => {
    const req = await settled(canvasElement, '[data-testid="vt-req"]', 'the requirements');
    const row = req.querySelector('[data-id="BB-010.1"]');
    const quote = row.querySelector('[data-testid="vt-req-src"][data-kind="quote"]');
    await expect(quote.title).toBe('“I want this concept of Iteration” (Daily Note Oct 29)');
    const url = req.querySelector('[data-id="BB-010.5"] a[data-testid="vt-req-src"]');
    await expect(url.getAttribute('href')).toBe('https://example.com/smooth-panning');
    // a person's row named by id reads as it was filed
    await expect(req.querySelector('[data-id="BB-010.2"] [data-kind="feedback"]').textContent).toContain("The score chart's y axis says nothing");
    await userEvent.click(row.querySelector('[data-testid="vt-req-src"][data-kind="feedback"]'));
    await until(() => pageTab(canvasElement) === 'feedback', 'the Feedback tab');
    const hit = await until(() => canvasElement.querySelector('[data-testid="vt-fb-row"].hit'), 'the row marked');
    await expect(hit.dataset.id).toBe('fb-0000b002');
    await until(() => document.activeElement === canvasElement.querySelector('[data-testid="vt-fb-row"].hit'), 'focus on the row');
  },
};

/** Feedback's Became: each row's spec item and its result, a link to it on the Spec tab; a row without one offers
 *  "→ spec?": a person's row picks an existing item (one act/feedback with `became`), and any row shows the command
 *  that makes a new one (the page has no write for spec items, PEP 0019 G-4). */
export const Became = {
  name: 'Feedback · Became column, the picker and the command',
  render: render('feedback'),
  play: async ({ canvasElement }) => {
    await settled(canvasElement, '[data-testid="vt-fb-table"]', 'the feedback table');
    const rowOf = (id) => canvasElement.querySelector(`[data-testid="vt-fb-row"][data-id="${CSS.escape(id)}"]`);
    const heads = [...canvasElement.querySelectorAll('[data-testid="vt-fb-table"] th')].map((h) => h.textContent);
    await expect(heads.slice(1)).toEqual(['Observed', 'Desired', 'Became', 'Status', 'Source', 'Filed']);
    for (const x of window.VT.doc.issues.items.filter((i) => i.track === TRACK)) {
      const b = rowOf(x.id).querySelector('[data-testid="vt-fb-became"]');
      if (!x.became) { await expect(b).toBeNull(); await expect(rowOf(x.id).querySelector('[data-testid="vt-fb-tospec"]')).not.toBeNull(); continue; }
      await expect(b.querySelector('.fb-bid').textContent).toBe(x.became.id);
      await expect(b.dataset.result).toBe(x.became.missing ? 'missing' : x.became.result);
    }
    // the picker: a person's row with none
    window.VT.B.actHook = (verb, body) => { fetchLog.push({ url: `act/${verb}`, method: 'POST', body }); return Promise.resolve({ ok: true, status: 202, body: { ok: true } }); };
    await userEvent.click(rowOf('fb-0000b004').querySelector('[data-testid="vt-fb-tospec"]'));
    const select = await until(() => canvasElement.querySelector('[data-testid="vt-fb-became-select"]'), 'the picker');
    await expect([...select.options].slice(1).map((o) => o.value)).toEqual(file().spec_items.filter((x) => x.status !== 'deferred').map((x) => x.id).concat(['BB-040.1']));
    await expect(canvasElement.querySelector('[data-testid="vt-fb-newspec-statement"]').value).toBe(rowOf('fb-0000b004').querySelector('[data-testid="vt-fb-cell-desired"]').textContent);
    await userEvent.selectOptions(select, 'BB-030.2');
    await userEvent.click(canvasElement.querySelector('[data-testid="vt-fb-became-save"]'));
    const sent = await until(() => writes()[0], 'the act/feedback write');
    await expect(sent).toEqual({ url: 'act/feedback', method: 'POST', body: { track: TRACK, id: 'fb-0000b004', became: 'BB-030.2' } });
    // shown at once, marked saving, in place
    const b = await until(() => rowOf('fb-0000b004').querySelector('[data-testid="vt-fb-became"]'), 'the row\'s became');
    await expect(b.dataset.result).toBe('saving');
    // a click on a Became opens the item on the Spec tab, marked and focused
    await userEvent.click(rowOf('fb-0000b001').querySelector('[data-testid="vt-fb-became"]'));
    await until(() => pageTab(canvasElement) === 'spec', 'the Spec tab');
    const hit = await until(() => canvasElement.querySelector('[data-testid="vt-req-row"].hit'), 'the item marked');
    await expect(hit.dataset.id).toBe('BB-010.2');
    await until(() => document.activeElement === hit, 'focus on the item');
  },
};

const acceptAll = (extra = {}) => {
  window.VT.B.actHook = (verb, body) => { fetchLog.push({ url: `act/${verb}`, method: 'POST', body }); return Promise.resolve({ ok: true, status: 202, body: { ok: true, item: 'BB-010.9', ...extra } }); };
};

/** Feedback → spec on the page (PEP 0019 G-4): a new spec item from a row, the row its source and what it became. */
export const NewSpecFromRow = {
  name: 'Feedback · a new spec item from this row',
  render: render('feedback'),
  play: async ({ canvasElement }) => {
    await settled(canvasElement, '[data-testid="vt-fb-table"]', 'the table');
    acceptAll();
    const row = canvasElement.querySelector('[data-testid="vt-fb-row"][data-id="fb-0000b004"]');
    await userEvent.click(row.querySelector('[data-testid="vt-fb-tospec"]'));
    const statement = await until(() => canvasElement.querySelector('[data-testid="vt-fb-newspec-statement"]'), 'the form');
    await userEvent.clear(statement);
    await userEvent.type(statement, 'The chart shall draw within a second.');
    await userEvent.click(canvasElement.querySelector('[data-testid="vt-fb-newspec-save"]'));
    const sent = await until(() => writes()[0], 'the act/spec write');
    await expect(sent).toEqual({ url: 'act/spec', method: 'POST', body: { track: TRACK, action: 'add', verb: 'shall', statement: 'The chart shall draw within a second.', verify: 'test', from_feedback: 'fb-0000b004' } });
  },
};

/** A spec item from the Spec tab, every field `vt spec add` takes that a person types; the CLI's own refusal shown as it is. */
export const SpecAdd = {
  name: 'Spec · new item, the CLI\'s rules on the page',
  render: render('spec'),
  play: async ({ canvasElement }) => {
    await settled(canvasElement, '[data-testid="vt-req"]', 'the requirements');
    await userEvent.click(canvasElement.querySelector('[data-testid="vt-req-new"]'));
    const statement = await until(() => canvasElement.querySelector('[data-testid="vt-req-form-statement"]'), 'the form');
    await userEvent.type(statement, 'The chart shall load in a second.');
    await userEvent.type(canvasElement.querySelector('[data-testid="vt-req-form-source"]'), 'Zach said so');
    await userEvent.type(canvasElement.querySelector('[data-testid="vt-req-form-feature"]'), 'BB-010');
    // a refusal keeps the form and what was typed
    window.VT.B.actHook = (verb, body) => { fetchLog.push({ url: `act/${verb}`, method: 'POST', body }); return Promise.resolve({ ok: false, status: 400, body: { error: 'a statement is one sentence' } }); };
    await userEvent.click(canvasElement.querySelector('[data-testid="vt-req-form-save"]'));
    await until(() => writes()[0], 'the first write');
    await new Promise((r) => setTimeout(r, 50));
    await expect(canvasElement.querySelector('[data-testid="vt-req-form-statement"]').value).toBe('The chart shall load in a second.');
    acceptAll();
    await userEvent.click(canvasElement.querySelector('[data-testid="vt-req-form-save"]'));
    const sent = await until(() => writes()[1], 'the write');
    await expect(sent.body).toEqual({ track: TRACK, action: 'add', statement: 'The chart shall load in a second.', verb: 'shall', verify: 'test', feature: 'BB-010', sources: ['quote:Zach said so'] });
    await until(() => !canvasElement.querySelector('[data-testid="vt-req-form"]'), 'the form closed');
  },
};

/** Edit, defer, withdraw and marks on an item: one act each; an edit sends only what changed. */
export const SpecVerbs = {
  name: 'Spec · edit, defer, withdraw, mark',
  render: render('spec'),
  play: async ({ canvasElement }) => {
    await settled(canvasElement, '[data-testid="vt-req"]', 'the requirements');
    acceptAll();
    const item = () => canvasElement.querySelector('[data-testid="vt-req-row"][data-id="BB-010.1"]');
    await userEvent.click(item().querySelector('[data-testid="vt-req-edit"]'));
    const statement = await until(() => item().querySelector('[data-testid="vt-req-form-statement"]'), 'the editor');
    await userEvent.type(statement, ' Always.');
    await userEvent.click(item().querySelector('[data-testid="vt-req-form-save"]'));
    const edit = await until(() => writes()[0], 'the edit');
    await expect(Object.keys(edit.body).sort()).toEqual(['action', 'id', 'statement', 'track']);
    await expect(edit.body.statement.endsWith(' Always.')).toBe(true);
    await until(() => item().querySelector('[data-testid="vt-req-defer"]'), 'the row again');
    await userEvent.click(item().querySelector('[data-testid="vt-req-defer"]'));
    const defer = await until(() => writes()[1], 'the defer');
    await expect(defer.body).toEqual({ track: TRACK, action: 'defer', id: 'BB-010.1' });
    await userEvent.click(item().querySelector('[data-testid="vt-req-withdraw"]'));
    const gone = await until(() => writes()[2], 'the withdraw');
    await expect(gone.body).toEqual({ track: TRACK, action: 'withdraw', id: 'BB-010.1' });
    await userEvent.click(item().querySelector('[data-testid="vt-req-mark"]'));
    const marker = await until(() => canvasElement.querySelector('[data-testid="vt-req-marker"]'), 'the marker');
    await userEvent.selectOptions(marker.querySelector('[data-testid="vt-req-mark-conflict"]'), 'BB-010.2');
    await userEvent.click(marker.querySelector('[data-testid="vt-req-mark-conflict-save"]'));
    const mark = await until(() => writes()[3], 'the relation');
    await expect(mark).toEqual({ url: 'act/relation', method: 'POST', body: { track: TRACK, kind: 'conflict', a: 'BB-010.1', b: 'BB-010.2' } });
  },
};

/** A candidate declared on the page, as `vt iteration add`: commits, a title; a verdict stays computed, so the form has none. */
export const DeclareCandidate = {
  name: 'Iterations · declare a candidate',
  render: render('iterations'),
  play: async ({ canvasElement }) => {
    await settled(canvasElement, '[data-testid="vt-it-tab"]', 'the tab');
    acceptAll();
    await userEvent.click(canvasElement.querySelector('[data-testid="vt-it-new"]'));
    const commits = await until(() => canvasElement.querySelector('[data-testid="vt-it-form-commits"]'), 'the form');
    await userEvent.type(commits, 'a1b2c3d, e4f5a6b');
    await userEvent.type(canvasElement.querySelector('[data-testid="vt-it-form-title"]'), 'A lighter chart');
    await expect(canvasElement.querySelector('[data-testid="vt-it-form"]').textContent).not.toContain('Verdict');
    await userEvent.click(canvasElement.querySelector('[data-testid="vt-it-form-save"]'));
    const sent = await until(() => writes()[0], 'the write');
    await expect(sent).toEqual({ url: 'act/iteration', method: 'POST', body: { track: TRACK, action: 'add', commits: ['a1b2c3d, e4f5a6b'], title: 'A lighter chart' } });
    // a declared candidate can be withdrawn; one main counted by itself has no such verb
    const declared = canvasElement.querySelector('[data-testid="vt-it-declared"]');
    await expect(declared).not.toBeNull();
    await expect(canvasElement.querySelectorAll('[data-testid="vt-it-declared-row"]').length).toBe(block().items.filter((x) => x.source === 'record').length);
  },
};

/** A track with no spec item and no iteration: one quiet line where the chart would be (how iterations appear), and
 *  the same on its Iterations tab; its Spec tab says how to start. */
export const NoIterations = {
  name: 'Empty · a track with no spec and no iterations',
  render: render('overview', { track: 't-plain' }),
  play: async ({ canvasElement }) => {
    const none = await settled(canvasElement, '[data-testid="vt-it-none"]', 'the quiet line');
    await expect(none.textContent).toContain('No iterations yet');
    await expect(none.textContent).toContain('vt spec <track> add --shall');
    await expect(canvasElement.querySelector('[data-testid="vt-it-chart"]')).toBeNull();
    await expect(tabIds(canvasElement).slice(0, 4)).toEqual(['overview', 'spec', 'feedback', 'iterations']);
    await userEvent.click(canvasElement.querySelector('[data-testid="vt-track-tab-iterations"]'));
    await until(() => canvasElement.querySelector('[data-testid="vt-it-empty"]'), 'the empty Iterations tab');
    await userEvent.click(canvasElement.querySelector('[data-testid="vt-track-tab-spec"]'));
    const empty = await until(() => canvasElement.querySelector('[data-testid="vt-spec-empty"]'), 'the empty Spec tab');
    await expect(empty.textContent).toContain('vt spec t-plain add --shall');
  },
};

/** 390 px: the tabs and More, the chart, the requirements and the feedback table fit; nothing scrolls the page
 *  sideways, and the chart keeps every point inside its plot. */
export const Phone = {
  name: 'Phone · 390 px',
  ...PHONE,
  render: render('overview'),
  play: async ({ canvasElement }) => {
    const chart = await settled(canvasElement, '[data-testid="vt-it-chart"]', 'the overview chart');
    await expect(window.innerWidth).toBeLessThanOrEqual(400);
    await expect(document.documentElement.scrollWidth).toBeLessThanOrEqual(window.innerWidth);
    await expect(box(chart).right).toBeLessThanOrEqual(window.innerWidth);
    const area = box(chart.querySelector('[data-testid="vt-it-area"]'));
    for (const p of chart.querySelectorAll('[data-testid="vt-it-pt"]')) {
      const b = box(p);
      await expect(b.left).toBeGreaterThanOrEqual(area.left - 8);
      await expect(b.right).toBeLessThanOrEqual(area.right + 8);
    }
    // the axis title and the switch share the top row without spilling onto the plot
    const top = box(chart.querySelector('.it-top')), plot = box(chart.querySelector('.it-plot'));
    await expect(top.bottom).toBeLessThanOrEqual(plot.top + 0.5);
    for (const tab of ['spec', 'feedback', 'iterations']) {
      await userEvent.click(canvasElement.querySelector(`[data-testid="vt-track-tab-${tab}"]`));
      await until(() => pageTab(canvasElement) === tab, tab);
      await new Promise((r) => setTimeout(r, 300));
      await expect(document.documentElement.scrollWidth).toBeLessThanOrEqual(window.innerWidth);
    }
  },
};
