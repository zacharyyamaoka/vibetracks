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
  parameters: { ...PAGE.parameters, ...HOME, data: 'synthetic', docs: { ...HOME.docs, description: { component: 'PEP 0014: the Overview as a landing page. The hero (the README\'s lead, vt state\'s word and three answers), then one data-ui dashboard arranged by vt state\'s kpi_layout: the first KPI large, the groups and sub-groups as rows that fold, a KPI no producer writes as "not measured yet", the rest in a folded Other; then the README. Rows drag to another place (or move by their ⋯ menu), which writes the note\'s vibe-kpi-layout through act/set; an agent\'s layout is a proposal with Preview, Accept and Reject. Three variants behind the bottom-right Prototype drop-down.' } } },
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

/** An agent's proposal: above the dashboard, not in Destination; Preview draws its order (two heroes, one group) and says
 *  so; Accept sends act/accept for that record. */
export const Proposal = {
  name: 'Proposal · an agent\'s layout: preview, accept',
  render: render({ kpi_layout: FIX.kpi_layout, kpi_layout_proposals: [{ record: FIX.proposal.record, by: FIX.proposal.by, ts: FIX.proposal.ts, layout: FIX.proposal.layout }],
    destination: { goal: 'Hold the success floor', due: null, conditions: [], proposals: [proposalRow] } }),
  play: async ({ canvasElement }) => {
    await landing();
    const banner = canvasElement.querySelector('[data-testid="vt-ov-proposal"]');
    await expect(banner.textContent).toMatch(/proposed a KPI layout: 1 group, 4 KPIs/);
    await expect(canvasElement.querySelectorAll('[data-testid="vt-destination"] [data-testid="vt-proposal"]').length).toBe(0);
    // WHY pressed once the page is quiet: it re-renders whole (the README's arrival), and a button held from before is
    // clicked detached
    await press(canvasElement, () => canvasElement.querySelector('[data-testid="vt-ov-proposal-preview"]'));
    const h = await until(() => { const x = host(); return x && rowsIn(x).map(label)[0] === 'Everything' ? x : null; }, 'the proposal drawn');
    await expect(rowsIn(h).map(label)).toEqual(['Everything', 'compute_p95_s', 'compute_mean_s', 'sppm', 'success_rate']);
    await until(() => h.querySelectorAll('[data-testid="vt-ov-hero-kpi"]').length === 2, 'its two heroes');
    await expect(canvasElement.querySelector('[data-testid="vt-ov-state"]').dataset.state).toBe('preview');
    await expect(h.querySelectorAll('[draggable="true"]').length).toBe(0);     // a preview is not arranged
    await press(canvasElement, () => canvasElement.querySelector('[data-testid="vt-ov-proposal-accept"]'));
    const accept = await until(() => acts.find((a) => a.verb === 'accept'), 'the act/accept');
    await expect(accept.body).toEqual({ track: TRACK, record: FIX.proposal.record });
  },
};
