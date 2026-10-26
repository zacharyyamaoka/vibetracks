// track.js: a track with sub-tracks, on the page every track has (PEP 0011 §14, 2026-10-25). Zach, verbatim: "Right now
// we have this concept of Projects. Let the BAM robotics page looks different from the other tracks. Please get rid of
// that. for me lets just have one concept. that of a track. tracks can have children tracks. that is all that is needed
// to know."
// Every play MEASURES the drawn page (getBoundingClientRect), never DOM presence alone: the parent's Overview has the
// same sections, in the same order and at the same places, as the same track with its sub-tracks cut off, plus
// Sub-tracks at the end; a parent and a leaf follow the one order every track has; nothing on the page is a second kind.
import { expect } from 'storybook/test';
import { page, derive, clone, until, useFixture, fixtureSet, HOME } from '../_shared/page.js';
import { PAGE, PHONE } from '../_shared/layers.js';
// the page's other files (kpi-chart, readme, keep, results), loaded as index.html loads them; cleanup takes down the
// kept frames between stories
import { cleanup } from '../patterns/_tabs.js';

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
    + 'A headline read in a sub-track is a tile of its KPIs, naming the sub-track; memory filed on a track above shows on every track under it, "from" that track.' } } },
  beforeEach: cleanup,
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
 *  order every track has; only the parent has Sub-tracks. An old #/project/<id> link opens the parent's track page. */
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
    // a link written before Oct 25 opens the same page: one page per track
    const before = location.href;
    try {
      history.replaceState(null, '', `${location.pathname}${location.search}#/project/${PARENT}`);
      await expect(VT.parseRoute()).toEqual({ name: 'track', id: PARENT, query: {} });
    } finally { history.replaceState(null, '', before); }
  },
};

/** Sub-tracks: the subtree's roll-up in one line (vt state's word, counts and waiting), then each direct sub-track with
 *  the Home's cells, in state.json's order; a sub-track with sub-tracks of its own leads with its subtree (V-11). The
 *  headline the parent reads in a sub-track is a tile of its KPIs, one click from that sub-track. */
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
    // the headline read in t-claim: printed as the tiles print it, and its sub-track one click away
    const tile = canvasElement.querySelector('[data-testid="vt-headline-readin"]');
    await expect(tile.dataset.trackId).toBe(t.headline.track);
    await expect(text(tile)).toContain(VT.fmtKpi(t.headline.value, { format: t.headline.format || null }));
    await expect(text(tile)).toContain(`read in ${VT.findTrack(t.headline.track).title}`);
    await expect(tile.querySelector('a').getAttribute('href')).toBe(`#/track/${t.headline.track}`);
    // the KPIs section holds it, above the gates and the memory, as any track's KPIs
    const kpis = canvasElement.querySelector('[data-section="kpis"]').getBoundingClientRect();
    await expect(tile.getBoundingClientRect().top).toBeGreaterThanOrEqual(kpis.top);
    await expect(tile.getBoundingClientRect().bottom).toBeLessThanOrEqual(kpis.bottom + 0.5);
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
