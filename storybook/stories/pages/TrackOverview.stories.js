// PEP 0014: a track's Overview as a landing page. The KPI part is one data-ui <data-dashboard> (the vendored kit, served
// to the story at /vendor as vt serve serves it) arranged by vt state's kpi_layout: the hero large, then the groups and
// sub-groups as rows (name, now, change over 7 d, sparkline, target), Other folded. Each story derives the committed
// synthetic bundle with t-claim's track file as vt state writes it for the case (storybook/fixtures/overview/t-claim.json
// is core/kpi_layout.resolve's own output, held to it by tests/test_overview_datasets.py), mounts the real page and
// MEASURES what was drawn: boxes, their order top to bottom, the act/set body a drag sends. Synthetic data only.
import { expect, userEvent } from 'storybook/test';
import { page, derive, clone, until, HOME } from '../_shared/page.js';
import { PAGE } from '../_shared/layers.js';
import { cleanup } from '../patterns/_tabs.js';
import '@home/vendor/echarts/echarts.common.min.js';
import '@home/dataui.css';
import '@home/dataui.js';
import '@home/overview.css';
import '@home/overview.js';
import FIX from '../../fixtures/overview/t-claim.json';

// the kit and the template, from Storybook's static dirs (.storybook/main.js), as vt serve's /vendor and /static serve them
window.VT_KIT_BASE = new URL('/vendor/data-ui/', location.href).href;
window.VT_OVERVIEW_BASE = new URL('/home-static/track-overview.base', location.href).href;

const TRACK = 't-claim';
const FILE = `tracks/${TRACK}.json`;
const acts = [];
const proposalRow = { record: FIX.proposal.record, key: 'vibe-kpi-layout', value: FIX.proposal.value, by: FIX.proposal.by, ts: FIX.proposal.ts };

/** The synthetic set with t-claim's track file as vt state writes it for the case, and the bundle's capabilities. */
function variant(set, extra, caps) {
  const f = clone(set.get(FILE));
  Object.assign(f, extra || {});
  const files = { [FILE]: f };
  if (caps) files['bundle.json'] = Object.assign(clone(set.bundle), { capabilities: Object.assign({}, set.bundle.capabilities, caps) });
  return derive(set, files, 'kpi_layout as vt state resolves it');
}
/** A story's page: the viewer's Overview choices reset (variant, the V3 split, folds), writes answered 202 and logged. */
const render = (extra, prefs, caps) => (args, ctx) => {
  const VT = window.VT;
  VT.overview.reset();
  Object.assign(VT.overview.prefs, { variant: 'rows', split: 5, folds: {} }, prefs || {});
  try { history.replaceState(null, '', location.pathname + location.search); } catch (e) { /* ok */ }
  const root = page(ctx, (set) => ({ set: variant(set, extra, caps), route: { name: 'track', id: TRACK, query: {} } }));
  acts.length = 0;
  // the page asks for a fresh bundle after a decision (track.js propdecide); a story's bundle is fixed
  if (typeof VT.refresh !== 'function') VT.refresh = () => Promise.resolve(false);
  // WHY after page(): lib/home.js installs a refusing hook per mount; this story's page sees its writes accepted
  VT.B.actHook = (verb, body) => { acts.push({ verb, body: clone(body) }); return Promise.resolve({ ok: true, status: 202, body: { ok: true } }); };
  return root;
};
const host = () => document.querySelector('[data-testid="vt-ov-host"]:not([hidden])');
/** The dashboard once it has drawn THIS story's track file: the page keeps the last KPI document (and the kept
 *  dashboard) on screen while a new track file is assembled, so a story waits for its own, then for its rows. */
async function landing(what = 'the rows') {
  const VT = window.VT;
  await until(() => { const e = VT.kpi.load(TRACK); return e.data && !e.inflight && e.of === VT.B.track(TRACK).data; }, 'this story\'s KPI document', 15000);
  VT.render();
  await until(() => { const d = VT.overview.drawn(TRACK); return d && d.file === VT.B.track(TRACK).data && d.variant === VT.overview.prefs.variant; }, 'the dashboard drawn for this story', 15000);
  return until(() => { const h = host(); return h && h.querySelector('[data-testid="vt-kg-row"]') ? h : null; }, what, 15000);
}
const box = (el) => el.getBoundingClientRect();
const rowsIn = (h) => [...h.querySelectorAll('[data-testid="vt-kg-row"], [data-testid="vt-kg-head"], [data-testid="vt-kg-subhead"]')]
  .filter((el) => box(el).height > 0).sort((a, b) => box(a).top - box(b).top);
const label = (el) => (el.dataset.kpi || (el.querySelector('.vt-kg-gt, .vt-kg-st') || {}).textContent || '').trim();
const visible = (el) => !!el && box(el).height > 0 && (!el.checkVisibility || el.checkVisibility());
/** Resolves once the page has not re-rendered for `ms` (TrackParent's rule): the page redraws whole when a file arrives
 *  (the README), and a button found before such a redraw is clicked detached, so nothing happens. */
const quiet = (root, ms = 300, cap = 5000) => new Promise((resolve) => {
  let last = performance.now();
  const seen = new MutationObserver(() => { last = performance.now(); });
  seen.observe(root, { childList: true, subtree: true });
  const t0 = performance.now();
  const tick = () => { const now = performance.now(); if (now - last >= ms || now - t0 > cap) { seen.disconnect(); resolve(); } else setTimeout(tick, 50); };
  setTimeout(tick, 50);
});
/** A real click on what `find` returns once the page is quiet. */
async function press(root, find) { await quiet(root); await userEvent.click(find()); }
/** An HTML drag from one row to another (dragstart, dragover, drop, dragend), at the target's top or bottom edge. */
function drag(src, dst, where) {
  const dt = new DataTransfer();
  const r = box(dst), s = box(src);
  const at = { clientX: r.left + 60, clientY: where === 'before' ? r.top + 3 : where === 'after' ? r.bottom - 3 : r.top + r.height / 2 };
  src.dispatchEvent(new DragEvent('dragstart', { bubbles: true, cancelable: true, dataTransfer: dt, clientX: s.left + 6, clientY: s.top + 6 }));
  dst.dispatchEvent(new DragEvent('dragover', { bubbles: true, cancelable: true, dataTransfer: dt, ...at }));
  dst.dispatchEvent(new DragEvent('drop', { bubbles: true, cancelable: true, dataTransfer: dt, ...at }));
  src.dispatchEvent(new DragEvent('dragend', { bubbles: true, dataTransfer: dt }));
}

export default {
  title: 'Pages/Track · Overview landing',
  tags: ['autodocs'],
  parameters: { ...PAGE.parameters, ...HOME, data: 'synthetic', docs: { ...HOME.docs, description: { component: 'PEP 0014: the Overview as a landing page. The hero (the README\'s lead, vt state\'s word and three answers), then one data-ui dashboard arranged by vt state\'s kpi_layout: the first KPI large, the groups and sub-groups as rows that fold, a KPI no producer writes as "not measured yet", the rest in a folded Other; then the README. Rows drag to another place (or move by their ⋯ menu), which writes the note\'s vibe-kpi-layout through act/set ("Saving…" in the header); an agent\'s layout is set on the note as a person\'s is (PEP 0011 §16), so an older bundle\'s proposal is never drawn or offered. Nothing moves while a push lands (measured: the Still stories). Three variants behind the bottom-right Prototype drop-down.' } } },
  beforeEach: () => { const undo = cleanup(); return () => { undo(); if (window.VT && window.VT.keep) window.VT.keep.hideAll(); }; },
};

// ------------------------------------------------------------------ the layout: vt state's order, its hero, a placeholder, Other
/** The note's order top to bottom, the hero its first KPI (success_rate, not the headline sppm), a KPI no producer
 *  writes as "not measured yet" (never a number), the unlisted compute_p95_s folded in Other; the page's sections in the
 *  landing's order. */
export const TheNotesOrder = {
  name: 'Layout · the note\'s order, its hero, a placeholder, Other folded',
  render: render({ kpi_layout: FIX.kpi_layout }),
  play: async ({ canvasElement }) => {
    const h = await landing();
    const order = rowsIn(h).map(label);
    await expect(order).toEqual(['Throughput', 'success_rate', 'sppm', 'picks_per_hour', 'Speed', 'Compute', 'compute_mean_s', 'Other']);
    const hero = await until(() => h.querySelector('[data-testid="vt-ov-hero-kpi"]'), 'the hero');
    await expect([...h.querySelectorAll('[data-testid="vt-ov-hero-kpi"]')].map((b) => b.dataset.heroKpi)).toEqual(['success_rate']);
    // the hero sits above the first group, large: wider than half the dashboard
    await expect(box(hero).bottom).toBeLessThanOrEqual(box(h.querySelector('[data-testid="vt-kg-head"]')).top);
    await expect(box(hero).width).toBeGreaterThan(box(h).width / 2);
    const missing = h.querySelector('[data-kpi="picks_per_hour"]');
    await expect(missing.querySelector('[data-testid="vt-kg-missing"]').textContent).toBe('not measured yet');
    await expect(missing.textContent).not.toMatch(/\b0\b/);
    await expect(missing.textContent).toContain('Picks per hour');
    // Other: folded, its KPI counted and not drawn
    const other = h.querySelector('[data-testid="vt-kg-group"][data-group="other"]');
    await expect(other.dataset.open).toBe('false');
    await expect(other.querySelector('.vt-kg-gc').textContent).toBe('1 KPI');
    await expect(visible(other.querySelector('[data-kpi="compute_p95_s"]'))).toBe(false);
    // the landing's order: hero, KPIs, README
    const sections = [...canvasElement.querySelectorAll('.pg-body [data-section]')].map((s) => s.dataset.section);
    await expect(sections.slice(0, 3)).toEqual(['hero', 'kpis', 'readme']);
    await expect(canvasElement.querySelector('[data-testid="vt-ov-kpis"]').dataset.source).toBe('note');
  },
};

/** Each row: the name, vt state's number with its unit, the 7-day change toned by the KPI's own direction, a sparkline,
 *  the target; the number column lines up down the group (each value's right edge within 1 px). */
export const Rows = {
  name: 'Rows · name, now, change over 7 d, sparkline, target, aligned',
  render: render({ kpi_layout: FIX.kpi_layout }),
  play: async () => {
    const h = await landing();
    const VT = window.VT;
    const by = Object.fromEntries(VT.B.track(TRACK).data.kpis.map((k) => [k.id, k]));
    const measured = ['success_rate', 'sppm', 'compute_mean_s'].map((id) => h.querySelector(`[data-kpi="${id}"]`));
    const rights = measured.map((r) => box(r.querySelector('.vt-kg-val')).right);
    for (const x of rights) await expect(Math.abs(x - rights[0])).toBeLessThanOrEqual(1);
    for (const r of measured) {
      const k = by[r.dataset.kpi];
      const chg = r.querySelector('.vt-kg-chg');
      if (typeof k.change === 'number' && k.change !== 0) {
        const good = (k.change > 0) === (k.direction !== 'lower');
        await expect(chg.dataset.tone).toBe(good ? 'good' : 'bad');
        await expect(chg.textContent).toMatch(/· 7 d$/);
      }
      const spark = r.querySelector('data-sparkline svg');
      if (spark) await expect(box(spark).width).toBeGreaterThan(40);
    }
    // the number is vt state's latest, 3 significant figures (the percent KPI in percent)
    await expect(h.querySelector('[data-kpi="sppm"] .vt-kg-val').textContent).toContain(String(Number(by.sppm.latest.value.toPrecision(3))));
    await expect(h.querySelector('[data-kpi="success_rate"] .vt-kg-val').textContent).toContain('%');
  },
};

/** A drag: compute_mean_s dropped above success_rate lands first in Throughput at once (marked "Saving…"), becomes the
 *  hero, and the page sends the note's vibe-kpi-layout as a person's edit (act/set) with exactly that order. A second
 *  drag waits for the first to land (one save in flight). Then a header folds, and stays folded after a re-render. */
export const DragReorder = {
  name: 'Drag · a row to another place saves the layout',
  render: render({ kpi_layout: FIX.kpi_layout }),
  play: async ({ canvasElement }) => {
    const VT = window.VT;
    let h = await landing();
    const src = h.querySelector('[data-kpi="compute_mean_s"]');
    await expect(src.getAttribute('draggable')).toBe('true');
    drag(src, h.querySelector('[data-kpi="success_rate"]'), 'before');
    h = await until(() => { const x = host(); const rows = x && rowsIn(x).map(label); return rows && rows[1] === 'compute_mean_s' ? x : null; }, 'the new order drawn');
    await expect(rowsIn(h).map(label)).toEqual(['Throughput', 'compute_mean_s', 'success_rate', 'sppm', 'picks_per_hour', 'Speed', 'Compute', 'Other']);
    await expect(canvasElement.querySelector('[data-testid="vt-ov-state"]').dataset.state).toBe('saving');
    await until(() => [...h.querySelectorAll('[data-testid="vt-ov-hero-kpi"]')].map((b) => b.dataset.heroKpi).join() === 'compute_mean_s', 'the new hero');
    const sent = await until(() => acts.find((a) => a.verb === 'set'), 'the act/set');
    await expect(sent.body.key).toBe('vibe-kpi-layout');
    await expect(sent.body.track).toBe(TRACK);
    await expect(sent.body.base).toMatch(/^[0-9a-f]{64}$/);
    await expect(sent.body.value).toEqual({ groups: [
      { title: 'Throughput', note: 'what the bench is for', kpis: ['compute_mean_s', 'success_rate', 'sppm', { id: 'picks_per_hour', title: 'Picks per hour', note: 'ideally high' }] },
      { title: 'Speed', groups: [{ title: 'Compute' }] }] });
    // a second change before the bundle carries the first: drawn, never sent behind it
    VT.overview.move(TRACK, h.querySelector('[data-kpi="sppm"]').dataset.row, { into: h.querySelector('[data-testid="vt-kg-subhead"]').dataset.row });
    await until(() => { const x = host(); return x && x.querySelector('[data-testid="vt-kg-subgroup"] [data-kpi="sppm"]'); }, 'the second order drawn');
    await expect(acts.filter((a) => a.verb === 'set').length).toBe(1);
    // fold: the group's rows lose their box; a re-render keeps it folded
    h = host();
    await userEvent.click(h.querySelector('[data-testid="vt-kg-group"][data-group="throughput"] [data-testid="vt-kg-head"]'));
    await expect(visible(h.querySelector('[data-kpi="success_rate"]'))).toBe(false);
    VT.render();
    await expect(visible(host().querySelector('[data-kpi="success_rate"]'))).toBe(false);
    await expect(host().querySelector('[data-testid="vt-kg-group"][data-group="throughput"]').dataset.open).toBe('false');
  },
};

/** The note's layout with two sub-groups under Speed: Compute (compute_mean_s) and Quality (sppm, taken out of Throughput). */
const twoSubGroups = () => {
  const layout = clone(FIX.kpi_layout);
  const sppm = layout.groups[0].kpis.splice(layout.groups[0].kpis.findIndex((k) => k.id === 'sppm'), 1);
  layout.groups[1].groups.push({ key: 'speed/quality', title: 'Quality', note: null, kpis: sppm });
  return layout;
};
const subhead = (h, key) => h.querySelector(`[data-testid="vt-kg-subhead"][data-sub="${key}"]`);

/** Zach (2026-10-29): "nested under the sub headers such that I can expand and collapse the different KPIs". A
 *  sub-group header folds on its own, as a group's does: chevron, button, aria-expanded, its KPIs in a body that hides
 *  while its sibling sub-group and its group stay open; click, Enter and Space toggle; the choice is the viewer's
 *  (P.folds under track:sub-group key) and survives a re-render, which is what a live push does. */
export const SubGroupFold = {
  name: 'Fold · a sub-group header folds its own KPIs, kept across a re-render',
  render: render({ kpi_layout: twoSubGroups() }),
  play: async () => {
    const VT = window.VT;
    let h = await landing();
    await expect(rowsIn(h).map(label)).toEqual(['Throughput', 'success_rate', 'picks_per_hour', 'Speed', 'Compute', 'compute_mean_s', 'Quality', 'sppm', 'Other']);
    const compute = subhead(h, 'speed/compute'), quality = subhead(h, 'speed/quality');
    for (const head of [compute, quality]) {
      await expect(head.getAttribute('role')).toBe('button');
      await expect(head.getAttribute('tabindex')).toBe('0');
      await expect(head.getAttribute('aria-expanded')).toBe('true');
      await expect(visible(head.querySelector('.vt-kg-chev'))).toBe(true);
    }
    await expect(compute.querySelector('.vt-kg-gc').textContent).toBe('1');
    // nested: the sub-group's header sits to the right of its group's
    await expect(box(compute).left).toBeGreaterThan(box(h.querySelector('[data-testid="vt-kg-group"][data-group="speed"] [data-testid="vt-kg-head"]')).left);
    // a click folds Compute alone: its KPI loses its box, Quality's and the group's stay
    await userEvent.click(compute);
    await expect(compute.getAttribute('aria-expanded')).toBe('false');
    await expect(visible(h.querySelector('[data-kpi="compute_mean_s"]'))).toBe(false);
    await expect(visible(h.querySelector('[data-kpi="sppm"]'))).toBe(true);
    await expect(quality.getAttribute('aria-expanded')).toBe('true');
    await expect(h.querySelector('[data-testid="vt-kg-group"][data-group="speed"] [data-testid="vt-kg-head"]').getAttribute('aria-expanded')).toBe('true');
    await expect(compute.querySelector('.vt-kg-gc').textContent).toBe('1');           // still counted
    await expect(VT.overview.prefs.folds[`${TRACK}:speed/compute`]).toBe(true);
    // a re-render (a live push) keeps it
    VT.render();
    h = await landing();
    await expect(subhead(h, 'speed/compute').getAttribute('aria-expanded')).toBe('false');
    await expect(visible(h.querySelector('[data-kpi="compute_mean_s"]'))).toBe(false);
    await expect(visible(h.querySelector('[data-kpi="sppm"]'))).toBe(true);
    // the keyboard: Enter folds Quality, Space opens it again
    const q = subhead(h, 'speed/quality');
    q.focus();
    await userEvent.keyboard('{Enter}');
    await expect(visible(h.querySelector('[data-kpi="sppm"]'))).toBe(false);
    await userEvent.keyboard(' ');
    await expect(visible(h.querySelector('[data-kpi="sppm"]'))).toBe(true);
    // a second click opens Compute
    await userEvent.click(subhead(h, 'speed/compute'));
    await expect(visible(h.querySelector('[data-kpi="compute_mean_s"]'))).toBe(true);
    // Other stays the folded one
    await expect(h.querySelector('[data-testid="vt-kg-group"][data-group="other"]').dataset.open).toBe('false');
    await expect(acts.length).toBe(0);                    // folding is a viewer's choice, not an edit of the layout
  },
};

/** Editing still works around a folded sub-group: a KPI dragged onto its header lands in it (hidden), nothing throws. */
export const SubGroupFoldDrag = {
  name: 'Fold · dragging onto a folded sub-group header still moves the row',
  render: render({ kpi_layout: twoSubGroups() }),
  play: async () => {
    const VT = window.VT;
    let h = await landing();
    await userEvent.click(subhead(h, 'speed/compute'));
    await expect(visible(h.querySelector('[data-kpi="compute_mean_s"]'))).toBe(false);
    drag(h.querySelector('[data-kpi="success_rate"]'), subhead(h, 'speed/compute'), 'into');
    h = await until(() => { const x = host(); return x && x.querySelector('[data-testid="vt-kg-subgroup"][data-subgroup="speed/compute"] [data-kpi="success_rate"]'); }, 'the row in the sub-group') && host();
    await expect(visible(h.querySelector('[data-kpi="success_rate"]'))).toBe(false);          // folded: not drawn
    await expect(subhead(h, 'speed/compute').getAttribute('aria-expanded')).toBe('false');
    await expect(subhead(h, 'speed/compute').querySelector('.vt-kg-gc').textContent).toBe('2');
    await until(() => acts.find((a) => a.verb === 'set'), 'the act/set');
    await expect(VT.overview.prefs.folds[`${TRACK}:speed/compute`]).toBe(true);
  },
};

/** V2: a sub-group's cards fold under its header too. */
export const SubGroupFoldCards = {
  name: 'Fold · V2 cards: a sub-group header folds its cards',
  render: render({ kpi_layout: twoSubGroups() }, { variant: 'cards' }),
  play: async () => {
    const h = await landing('the cards');
    await until(() => h.querySelectorAll('data-kpi').length >= 4, 'the cards');
    const compute = subhead(h, 'speed/compute');
    await expect(compute.getAttribute('aria-expanded')).toBe('true');
    await userEvent.click(compute);
    await expect(visible(h.querySelector('[data-kpi="compute_mean_s"]'))).toBe(false);
    await expect(visible(h.querySelector('[data-kpi="sppm"]'))).toBe(true);
    window.VT.render();
    const again = await landing('the cards again');
    await expect(visible(again.querySelector('[data-kpi="compute_mean_s"]'))).toBe(false);
    await expect(subhead(again, 'speed/compute').getAttribute('aria-expanded')).toBe('false');
  },
};

/** The ⋯ menu is the keyboard and touch path: "Leave the layout" sends sppm to Other (it is no longer in the value). */
export const MenuMove = {
  name: 'Menu · a row leaves the layout for Other',
  render: render({ kpi_layout: FIX.kpi_layout }),
  play: async () => {
    const h = await landing();
    await userEvent.click(h.querySelector('[data-kpi="sppm"] .vt-kg-menu'));
    const menu = await until(() => h.querySelector('[data-testid="vt-kg-menu"]'), 'the menu');
    await userEvent.click([...menu.querySelectorAll('button')].find((b) => /Leave the layout/.test(b.textContent)));
    const sent = await until(() => acts.find((a) => a.verb === 'set'), 'the act/set');
    await expect(JSON.stringify(sent.body.value)).not.toContain('sppm');
    const now = await until(() => { const x = host(); return x && x.querySelector('[data-testid="vt-kg-group"][data-group="other"] .vt-kg-gc').textContent === '2 KPIs' ? x : null; }, 'Other counting it');
    await expect(rowsIn(now).map(label).slice(0, 4)).toEqual(['Throughput', 'success_rate', 'picks_per_hour', 'Speed']);
  },
};

/** No vibe-kpi-layout: the classic head's order (the headline sppm the hero, then its drivers), in one group. */
export const DefaultArrangement = {
  name: 'Default · no layout: the classic head\'s order',
  render: render(null),
  play: async ({ canvasElement }) => {
    const h = await landing();
    await expect(rowsIn(h).map(label)).toEqual(['KPIs', 'sppm', 'success_rate', 'compute_mean_s', 'compute_p95_s']);
    await until(() => h.querySelector('[data-testid="vt-ov-hero-kpi"]'), 'the hero');
    await expect([...h.querySelectorAll('[data-testid="vt-ov-hero-kpi"]')].map((b) => b.dataset.heroKpi)).toEqual(['sppm']);
    await expect(canvasElement.querySelector('[data-testid="vt-ov-kpis"]').dataset.source).toBe('default');
  },
};

/** V2: a panel per group, its KPIs as data-ui <data-kpi> cards (the placeholder a card too, "not measured yet"). */
export const VariantCards = {
  name: 'Variant V2 · cards by group',
  render: render({ kpi_layout: FIX.kpi_layout }, { variant: 'cards' }),
  play: async () => {
    const h = await landing('the cards');
    await until(() => h.querySelectorAll('data-kpi').length >= 5, 'the cards');
    const views = [...h.querySelectorAll('data-views')];
    await expect(views.length).toBe(4);                        // the hero, Throughput, Speed, Other
    const throughput = h.querySelector('[data-testid="vt-kg-group"][data-group="throughput"]');
    await expect([...throughput.querySelectorAll('[data-testid="vt-kg-row"]')].map((c) => c.dataset.kpi)).toEqual(['success_rate', 'sppm', 'picks_per_hour']);
    await expect(throughput.querySelector('[data-kpi="picks_per_hour"] data-kpi').textContent).toMatch(/not measured yet/);
    const sel = document.querySelector('[data-testid="vt-overview-variant-select"]');
    await expect(sel.value).toBe('cards');
    await expect(visible(document.querySelector('[data-testid="vt-overview-variant"]'))).toBe(true);
  },
};

/** V3: the hero left and the rows right, side by side (one top, no overlap); the boundary is a separator that ←/→ move
 *  one grid column at a time, remembered for this viewer. */
export const VariantSplit = {
  name: 'Variant V3 · headline left, rows right, the boundary dragged',
  render: render({ kpi_layout: FIX.kpi_layout }, { variant: 'split', split: 5 }),
  play: async () => {
    const h = await landing();
    await until(() => h.querySelector('[data-testid="vt-ov-hero-kpi"]'), 'the hero');
    const [left, right] = [...h.querySelectorAll('data-views')];
    await expect(Math.abs(box(left).top - box(right).top)).toBeLessThanOrEqual(2);
    await expect(box(left).right).toBeLessThanOrEqual(box(right).left);
    const w0 = box(left).width;
    const handle = await until(() => h.querySelector('[data-testid="vt-ov-split"]'), 'the boundary');
    await expect(handle.getAttribute('role')).toBe('separator');
    handle.focus();
    await userEvent.keyboard('{ArrowRight}');
    await until(() => window.VT.overview.prefs.split === 6, 'the split remembered');
    const wider = await until(() => { const v = host() && host().querySelector('data-views'); return v && box(v).width > w0 + 20 ? v : null; }, 'the hero one column wider');
    await expect(box(wider).width).toBeGreaterThan(w0 + 20);
  },
};

/** No `edit` in the bundle (a share, an export): no handle, no menu, nothing draggable, no "New group". */
export const ReadOnly = {
  name: 'Read-only · no edit capability: the controls are absent',
  render: render({ kpi_layout: FIX.kpi_layout }, null, { edit: false }),
  play: async () => {
    const h = await landing();
    await expect(h.querySelectorAll('[draggable="true"]').length).toBe(0);
    await expect(h.querySelectorAll('.vt-kg-menu, .vt-kg-handle, [data-testid="vt-kg-addgroup"]').length).toBe(0);
  },
};

// ------------------------------------------------------------------ still while read (Zach, 2026-10-29)
// Zach: "I don't like this proposed this appearing here and pushing down everything and it doesn't even work.." and
// "I don't like how the dashboard kinda like random shifts and moves.. its strange...". Each story below MEASURES the
// page while vt serve's pushes land: the browser's own layout-shift entries, and per frame how far each landmark moved.

/** The layout-shift entries (none from input) and, per frame, how far any of `marks()` moved from where it was, while
 *  `act` runs and `settle` ms after. WHY per frame by selector as well as the API: the page redraws #vt-home from
 *  strings, and a node made anew is never a layout-shift source (the API follows nodes), while the reader still sees
 *  the same heading jump. */
async function stillWhile(marks, act, settle = 400) {
  const shifts = [];
  const po = new PerformanceObserver((list) => { for (const e of list.getEntries()) if (!e.hadRecentInput) shifts.push(e); });
  po.observe({ type: 'layout-shift' });
  const first = marks().map((el) => (el && box(el).height > 0 ? box(el).top : null));
  let moved = 0, running = true, frames = 0, worst = '';
  const frame = () => {
    if (!running) return;
    frames++;
    marks().forEach((el, i) => {
      if (!el || first[i] == null || box(el).height <= 0) return;
      const d = Math.abs(box(el).top - first[i]);
      if (d > moved) { moved = d; worst = `${MARKS[i]} ${Math.round(first[i])} -> ${Math.round(box(el).top)} (frame ${frames})`; }
    });
    requestAnimationFrame(frame);
  };
  requestAnimationFrame(frame);
  try { await act(); await new Promise((r) => setTimeout(r, settle)); } finally { running = false; }
  await new Promise((r) => requestAnimationFrame(() => setTimeout(r, 0)));
  po.disconnect();
  return { cls: shifts.reduce((a, e) => a + e.value, 0), shifts: shifts.length, moved, frames, worst,
    sources: shifts.flatMap((e) => (e.sources || []).map((s) => `${s.node && s.node.className ? String(s.node.className).slice(0, 40) : s.node && s.node.nodeName} ${Math.round(s.previousRect.top)}->${Math.round(s.currentRect.top)}`)).join('; ') };
}
/** Nothing moved (within half a pixel) and no layout shift; on a failure, says what moved and the shifts' sources. */
const expectStill = (still) => expect({ moved: still.moved <= 0.5 ? 0 : still.worst, cls: still.cls, sources: still.cls ? still.sources : '' })
  .toEqual({ moved: 0, cls: 0, sources: '' });
/** What a reader of the Overview keeps an eye on: the KPIs header, the dashboard, its rows, the foot, the README. */
const MARKS = ['[data-testid="vt-ov-head"]', '[data-testid="vt-ov-slot"]', '.vt-keep:not([hidden]) [data-testid="vt-ov-wrap"]',
  '.vt-keep:not([hidden]) [data-testid="vt-kg-row"][data-kpi="success_rate"]', '.vt-keep:not([hidden]) [data-testid="vt-kg-row"][data-kpi="compute_mean_s"]',
  '[data-testid="vt-ov-foot"]', '[data-section="readme"]'];
const marks = () => MARKS.map((s) => document.querySelector(s));
/** A push as vt serve's stream brings one: a new t-claim track file (B.track's revalidation hands the page a new object),
 *  the page redrawn, the KPI document rebuilt from it and drawn again; resolves once the dashboard drew that file. */
async function push(file) {
  const VT = window.VT;
  VT.B.provideTrack(TRACK, file);
  VT.render();
  await until(() => { const e = VT.kpi.load(TRACK); return e.data && !e.inflight && e.of === file; }, 'the KPI document of the pushed file', 15000);
  VT.render();
  await until(() => { const d = VT.overview.drawn(TRACK); return d && d.file === file; }, 'the dashboard drawn from the pushed file', 15000);
}
const older = [{ record: FIX.proposal.record, by: FIX.proposal.by, ts: FIX.proposal.ts, layout: FIX.proposal.layout }];

/** An older vt state (Stable's, ticking the owner bundle beside Preview's) still lists an agent's layout as a proposal.
 *  This page's own vt serve refuses act/accept and act/reject for it (404 "no record … to decide"; PEP 0011 §16: an
 *  agent's layout is set on the note directly), so it is never drawn or offered: no banner, no Preview, Accept or Reject,
 *  the reason the title of the foot's "Arranged by…". MEASURED: the dashboard starts right under the header, and the
 *  bundle swapping between a pass that lists the proposal and one that does not moves nothing (CLS 0, 0 px). */
export const OlderProposal = {
  name: 'Older bundle\'s layout proposal · not drawn or offered, the reason in a title; the dashboard does not move',
  render: render({ kpi_layout: FIX.kpi_layout, kpi_layout_proposals: older,
    destination: { goal: 'Hold the success floor', due: null, conditions: [], proposals: [proposalRow] } }),
  play: async ({ canvasElement }) => {
    const VT = window.VT;
    await landing();
    await quiet(canvasElement);
    const kpis = canvasElement.querySelector('[data-section="kpis"]');
    await expect(kpis.querySelectorAll('[data-testid^="vt-ov-proposal"], .pg-proposal, [data-act="propdecide"], [data-act="ovpreview"]').length).toBe(0);
    await expect([...canvasElement.querySelectorAll('.pg-body button')].map((b) => b.textContent.trim()).filter((s) => /^(Preview|Previewing|Accept|Reject)$/.test(s))).toEqual([]);
    await expect(canvasElement.querySelectorAll('[data-testid="vt-destination"] [data-testid="vt-proposal"]').length).toBe(0);
    // nothing between the header and the dashboard
    const gap = () => box(canvasElement.querySelector('[data-testid="vt-ov-slot"]')).top - box(canvasElement.querySelector('[data-testid="vt-ov-head"]')).bottom;
    const g0 = gap();
    await expect(g0).toBeLessThan(12);
    // the reason, one hover away: who, when, its size, why there is nothing to accept, that the note's layout differs
    const how = canvasElement.querySelector('[data-testid="vt-ov-how"]');
    await expect(how.dataset.older).toBe('1');
    await expect(how.title).toMatch(/^Not drawn: a KPI layout claude-code · claude-opus-5-5 set .+ \(1 group, 4 KPIs\), which an older vt state lists as a proposal\./);
    await expect(how.title).toMatch(/Nothing waits for an accept: an agent's layout is set on the note directly \(PEP 0011 §16\)/);
    await expect(how.title).toMatch(/the note's own layout, drawn here, is a different one\.$/);
    await expect(rowsIn(host()).map(label)[0]).toBe('Throughput');          // the note's layout is what is drawn
    // Preview's pass (no proposal), then Stable's again (the proposal): nothing moves
    const file = VT.B.track(TRACK).data;
    const without = clone(file);
    delete without.kpi_layout_proposals;
    const still = await stillWhile(marks, async () => { await push(without); await push(clone(file)); await push(without); });
    await expect(still.frames).toBeGreaterThan(3);
    await expectStill(still);
    await expect(gap()).toBe(g0);
    await expect(acts.length).toBe(0);
  },
};

/** A drag's "Saving the new order…" sits in the KPIs header, which stays one line: the dashboard does not move when the
 *  status comes (the drag) nor when it goes (the bundle carrying the new order, seconds later: no input then, so a
 *  shift there was a layout shift the reader saw). MEASURED: the header's height and the dashboard's top, then CLS 0
 *  and 0 px while the bundle lands. */
export const SavingInHeader = {
  name: 'Saving · the new order\'s status sits in the header; the dashboard does not move when it comes or goes',
  render: render({ kpi_layout: FIX.kpi_layout }),
  play: async ({ canvasElement }) => {
    const VT = window.VT;
    const h = await landing();
    await quiet(canvasElement);
    const head = () => canvasElement.querySelector('[data-testid="vt-ov-head"]');
    const slotTop = () => box(canvasElement.querySelector('[data-testid="vt-ov-slot"]')).top;
    const h0 = box(head()).height, s0 = slotTop();
    drag(h.querySelector('[data-kpi="compute_mean_s"]'), h.querySelector('[data-kpi="success_rate"]'), 'before');
    const state = await until(() => canvasElement.querySelector('[data-testid="vt-ov-state"]'), 'the saving status');
    await expect(state.dataset.state).toBe('saving');
    await expect(head().contains(state)).toBe(true);
    await expect(state.textContent).toBe('Saving the new order…');
    await expect(box(head()).height).toBe(h0);
    await expect(slotTop()).toBe(s0);
    // the act/set answered; the bundle then carries the order (the note's layout is the new one): the status goes
    const p = await until(() => { const x = VT.overview.pending(TRACK); return x && x.sentSig ? x : null; }, 'the save sent');
    const landed = clone(VT.B.track(TRACK).data);
    landed.kpi_layout = clone(p.layout);
    const still = await stillWhile(marks, () => push(landed));
    await until(() => !canvasElement.querySelector('[data-testid="vt-ov-state"]'), 'the status gone');
    await expect(VT.overview.pending(TRACK)).toBe(null);
    await expectStill(still);
    await expect(box(head()).height).toBe(h0);
    await expect(slotTop()).toBe(s0);
    await expect(rowsIn(host()).map(label).slice(0, 3)).toEqual(['Throughput', 'compute_mean_s', 'success_rate']);
  },
};

/** Live push (PEP 0017) redraws in place: the same file again (a pass that changed nothing the dashboard draws), a new
 *  reading, a KPI with no reading yet: each is fed to the same panels (each <data-views>'s `data`), never a reload of
 *  the dashboard (whose load() empties every panel for a frame or more: on ClaudeParty the dashboard was 190 px for
 *  those frames instead of 3,745 and the page under it jumped twice per push); a row keeps its height with or without
 *  a reading, its age or "today so far" (the line under the number is there, blank, without). MEASURED: the same panel elements, no load, the new value drawn,
 *  CLS 0 and 0 px. */
export const LiveRedrawStill = {
  name: 'Live · a push redraws in place: the same panels, the new value, nothing moves (CLS 0)',
  render: render({ kpi_layout: FIX.kpi_layout }),
  play: async () => {
    const VT = window.VT;
    const h = await landing();
    await quiet(document.querySelector('#vt-home'));
    const panels = [...h.querySelectorAll('data-views')];
    await expect(panels.length).toBe(2);                                   // the hero and the rows
    const loads = VT.overview.drawn(TRACK).loads;
    const file = VT.B.track(TRACK).data;
    const reading = clone(file);
    const sppm = reading.kpis.find((k) => k.id === 'sppm');
    // a new reading that is today's running value ("today so far": a line under the number the other passes leave blank)
    sppm.latest = Object.assign({}, sppm.latest, { value: sppm.latest.value + 3, partial: true, as_of: sppm.latest.t });
    const none = clone(file);
    Object.assign(none.kpis.find((k) => k.id === 'sppm'), { latest: null, fresh: null, change: null });
    const row = () => host().querySelector('[data-testid="vt-kg-row"][data-kpi="sppm"]');
    const rowH = box(row()).height;
    const how = [];
    const still = await stillWhile(marks, async () => {
      await push(clone(file)); how.push(VT.overview.drawn(TRACK).how);
      await push(reading); how.push(VT.overview.drawn(TRACK).how);
      await until(() => row().querySelector('.vt-kg-val').textContent.includes(String(Number(sppm.latest.value.toPrecision(3)))), 'the new reading drawn');
      await expect(row().querySelector('[data-testid="vt-kg-partial"]').textContent).toMatch(/^today so far/);
      await expect(box(row()).height).toBe(rowH);
      await push(none); how.push(VT.overview.drawn(TRACK).how);
      await until(() => !row().querySelector('[data-testid="vt-ago"]'), 'sppm with no reading yet');
      await expect(box(row()).height).toBe(rowH);
      await push(reading); how.push(VT.overview.drawn(TRACK).how);
    });
    await expect(how.filter((x) => x === 'load')).toEqual([]);              // fed in place, never loaded again
    await expect(VT.overview.drawn(TRACK).loads).toBe(loads);               // never loaded again
    const now = [...host().querySelectorAll('data-views')];
    await expect(now.length).toBe(panels.length);
    for (let i = 0; i < now.length; i++) await expect(now[i] === panels[i]).toBe(true);   // the same panel elements
    await expect(box(row()).height).toBe(rowH);
    await expect(still.frames).toBeGreaterThan(5);
    await expectStill(still);
  },
};

/** A new arrangement (here V2, a panel of cards per group, and back) is the one change that loads the dashboard again:
 *  data-ui's load() empties every panel and draws it a frame or more later. The slot is held at its height until every
 *  panel has drawn (VT.keep.hold), so the page under the dashboard never jumps up for those frames and back: MEASURED
 *  per frame, the slot is never shorter than both its height before and its height after. */
export const ReloadHeld = {
  name: 'Arrangement · a new arrangement reloads the dashboard, its slot held: never shorter than before or after',
  render: render({ kpi_layout: FIX.kpi_layout }),
  play: async () => {
    const VT = window.VT;
    await landing();
    await quiet(document.querySelector('#vt-home'));
    const slot = () => document.querySelector('[data-testid="vt-ov-slot"]');
    for (const variant of ['cards', 'rows']) {
      const before = box(slot()).height;
      const loads = VT.overview.drawn(TRACK).loads;
      let low = Infinity, running = true;
      const frame = () => { if (!running) return; const s = slot(); if (s) low = Math.min(low, box(s).height); requestAnimationFrame(frame); };
      requestAnimationFrame(frame);
      VT.overview.setVariant(variant);
      await until(() => { const d = VT.overview.drawn(TRACK); return d && d.variant === variant && d.loads === loads + 1; }, `the ${variant} arrangement loaded`);
      await until(() => host() && host().querySelector('[data-testid="vt-kg-row"]'), `the ${variant} rows`);
      await new Promise((r) => setTimeout(r, 400));
      running = false;
      const after = box(slot()).height;
      // on a failure the numbers say it: the lowest slot height seen in any frame, and the heights before and after
      await expect({ variant, held: low >= Math.min(before, after) - 0.5, low: Math.round(low), before: Math.round(before), after: Math.round(after) })
        .toMatchObject({ variant, held: true });
    }
  },
};

// ------------------------------------------------------------------ still while read, on the whole track page (vibetracks.1)
/** state.json with t-claim's state line and its Moving answer worded anew, as a pass writes them (an agent starting,
 *  a producer writing): the words change length, nothing else does. */
function stateWith(s0, why, moving) {
  const s = clone(s0);
  const t = s.tracks.find((x) => x.id === TRACK);
  t.state = Object.assign({}, t.state, { why });
  t.answer = Object.assign({}, t.answer, { moving: Object.assign({}, t.answer && t.answer.moving, { why: moving }) });
  return s;
}
/** A new state.json, as a push brings one: the page re-rendered whole from it, one frame later. */
async function pushState(s) {
  const VT = window.VT;
  VT.B.state = s;
  VT.doc = s;
  VT.render();
  await new Promise((r) => requestAnimationFrame(() => setTimeout(r, 60)));
}
const LONG_WHY = 'working · an agent session on claude/t-claim-live beat 2 s ago and its last turn ended 4 s ago, while the '
  + 'producer wrote three points in the last minute; the success floor holds at 0.84 against its 0.80 target (vibe-stall-hours 24)';

/** The state line under the title is vt state's words, and they change with every pass (Stale, then Working with a
 *  sentence about the agent that just started). MEASURED on the live page (tests/browser/still_while_read.mjs, Nov 25):
 *  a longer why wrapped the line onto a second one, and the hero, the KPIs header and the whole dashboard under it
 *  moved 25 px; the hero's Moving answer can wrap the same way. Now the line keeps two lines' height whatever it says
 *  (the rest after an ellipsis, the whole of it in its title), and the answers stay on one line: CLS 0, 0 px. */
export const LiveStateStill = {
  name: 'Live · the state line\'s words change: the head keeps its height, nothing under it moves (CLS 0)',
  render: render({ kpi_layout: FIX.kpi_layout }),
  play: async () => {
    const VT = window.VT;
    await landing();
    await quiet(document.querySelector('#vt-home'));
    const s0 = VT.B.state;
    const sub = () => document.querySelector('[data-testid="vt-track-sub"]') || document.querySelector('.pg-tsub');
    const answers = () => document.querySelector('[data-testid="vt-ov-hero"] .ov-answers');
    const h0 = box(sub()).height, a0 = box(answers()).height;
    const long = stateWith(s0, LONG_WHY, `${LONG_WHY}; 2 s of agent time in 24 h`);
    const short = stateWith(s0, 'idle', 'no agent time');
    const still = await stillWhile(marks, async () => { await pushState(long); await pushState(short); await pushState(long); });
    await expect(box(sub()).height).toBe(h0);
    await expect(box(answers()).height).toBe(a0);
    // the whole why stays one step away, never cut silently: the line's title holds it
    await expect(sub().title).toContain('the success floor holds at 0.84');
    await expect(still.frames).toBeGreaterThan(3);
    await expectStill(still);
    await pushState(s0);
  },
};

/** A reader scrolled down to the README while claims land above it (agents claim often; the claimed column beside
 *  the dashboard grows taller than the dashboard): the page is re-rendered whole on every push, which drops the node
 *  the browser's own scroll anchoring holds, so the README was pushed down by every claim (MEASURED on the live page,
 *  Nov 25: 84 px per claim). Now the render keeps the reader's place: the README and what follows stay where they were
 *  on screen, frame by frame, and no layout shift is reported. */
export const LiveAboveReaderStill = {
  name: 'Live · claims land above a reader scrolled to the README: what they read stays put (0 px, CLS 0)',
  render: render({ kpi_layout: FIX.kpi_layout }),
  play: async () => {
    const VT = window.VT;
    await landing();
    await quiet(document.querySelector('#vt-home'));
    const readme = () => document.querySelector('[data-section="readme"]');
    window.scrollTo(0, Math.max(0, box(readme()).top + window.scrollY - 80));
    await new Promise((r) => requestAnimationFrame(() => setTimeout(r, 60)));
    await expect(window.scrollY).toBeGreaterThan(0);
    // what is on screen now, below the reader's place: the README and every heading in view
    const inView = () => [readme(), ...document.querySelectorAll('.pg-body h2, .pg-body h3')].filter((el) => el && box(el).height > 0);
    const keys = inView().filter((el) => box(el).top >= 0 && box(el).top < innerHeight).map((el) => (el.dataset.section ? `[data-section="${el.dataset.section}"]` : el.textContent.trim()));
    await expect(keys.length).toBeGreaterThan(0);
    const find = () => keys.map((k) => (k.startsWith('[') ? document.querySelector(k) : inView().find((el) => el.textContent.trim() === k)));
    const file = VT.B.track(TRACK).data;
    const more = clone(file);
    const claim = more.claims[0];
    for (let i = 0; i < 16; i++) more.claims.unshift(Object.assign(clone(claim), { id: `rec-live-${i}`, kind: 'note', verdict: null, file: null, text: `Live note ${i}: an agent says what it did, a line or two of words that wrap in the column`, ts: new Date(Date.now() - i * 1000).toISOString() }));
    const grown = clone(more);
    const tall = { dash: 0, claimed: 0 };
    const still = await stillWhile(find, async () => {
      await push(grown);
      // the case is real only when the claims are longer than the dashboard beside them (their own height: scrollHeight)
      tall.dash = box(document.querySelector('[data-testid="vt-ov-slot"]')).height;
      tall.claimed = document.querySelector('[data-testid="vt-claimed"]').scrollHeight;
      await push(clone(file)); await push(clone(grown));
    });
    await expect(tall.claimed).toBeGreaterThan(tall.dash + 100);
    await expect(still.frames).toBeGreaterThan(3);
    await expectStill(still);
  },
};

/** An older bundle's layout proposal (Stable's older vt state, ticking the bundle beside Preview's) reads as what it
 *  is, quietly, in the KPIs header: superseded by the note's own layout (since PEP 0011 §16 an agent's layout is set on
 *  the note directly, so nothing is left to accept), the reason in its title; no Preview, Accept or Reject anywhere,
 *  and the header keeps its one line, so nothing moves when it comes and goes (Zach's feedback fb-05ff0963: "a proposal
 *  older than the note's own layout shows as superseded, not offered for Accept"). */
export const SupersededProposal = {
  name: 'Older bundle\'s layout proposal · reads "superseded" in the header, no Accept; nothing moves when it comes or goes',
  render: render({ kpi_layout: FIX.kpi_layout, kpi_layout_proposals: older }),
  play: async ({ canvasElement }) => {
    const VT = window.VT;
    await landing();
    await quiet(canvasElement);
    const head = () => canvasElement.querySelector('[data-testid="vt-ov-head"]');
    const tag = await until(() => head().querySelector('[data-testid="vt-ov-superseded"]'), 'the superseded word in the KPIs header');
    await expect(tag.textContent.trim()).toBe('1 superseded proposal');
    await expect(tag.title).toMatch(/^Not drawn: a KPI layout claude-code · claude-opus-5-5 set .+, which an older vt state lists as a proposal\./);
    await expect(tag.title).toMatch(/the note's own layout, drawn here, is a different one\.$/);
    await expect(tag.querySelectorAll('button, a, [data-act]').length).toBe(0);
    await expect([...canvasElement.querySelectorAll('button')].map((b) => b.textContent.trim()).filter((s) => /^(Preview|Previewing|Accept|Reject)$/.test(s))).toEqual([]);
    // inside the header's one line, at its right end
    const h = box(head());
    await expect(box(tag).top).toBeGreaterThanOrEqual(h.top);
    await expect(box(tag).bottom).toBeLessThanOrEqual(h.bottom);
    // Preview's pass (no proposal), then Stable's again: the word goes and comes, the header's height and everything else stay
    const h0 = h.height;
    const file = VT.B.track(TRACK).data;
    const without = clone(file);
    delete without.kpi_layout_proposals;
    const still = await stillWhile(marks, async () => { await push(without); await push(clone(file)); });
    await expectStill(still);
    await expect(box(head()).height).toBe(h0);
    await push(without);
    await until(() => !head().querySelector('[data-testid="vt-ov-superseded"]'), 'the word gone with the proposal');
    await expect(box(head()).height).toBe(h0);
    await expect(acts.length).toBe(0);
  },
};
