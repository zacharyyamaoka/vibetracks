// views.js + sidebar.js: a row whose track has sub-tracks reads its SUBTREE first (the fix round's V-11, needs_zach #3's
// default): state.json's rollup word, its waiting and its subtree's activity are the primary cells, the track's own word
// is second, on hover; and the Home prints a headline as the tiles do (V-12, headline.format). Each story derives the
// committed synthetic bundle the way vt state would write it (contract F's rollup fields), mounts the real page and
// MEASURES what was drawn. Round 1 found the cases on real tracks (a top-level track read "Stale" over a needs-you subtree;
// another read "no activity in 7 d" beside a child moving just now; a headline printed as its raw six-digit float).
import { expect } from 'storybook/test';
import { page, derive, clone, until, HOME } from '../_shared/page.js';
import { PAGE } from '../_shared/layers.js';

const TOP = 'fixture-robotics';
const text = (el) => (el ? el.textContent.replace(/\s+/g, ' ').trim() : '');

/** The set with state.json changed by fn(state), as vt state would write it. */
function variant(set, note, fn) {
  const state = clone(set.get('state.json'));
  fn(state);
  return derive(set, { 'state.json': state }, note);
}
const byId = (state, id) => state.tracks.find((t) => t.id === id);
const home = (note, fn) => (args, ctx) => page(ctx, (set) => ({ set: variant(set, note, fn), route: { name: 'home' } }));
const homeRow = (root, id) => root.querySelector(`[data-testid="vt-home-track"][data-track-id="${id}"]`);
const sideRow = (root, id) => root.querySelector(`[data-testid="vt-side-track"][data-track-id="${id}"]`);

export default {
  title: 'Pages/Home · Subtree rows',
  tags: ['autodocs'],
  parameters: { ...PAGE.parameters, ...HOME, data: 'synthetic', docs: { ...HOME.docs, description: { component: 'A Home or sidebar row whose track has sub-tracks leads with vt state\'s rollup (word, waiting, activity); its own word is on hover. Headlines print as the tiles print them.' } } },
};

/** The top-level track's own word is working, its subtree's needs_you with 5 waiting (1 blocking) and 1 h 30 m of agent time
 *  in 24 h (contract F): the Home row and the sidebar lead with the subtree; the own word sits in the tooltip. */
export const SubtreeFirst = {
  name: 'V-11 · a top-level row leads with its subtree',
  render: home('rollup + waiting, worked_s_24h, last_activity (contract F)', (state) => {
    const p = byId(state, TOP);
    Object.assign(p.rollup, { waiting: { count: 5, blocking: 1 }, worked_s_24h: 5400, worked_s_7d: 20000, live: 2, last_activity: '2026-10-09T18:55:00Z' });
  }),
  play: async ({ canvasElement }) => {
    const VT = window.VT;
    const t = VT.findTrack(TOP);
    await expect(t.state.word).toBe('working');            // its own word
    await expect(t.rollup.word).toBe('needs_you');          // its subtree's
    const row = await until(() => homeRow(canvasElement, TOP), 'the top-level row');
    const state = row.querySelector('[data-testid="vt-home-subtree-state"]');
    await expect(text(state)).toBe('Needs you · 5');
    await expect(state.dataset.own).toBe('working');
    await expect(state.querySelector('.stw').getAttribute('title')).toContain('own state: Working');
    const waiting = row.querySelector('[data-testid="vt-home-waiting"]');
    await expect(waiting.dataset.count).toBe('5');
    await expect(waiting.dataset.subtree).toBe('1');
    await expect(text(waiting)).toContain('1 blocking');
    const moving = row.querySelector('[data-testid="vt-home-moving"]');
    await expect(moving.dataset.subtree).toBe('1');
    await expect(text(moving.querySelector('small'))).toBe(`${VT.dur(5400)} in 24 h`);
    // the sidebar's row for it, a track row like any other (PEP 0011 §14): the subtree's dot, its own state second
    const side = sideRow(canvasElement, TOP);
    await expect(side.getAttribute('aria-level')).toBe('1');
    await expect(side.dataset.dot).toBe('awaiting');
    await expect(side.dataset.ownDot).toBe('running');
    await expect(side.getAttribute('title')).toMatch(/^Needs you across \d+ sub-tracks · subtree Needs you \(.*\) · own state Working: /);
    const dot = side.querySelector('.tail > .sd');   // the status at the row's right end (Nov 25, Obsidian + Claude row)
    await expect(dot.className).toContain('awaiting');
    const r = dot.getBoundingClientRect();
    await expect(r.width).toBeGreaterThan(0);
    // a leaf row is unchanged: its own word
    const leaf = homeRow(canvasElement, 't-needs');
    await expect(leaf.querySelector('[data-testid="vt-home-subtree-state"]')).toBeNull();
    await expect(text(leaf.querySelector('.c-state'))).toMatch(/^Needs you · 3/);
  },
};

/** A bundle written before contract F: the rollup has its word and counts only. The word still leads (with no count,
 *  never a made-up one) and the waiting and moving cells keep the track's own numbers. */
export const OlderBundle = {
  name: 'V-11 · a rollup with no waiting yet',
  render: home('rollup word + counts only (before contract F)', (state) => {
    for (const t of state.tracks) if (t.rollup) t.rollup = { word: t.rollup.word, counts: t.rollup.counts };
  }),
  play: async ({ canvasElement }) => {
    const VT = window.VT;
    const t = VT.findTrack(TOP);
    await expect(t.rollup.waiting).toBeUndefined();
    const row = await until(() => homeRow(canvasElement, TOP), 'the top-level row');
    await expect(text(row.querySelector('[data-testid="vt-home-subtree-state"]'))).toBe('Needs you');
    const waiting = row.querySelector('[data-testid="vt-home-waiting"]');
    await expect(waiting.dataset.subtree).toBeUndefined();
    await expect(+waiting.dataset.count).toBe(t.answer.waiting.count);
    await expect(row.querySelector('[data-testid="vt-home-moving"]').dataset.subtree).toBeUndefined();
  },
};

/** A stale parent over a child that moved just now (tycoon's case): the row reads the subtree's word and activity. */
export const StaleParentMovingChild = {
  name: 'V-11 · a stale parent over a moving child',
  render: home('t-busy stale; its subtree working, active 2 min ago', (state) => {
    const p = byId(state, 't-busy');
    p.state = Object.assign({}, p.state, { word: 'stale', why: 'no activity at 2026-10-07 10:00Z (vibe-stall-hours 24)' });
    p.answer.moving = Object.assign({}, p.answer.moving, { word: 'still', worked_s_24h: 0, last_activity: '2026-10-07T10:00:00Z' });
    p.rollup = { word: 'working', counts: { working: 2, stale: 1 }, waiting: { count: 0, blocking: 0 }, worked_s_24h: 0, worked_s_7d: 600, live: 1, last_activity: '2026-10-09T18:58:00Z' };
  }),
  play: async ({ canvasElement }) => {
    const row = await until(() => homeRow(canvasElement, 't-busy'), 'the t-busy row');
    await expect(text(row.querySelector('[data-testid="vt-home-subtree-state"]'))).toBe('Working');
    await expect(row.querySelector('[data-testid="vt-home-subtree-state"]').dataset.own).toBe('stale');
    await expect(text(row.querySelector('[data-testid="vt-home-moving"] small'))).toBe('subtree · 2 min ago');
    await expect(text(row.querySelector('[data-testid="vt-home-moving"] small'))).not.toContain('no activity');
  },
};

/** V-12: the headline as the tiles print it (VT.fmtKpi with headline.format): a percent KPI as "41.3 %", any other to
 *  a precision by its size; never the raw float the bundle holds. */
export const HeadlineFormat = {
  name: 'V-12 · the Home prints a headline as the tiles do',
  render: home('t-claim: a percent headline of 0.412734', (state) => {
    const t = byId(state, 't-claim');
    t.headline = Object.assign({}, t.headline, { value: 0.412734, format: 'percent', unit: 'fraction', delta_7d: 0.0123 });
  }),
  play: async ({ canvasElement }) => {
    const row = await until(() => homeRow(canvasElement, 't-claim'), 'the t-claim row');
    const im = row.querySelector('[data-testid="vt-home-improving"]');
    await expect(text(im.querySelector('.imv'))).toBe('41.3 %');
    await expect(text(im)).not.toContain('0.412734');
    await expect(text(im)).not.toContain('fraction');
    if (im.querySelector('.chg')) await expect(text(im.querySelector('.chg'))).toBe('+1.2 pts · 7 d');
    // fixture-robotics' headline (14.271764440772177 picks/min) as its tile prints it
    const p = homeRow(canvasElement, TOP).querySelector('[data-testid="vt-home-improving"] .imv');
    await expect(text(p)).toBe('14.3 picks/min');
  },
};
