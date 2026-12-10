// track.js: a track with sub-tracks, on the page every track has (PEP 0011 §14, 2026-10-25). Zach, verbatim: "Right now
// we have this concept of Projects. Let the BAM robotics page looks different from the other tracks. Please get rid of
// that. for me lets just have one concept. that of a track. tracks can have children tracks. that is all that is needed
// to know."
// Every play MEASURES the drawn page (getBoundingClientRect), never DOM presence alone: the parent's Overview has the
// same sections, in the same order and at the same places, as the same track with its sub-tracks cut off, plus
// Sub-tracks at the end; a parent and a leaf follow the one order every track has; nothing on the page is a second kind.
// The side peek too (the coordinator's re-check, Oct 25: on the old "#/project/<id>" route a top-level track's KPI
// tiles, features and tests opened no drill-down): a parent's KPI tile, feature and test open the same drill-down, at
// the same place, as the same track's do when it is a leaf, and an old link is rewritten to "#/track/<id>".
import { expect, userEvent } from 'storybook/test';
import { page, derive, clone, until, useFixture, fixtureSet, HOME } from '../_shared/page.js';
import { PAGE, PHONE } from '../_shared/layers.js';
// the page's other files (vt-peek, kpi-chart, readme, keep, results), loaded as index.html loads them; cleanup takes
// down the kept frames between stories
import { cleanup } from '../patterns/_tabs.js';
// WHY the vendored ECharts itself: the page loads exactly this file lazily (kpi-chart.js K.echarts); importing it sets
// window.echarts first, so the drill-down draws with the same build and no network (as Pages/Track · KPIs does)
import '@home/vendor/echarts/echarts.common.min.js';
// WHY after _tabs.js: spec.js registers its feature and test views with the peek when it loads, so vt-peek.js must be
// there first, as in index.html's order
import '@home/spec.css';
import '@home/media.css';
import '@home/media.js';
import '@home/spec.js';

const PARENT = 'fixture-robotics';   // the synthetic bundle's top-level track: seven sub-tracks, a headline read in t-claim
const LEAF = 't-claim';              // one of them: KPIs of its own, a gate, claims and memory; no sub-tracks
const text = (el) => (el ? el.textContent.replace(/\s+/g, ' ').trim() : '');

/** The Overview's sections as drawn, top to bottom: each [data-section] with its box (only the ones that have one). */
function sections(root) {
  return [...root.querySelectorAll('[data-testid="vt-track-page"] .pg-body [data-section]')]
    .map((el) => { const r = el.getBoundingClientRect(); return { kind: el.dataset.section, top: r.top + window.scrollY, h: r.height, w: r.width }; })
    .filter((x) => x.h > 0 && x.w > 0).sort((a, b) => a.top - b.top);
}
/** The page of `id` once what arrives after the first render is drawn: the track file, the README, the KPI head. */
const settled = (root, id) => until(() => {
  const p = root.querySelector(`[data-testid="vt-track-page"][data-track-id="${id}"]`);
  if (!p || p.dataset.tab !== 'overview' || !p.querySelector('.pg-body [data-section]')) return null;
  const readme = p.querySelector('[data-testid="vt-readme"]');
  if (readme && readme.dataset.state !== 'ready') return null;
  if (/Reading the (producer|track file)/.test(p.textContent)) return null;
  return p;
}, `the ${id} page, settled`, 12000);
/** The same bundle with `id` cut off from its sub-tracks (no children, no roll-up, theirs no parent): every other byte
 *  is the same, so what the page draws for `id` is the layout of the same track as a leaf. */
function asLeaf(set, id) {
  const state = clone(set.get('state.json'));
  for (const t of state.tracks) {
    if (t.id === id) Object.assign(t, { children: [], rollup: null });
    if (t.parent === id) t.parent = null;
  }
  return derive(set, { 'state.json': state }, `${id} with its sub-tracks cut off`);
}
/** Mounts another set or track on the story's own page root (the harness re-renders it in place). */
async function show(root, set, id) {
  const VT = window.VT;
  if (set) useFixture(set);
  VT.route = { name: 'track', id, query: {} };
  VT.render();
  await settled(root, id);
  return sections(root);
}
// ------------------------------------------------------------------ a top-level track with KPIs, tests and sub-tracks
const OWN = LEAF;        // KPIs of its own (producers/syn): a leaf under PARENT in the committed bundle
const KID = 't-needs';   // moved under it below, so OWN is a parent
const ROLLUP_ORDER = ['needs_you', 'error', 'stale', 'working', 'idle'];   // vt state's (core/state.py, rollup)
/** vt state's roll-up of `id` over its subtree (state.py rollup): the worst word, a count per word, what waits and the
 *  newest activity, from each member's own summary; worked time and live sessions as the members' sums. */
function rollupOf(tracks, id) {
  const members = [];
  (function walk(x) { members.push(x); for (const t of tracks) if (t.parent === x.id) walk(t); })(tracks.find((t) => t.id === id));
  const tally = {};
  for (const m of members) tally[m.state.word] = (tally[m.state.word] || 0) + 1;
  const sum = (f) => { const v = members.map(f).filter((n) => typeof n === 'number'); return v.length ? v.reduce((a, b) => a + b, 0) : null; };
  const last = members.map((m) => m.answer.moving.last_activity).filter(Boolean).sort().pop() || null;
  return { word: ROLLUP_ORDER.find((w) => tally[w]) || members[0].state.word,
    counts: Object.fromEntries(Object.keys(window.VT.WORD).filter((w) => tally[w]).map((w) => [w, tally[w]])),
    waiting: { count: sum((m) => m.answer.waiting.count) || 0, blocking: sum((m) => m.answer.waiting.blocking) || 0 },
    worked_s_24h: sum((m) => m.answer.moving.worked_s_24h), worked_s_7d: sum((m) => m.answer.moving.worked_s_7d), live: 0, last_activity: last };
}
/** The committed bundle with OWN a top-level track and KID under it, as `vibe-parent` in the two notes would put them
 *  (vt state's roll-ups recomputed for the trees that changed; PARENT reads no headline in OWN any more): OWN then has
 *  what claudeparty, objectdb and pyblocks have (a top-level track, KPI tiles of its own) plus a sub-track. */
function asTopParent(set) {
  const state = clone(set.get('state.json'));
  const by = Object.fromEntries(state.tracks.map((t) => [t.id, t]));
  const was = by[OWN].parent;
  by[was].children = by[was].children.filter((c) => c !== OWN && c !== KID);
  Object.assign(by[OWN], { parent: null, children: [KID] });
  by[KID].parent = OWN;
  if (by[was].headline && by[was].headline.track === OWN) {
    by[was].headline = null;
    by[was].answer.improving = { word: null, kpi: null, from: null, to: null, window_d: 7, why: 'no headline KPI' };
  }
  for (const id of [OWN, was]) by[id].rollup = rollupOf(state.tracks, id);
  return derive(set, { 'state.json': state }, `${OWN} top-level, ${KID} under it`);
}
/** A feature tree for OWN (vt-spec-tree/1, as spec writes it for the bundle) and its spec block naming it. */
const TREE = 'f/work/self/producers/spec-claim/tree.json';
function withSpec(set) {
  const check = { id: 'unit:tests/test_claim.py::test_floor', kind: 'check', title: 'test_floor', suite: 'unit', file: 'tests/test_claim.py', line: 7,
    status: 'fail', state: 'fail', stale: false, purpose: 'The success floor holds on the frozen ruler', purposes: { 'CL-1': 'The success floor holds on the frozen ruler' },
    run_id: 'spec-20261009T170000-0a1b2c-unit', sha: 'a1b2c3d4e5f6', dirty: false, run_t: '2026-10-09T17:00:00Z', message: 'AssertionError', children: [], bugs: {}, bug: null };
  const counts = (n) => Object.assign(n, { state: 'fail', total: 1, passed: 0, failed: 1, skipped: 0, stale: 0, suites: ['unit'], bugs: { total: 0, failing: 0 } });
  const feature = counts({ id: 'feature:CL-1', kind: 'feature', title: 'The claim holds', feature: { id: 'CL-1', status: 'open', path: 'features/CL-1.md' }, children: [check] });
  const root = counts({ id: 'track', kind: 'track', title: 'Claim fixture', children: [counts({ id: 'area:claim', kind: 'area', title: 'Claim', children: [feature] })] });
  const tree = { schema: 'vt-spec-tree/1', root, counts: { checks: 1, passed: 0, failed: 1, features: 1, features_with_checks: 1, unlinked: 0 },
    suites: [{ id: 'unit', title: 'Unit tests', state: 'fail', run: null }], head: { sha: 'a1b2c3d4e5f6', branch: 'main', dirty: false },
    results: 'producers/spec-claim', generated_at: '2026-10-09T17:00:00Z', problems: [] };
  const file = clone(set.get(`tracks/${OWN}.json`));
  file.spec = { pass: 0, fail: 1, notrun: 0, notests: 0, sha: 'a1b2c3d4e5f6', branch: 'main', t: '2026-10-09T17:00:00Z', lane_runs: 0, lane: null, failing: [], tree: TREE };
  return derive(set, { [`tracks/${OWN}.json`]: file }, `${OWN} with a feature tree`, { [TREE]: JSON.stringify(tree) });
}
/** The peek closed, its hash gone, and OWN's cached drill-down dropped (so each story draws its own set). */
function unpeek() {
  try { history.replaceState(null, '', location.pathname + location.search); } catch (e) { /* ok */ }
  if (window.VT.peek) window.VT.peek.sync();
  if (window.VT.kpi && window.VT.kpi.drilldowns) for (const k of Object.keys(window.VT.kpi.drilldowns)) delete window.VT.kpi.drilldowns[k];
}
/** The KPI head of `id` once ITS document is assembled (the page keeps the last one on screen meanwhile). */
async function kpiHead(root, id) {
  await until(() => { const VT = window.VT; const e = VT.kpi.load(id); return e.data && !e.inflight && e.of === VT.B.track(id).data; }, `${id}'s KPI document`, 15000);
  window.VT.render();
  return until(() => root.querySelector(`[data-testid="vt-track-page"][data-track-id="${id}"] [data-testid="vtk-l0"]`), `${id}'s KPI head`);
}
/** The side peek as drawn: its box, its crumbs and what its body shows (`ready` returns the part to wait for). */
async function peeked(ready) {
  const peek = await until(() => document.querySelector('vt-peek:not([hidden])'), 'the side peek');
  const part = await until(() => ready(peek), 'what the peek shows', 15000);
  const r = peek.getBoundingClientRect();
  return { part, box: { left: r.left, top: r.top, w: r.width, h: r.height },
    crumbs: [...peek.querySelectorAll('[data-testid="vtp-crumbs"] .vtp-crumb')].map(text) };
}
/** The KPI drill-down once its chart is drawn, with the chart's series ids and the drill-down's head. */
const drilldown = async () => {
  const p = await peeked((peek) => { const c = peek.querySelector('vt-kpi-drilldown vt-kpi-progress'); return c && c.dataset.state === 'ready' && c.chart ? c : null; });
  return Object.assign(p, { series: p.part.chart.getOption().series.map((s) => s.id).filter(Boolean).sort(),
    head: text(document.querySelector('vt-peek vt-kpi-drilldown .vtk-dd-head')) });
};
const near = async (a, b, what) => { for (const k of ['left', 'top', 'w', 'h']) await expect(Math.abs(a[k] - b[k]), `${what}: ${k}`).toBeLessThanOrEqual(1); };
/** Resolves once the page has not re-rendered for `ms` (it re-renders when a document arrives, and once more when a
 *  measured width changes: track.js after()), or after `cap` ms whatever happens. */
const quiet = (root, ms = 250, cap = 4000) => new Promise((resolve) => {
  const t0 = performance.now();
  let timer = null;
  const obs = new MutationObserver(() => { clearTimeout(timer); timer = performance.now() - t0 > cap ? setTimeout(done, 0) : setTimeout(done, ms); });
  function done() { obs.disconnect(); resolve(); }
  obs.observe(root, { childList: true, subtree: true });
  timer = setTimeout(done, ms);
});
/** A real click on what `find` returns once the page is quiet: found then, so it is the element on the page and not
 *  one a re-render has just replaced (a click on a detached element reaches no handler). */
async function press(root, find, what) {
  await quiet(root);
  const el = await until(() => { const x = find(); return x && x.isConnected ? x : null; }, what);
  await userEvent.click(el);
  return el;
}

/** Nothing a second kind of track would draw: no ledger, no project memory or page, no link to one. */
async function oneKind(root) {
  const main = root.querySelector('main');
  await expect(main.querySelector('[data-testid="vt-ledger"], [data-testid="vt-ledger-row"]')).toBeNull();
  await expect(main.querySelector('a[href^="#/project/"]')).toBeNull();
  const readme = main.querySelector('[data-testid="vt-readme"]');
  const words = text(main).replace(readme ? text(readme) : '', '');   // the README is the note's own words
  await expect(words).not.toMatch(/Lead \/ lag|Project memory|project page|no project/i);
}

export default {
  title: 'Pages/Track · with sub-tracks',
  tags: ['autodocs'],
  parameters: { ...PAGE.parameters, ...HOME, data: 'synthetic', docs: { ...HOME.docs, description: { component: 'A track with sub-tracks on the page every track has (Zach, Oct 25: "one concept. that of a track. tracks can have children tracks"). '
    + 'Its Overview is a leaf\'s, in the same order (README, Define, destination, KPIs, gates, rules of the road), plus Sub-tracks: the subtree\'s roll-up, then each sub-track with the Home\'s moving, improving and waiting. '
    + 'A headline read in a sub-track is a tile of its KPIs, naming the sub-track; memory filed on a track above shows on every track under it, "from" that track. '
    + 'A parent\'s KPI tiles, features and tests open the side peek exactly as a leaf\'s do, and a link written before Oct 25 ("#/project/<id>") is rewritten to "#/track/<id>".' } } },
  beforeEach: () => { const undo = cleanup(); unpeek(); return () => { unpeek(); undo(); }; },
  render: (args, ctx) => page(ctx, () => ({ route: { name: 'track', id: PARENT, query: {} } })),
};

/** The parent and the same track with its sub-tracks cut off: the same sections, in the same order and at the same
 *  places (each within 1 px, measured), then Sub-tracks below them, last. The tabs and the crumb are the same too. */
export const SameLayoutAsALeaf = {
  name: 'The same layout as a leaf, plus sub-tracks',
  play: async ({ canvasElement }) => {
    const VT = window.VT;
    await settled(canvasElement, PARENT);
    await expect(VT.findTrack(PARENT).children.length).toBeGreaterThan(0);
    const parent = sections(canvasElement);
    const tabs = () => [...canvasElement.querySelectorAll('[data-testid="vt-track-tabs"] [role="tab"]')].map((b) => b.dataset.id);
    const crumb = () => text(canvasElement.querySelector('[data-testid="vt-track-crumb"]'));
    const parentTabs = tabs(), parentCrumb = crumb();
    // Sub-tracks is its last section, and every section sits in the Overview's one order
    await expect(parent[parent.length - 1].kind).toBe('subtracks');
    const at = parent.map((x) => VT.OVERVIEW_SECTIONS.indexOf(x.kind));
    await expect(at.every((i) => i >= 0)).toBe(true);
    await expect(at).toEqual(at.slice().sort((a, b) => a - b));
    await oneKind(canvasElement);
    // the same track as a leaf
    const leaf = await show(canvasElement, asLeaf(fixtureSet({ data: 'synthetic' }), PARENT), PARENT);
    await expect(VT.findTrack(PARENT).children.length).toBe(0);
    await expect(leaf.map((x) => x.kind)).toEqual(parent.map((x) => x.kind).filter((k) => k !== 'subtracks'));
    await expect(leaf.length).toBeGreaterThanOrEqual(4);   // README, Define, destination, KPIs, rules of the road: not a trivial page
    for (const s of leaf) {
      const p = parent.find((x) => x.kind === s.kind);
      await expect(Math.abs(p.top - s.top), `${s.kind} moved`).toBeLessThanOrEqual(1);
      await expect(Math.abs(p.h - s.h), `${s.kind} changed height`).toBeLessThanOrEqual(1);
    }
    await expect(tabs()).toEqual(parentTabs);
    await expect(crumb()).toBe(parentCrumb);
    await expect(canvasElement.querySelector('[data-testid="vt-subtracks"]')).toBeNull();
  },
};

/** A parent and one of its leaves (as BAM Robotics and Grasping): each draws the sections its data has, in the one
 *  order every track has; only the parent has Sub-tracks. */
export const ParentAndLeaf = {
  name: 'A parent and a leaf: one order',
  play: async ({ canvasElement }) => {
    const VT = window.VT;
    await settled(canvasElement, PARENT);
    const parent = sections(canvasElement).map((x) => x.kind);
    const leaf = (await show(canvasElement, null, LEAF)).map((x) => x.kind);
    for (const list of [parent, leaf]) {
      const at = list.map((k) => VT.OVERVIEW_SECTIONS.indexOf(k));
      await expect(at.every((i) => i >= 0)).toBe(true);
      await expect(at).toEqual(at.slice().sort((a, b) => a - b));
    }
    await expect(parent[parent.length - 1]).toBe('subtracks');
    await expect(leaf).not.toContain('subtracks');
    // the sections they share are in the same order on both (each is a subsequence of the one list)
    const shared = parent.filter((k) => leaf.includes(k));
    await expect(leaf.filter((k) => shared.includes(k))).toEqual(shared);
    await expect(shared).toEqual(expect.arrayContaining(['readme', 'destination', 'kpis', 'memory']));
    await oneKind(canvasElement);
    // the crumb walks the tree the same way: Home / the parent / the leaf
    await expect(text(canvasElement.querySelector('[data-testid="vt-track-crumb"]'))).toBe(`Home / ${VT.findTrack(PARENT).title} / ${VT.findTrack(LEAF).title}`);
  },
};

/** Sub-tracks: the subtree's roll-up in one line (vt state's word, counts and waiting), then each direct sub-track with
 *  the Home's cells, in state.json's order; a sub-track with sub-tracks of its own leads with its subtree (V-11). The
 *  headline the parent reads in a sub-track is a tile of its KPIs, one click from its drill-down on that sub-track. */
export const SubtracksAndHeadline = {
  name: 'Sub-tracks and a headline read in one',
  play: async ({ canvasElement }) => {
    const VT = window.VT;
    await settled(canvasElement, PARENT);
    const t = VT.findTrack(PARENT);
    const roll = canvasElement.querySelector('[data-testid="vt-subtree"]');
    await expect(roll.dataset.rollup).toBe(t.rollup.word);
    for (const [word, n] of Object.entries(t.rollup.counts)) await expect(text(roll)).toContain(`${n} ${(VT.WORD[word] || word).toLowerCase()}`);
    if (t.rollup.waiting) await expect(text(roll)).toContain(`${t.rollup.waiting.count} waiting on you`);
    const rows = [...canvasElement.querySelectorAll('[data-testid="vt-subtrack"]')];
    await expect(rows.map((r) => r.dataset.trackId)).toEqual(t.children);
    for (const r of rows) {
      for (const id of ['vt-home-moving', 'vt-home-improving', 'vt-home-waiting']) await expect(r.querySelector(`[data-testid="${id}"]`)).not.toBeNull();
      await expect(r.getBoundingClientRect().height).toBeGreaterThan(30);
    }
    // t-busy has a sub-track of its own: its row leads with its subtree, its own word on hover
    const busy = rows.find((r) => r.dataset.trackId === 't-busy');
    await expect(busy.dataset.rollup).toBe(VT.findTrack('t-busy').rollup.word);
    await expect(busy.querySelector('[data-testid="vt-home-subtree-state"]').dataset.own).toBe(VT.findTrack('t-busy').state.word);
    // the headline read in t-claim: printed as the tiles print it, and its drill-down on that sub-track one click away
    const tile = canvasElement.querySelector('[data-testid="vt-headline-readin"]');
    await expect(tile.dataset.trackId).toBe(t.headline.track);
    await expect(text(tile)).toContain(VT.fmtKpi(t.headline.value, { format: t.headline.format || null }));
    await expect(text(tile)).toContain(`read in ${VT.findTrack(t.headline.track).title}`);
    await expect(tile.querySelector('a').getAttribute('href')).toBe(`#/track/${t.headline.track}?peek=${encodeURIComponent(`kpi:${t.headline.kpi}`)}`);
    // the KPIs section holds it, above the gates and the memory, as any track's KPIs
    const kpis = canvasElement.querySelector('[data-section="kpis"]').getBoundingClientRect();
    await expect(tile.getBoundingClientRect().top).toBeGreaterThanOrEqual(kpis.top);
    await expect(tile.getBoundingClientRect().bottom).toBeLessThanOrEqual(kpis.bottom + 0.5);
  },
};

// ------------------------------------------------------------------ the side peek on a parent, as on a leaf
/** The coordinator's measured case (Oct 25, on claudeparty, objectdb and pyblocks): a top-level track, opened from its
 *  sidebar row, whose KPI tile opened no drill-down. Here OWN is top-level with a sub-track: its row links to
 *  "#/track/<id>", and a real click on its L0 tile opens the drill-down beside the page, the page staying put. The same
 *  click on the same track as a leaf (the committed bundle) opens the same drill-down: the same crumbs, the same chart
 *  series and head, the peek at the same place (each edge within 1 px). */
export const KpiDrilldownOnAParent = {
  name: 'A parent\'s KPI tile opens its drill-down, as a leaf\'s does',
  render: (args, ctx) => page(ctx, (set) => ({ set: asTopParent(set), route: { name: 'home', id: null, query: {} } })),
  play: async ({ canvasElement }) => {
    const VT = window.VT;
    const t = VT.findTrack(OWN);
    await expect(t.parent).toBeNull();
    await expect(t.children).toEqual([KID]);
    // its sidebar row, a top-level row like any other, opens its track page
    const rowOf = () => canvasElement.querySelector(`[data-testid="vt-side-track"][data-track-id="${OWN}"]`);
    await expect((await until(rowOf, 'its sidebar row')).getAttribute('href')).toBe(`#/track/${OWN}`);
    await press(canvasElement, () => { const r = rowOf(); return r && (r.querySelector('.t') || r); }, 'its row\'s title');   // as a person clicks it
    await expect(VT.route).toEqual({ name: 'track', id: OWN, query: {} });
    await kpiHead(canvasElement, OWN);
    await until(() => canvasElement.querySelector(`[data-section="subtracks"] [data-testid="vt-subtrack"][data-track-id="${KID}"]`), 'its sub-track');
    const l0 = () => canvasElement.querySelector(`[data-testid="vt-track-page"][data-track-id="${OWN}"] [data-testid="vtk-l0"]`);
    const tile = await press(canvasElement, l0, 'its L0 tile');
    const parent = await drilldown();
    await expect(VT.route).toMatchObject({ name: 'track', id: OWN });   // the peek opens beside the page
    await expect(location.hash).toContain(`peek=${encodeURIComponent(`kpi:${tile.dataset.kpiId}`)}`);
    await expect(parent.crumbs.length).toBe(2);
    await expect(parent.crumbs[0]).toBe(t.title);
    await expect(parent.series.length).toBeGreaterThan(0);
    await expect(parent.box.w).toBeGreaterThan(window.innerWidth * 0.3);
    await expect(parent.box.h).toBeGreaterThan(300);
    // the same track as a leaf, the same click
    unpeek();
    useFixture(fixtureSet({ data: 'synthetic' }));
    VT.route = { name: 'track', id: OWN, query: {} };
    VT.render();
    await expect(VT.findTrack(OWN).children).toEqual([]);
    await kpiHead(canvasElement, OWN);
    await press(canvasElement, l0, 'its L0 tile, as a leaf');
    const leaf = await drilldown();
    await expect(leaf.crumbs).toEqual(parent.crumbs);
    await expect(leaf.series).toEqual(parent.series);
    await expect(leaf.head).toBe(parent.head);
    await near(parent.box, leaf.box, 'the drill-down');
  },
};

/** A parent's feature tree: a real click on a feature opens its peek, and the test listed in it opens the test's peek
 *  (Track › feature › test), exactly as on the same track as a leaf: the same crumbs, the peek at the same place. */
export const SpecPeeksOnAParent = {
  name: 'A parent\'s features and tests open in the peek, as a leaf\'s do',
  render: (args, ctx) => page(ctx, (set) => ({ set: withSpec(asTopParent(set)), route: { name: 'track', id: OWN, query: { tab: 'spec' } } })),
  play: async ({ canvasElement }) => {
    const VT = window.VT;
    await expect(VT.findTrack(OWN).children).toEqual([KID]);
    const walk = async () => {
      VT.actions.specview({ dataset: { view: 'feature' } });   // the By feature view, whatever an earlier story left
      VT.render();
      await press(canvasElement, () => canvasElement.querySelector('[data-testid="vt-spec-row"][data-kind="feature"] [data-act="specopen"]'), 'a feature\'s title');
      const feature = await peeked((peek) => peek.querySelector('[data-testid="vt-spec-peek-feature"]'));
      await press(canvasElement, () => document.querySelector('vt-peek:not([hidden]) [data-testid="vt-spec-peek-test"]'), 'the test listed in it');
      const check = await peeked((peek) => peek.querySelector('[data-testid="vt-spec-peek-check"]'));
      return { feature, check };
    };
    const parent = await walk();
    await expect(VT.route).toMatchObject({ name: 'track', id: OWN });
    await expect(parent.feature.crumbs).toEqual([VT.findTrack(OWN).title, 'CL-1']);
    await expect(parent.check.crumbs).toEqual([VT.findTrack(OWN).title, 'CL-1', 'test_floor']);
    for (const p of [parent.feature, parent.check]) { await expect(p.box.w).toBeGreaterThan(window.innerWidth * 0.3); await expect(p.box.h).toBeGreaterThan(300); }
    await expect(text(parent.check.part.querySelector('[data-testid="vt-spec-peek-state"]'))).toBe(VT.spec.WORD.fail);
    // the same track as a leaf, the same two clicks
    unpeek();
    useFixture(withSpec(fixtureSet({ data: 'synthetic' })));
    VT.route = { name: 'track', id: OWN, query: { tab: 'spec' } };
    VT.render();
    await expect(VT.findTrack(OWN).children).toEqual([]);
    const leaf = await walk();
    await expect(leaf.feature.crumbs).toEqual(parent.feature.crumbs);
    await expect(leaf.check.crumbs).toEqual(parent.check.crumbs);
    await near(parent.feature.box, leaf.feature.box, 'the feature peek');
    await near(parent.check.box, leaf.check.box, 'the test peek');
  },
};

/** The headline PARENT reads in a sub-track: a click opens that KPI's drill-down on the sub-track's page, the same one
 *  the sub-track's own tile opens (its runs, items and hover cards are that track's). */
export const ReadInTileOpensItsDrilldown = {
  name: 'A headline read in a sub-track opens its drill-down',
  play: async ({ canvasElement }) => {
    const VT = window.VT;
    await settled(canvasElement, PARENT);
    const h = VT.findTrack(PARENT).headline;
    await press(canvasElement, () => canvasElement.querySelector('[data-testid="vt-headline-readin-tile"]'), 'the headline tile');
    await expect(VT.route).toMatchObject({ name: 'track', id: h.track });
    const read = await drilldown();
    await expect(read.crumbs.length).toBe(2);
    await expect(read.crumbs[0]).toBe(VT.findTrack(h.track).title);
    // the sub-track's own tile for that KPI opens the same drill-down
    unpeek();
    await kpiHead(canvasElement, h.track);
    const own = await press(canvasElement, () => canvasElement.querySelector(`[data-testid="vt-track-page"][data-track-id="${h.track}"] [data-testid="vtk-l0"][data-kpi-id="${h.kpi}"]`), 'the sub-track\'s own tile');
    await expect(own.dataset.kpiId).toBe(h.kpi);
    const theirs = await drilldown();
    await expect(theirs.crumbs).toEqual(read.crumbs);
    await expect(theirs.series).toEqual(read.series);
    await expect(theirs.head).toBe(read.head);
    await near(read.box, theirs.box, 'the drill-down');
  },
};

/** No "#/project/" route remains: a link written before Oct 25 is rewritten to "#/track/<id>" in place (no history
 *  entry), its query kept; Review's old one-tree key becomes "top"; no other word routes to a track page; a link in the
 *  page opens the track page; the page itself, the sidebar included, links only to "#/track/<id>". */
export const OldLinks = {
  name: 'Old #/project/<id> links: rewritten to the track page',
  play: async ({ canvasElement }) => {
    const VT = window.VT;
    await settled(canvasElement, PARENT);
    await expect(VT.routeOf(`#/project/${PARENT}?tab=spec`)).toEqual({ name: 'track', id: PARENT, query: { tab: 'spec' } });
    await expect(VT.canonicalHash(`#/project/${PARENT}?peek=${encodeURIComponent('kpi:sppm')}`)).toBe(`#/track/${PARENT}?peek=${encodeURIComponent('kpi:sppm')}`);
    await expect(VT.canonicalHash(`#/review?zen=1&project=${PARENT}&i=2`)).toBe(`#/review?zen=1&i=2&top=${PARENT}`);
    for (const own of ['', '#/', `#/track/${PARENT}`, `#/track/${PARENT}?tab=spec`, `#/review?zen=1&top=${PARENT}`]) await expect(VT.canonicalHash(own), own).toBeNull();
    await expect(VT.routeOf(`#/elsewhere/${PARENT}`).name).toBe('home');
    // the address bar, rewritten in place
    const before = location.href, n = history.length;
    try {
      history.replaceState(null, '', `${location.pathname}${location.search}#/project/${PARENT}?tab=overview`);
      await expect(VT.redirectOld()).toBe(true);
      await expect(location.hash).toBe(`#/track/${PARENT}?tab=overview`);
      await expect(history.length).toBe(n);
      await expect(VT.redirectOld()).toBe(false);
    } finally { history.replaceState(null, '', before); }
    // a link in the page (a README's, say) written before Oct 25 opens the track page
    await press(canvasElement, () => {
      let old = canvasElement.querySelector('[data-testid="sb-old-link"]');
      if (!old) {
        old = Object.assign(document.createElement('a'), { textContent: 'an old link' });
        old.setAttribute('href', `#/project/${LEAF}`);
        old.dataset.testid = 'sb-old-link';
        canvasElement.querySelector('main').append(old);
      }
      return old;
    }, 'an old link in the page');
    await settled(canvasElement, LEAF);
    await expect(VT.route).toEqual({ name: 'track', id: LEAF, query: {} });
    // what the page links to: track pages, never the old route (and the sidebar's Releases, Review and Feedback, PEP 0034, 0016, 0018)
    const links = [...canvasElement.querySelectorAll('a[href^="#/"]')].map((x) => x.getAttribute('href'));
    await expect(links.filter((x) => /^#\/(?!track\/|review|feedback$|releases$|$|\?)/.test(x))).toEqual([]);
    for (const r of canvasElement.querySelectorAll('[data-testid="vt-side-track"]')) await expect(r.getAttribute('href')).toBe(`#/track/${encodeURIComponent(r.dataset.trackId)}`);
  },
};

/** Memory flows down the tree: the parent's rule shows on its sub-track's page, first, saying where it is filed. */
export const MemoryFromAbove = {
  name: 'Memory from the tracks above',
  render: (args, ctx) => page(ctx, () => ({ route: { name: 'track', id: LEAF, query: {} } })),
  play: async ({ canvasElement }) => {
    const VT = window.VT;
    await settled(canvasElement, LEAF);
    const rows = [...canvasElement.querySelectorAll('[data-testid="vt-memory-rules"] [data-testid="vt-memory"]')];
    await expect(rows[0].dataset.scope).toBe('ancestor');
    await expect(rows[0].dataset.track).toBe(PARENT);
    await expect(text(rows[0])).toContain(`from ${VT.findTrack(PARENT).title}`);
    await expect(rows.slice(1).every((r) => r.dataset.scope === 'track')).toBe(true);
    await expect(rows[1].getBoundingClientRect().top).toBeGreaterThan(rows[0].getBoundingClientRect().top);
    await expect(text(canvasElement.querySelector('[data-section="memory"] h2'))).toMatch(/^Rules of the road/);
  },
};

export const Phone = { name: 'Phone · 390', ...PHONE,
  play: async ({ canvasElement }) => {
    await settled(canvasElement, PARENT);
    await expect(document.documentElement.scrollWidth).toBeLessThanOrEqual(document.documentElement.clientWidth);
    for (const t of canvasElement.querySelectorAll('[data-testid="vt-subtrack"] .nm .t')) await expect(t.getBoundingClientRect().width).toBeGreaterThan(40);
  } };
