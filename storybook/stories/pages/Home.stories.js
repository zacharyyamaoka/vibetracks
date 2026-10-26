// views.js: the Home (docs/VIEWS.md, "Home"): the Linear ledger in four views (Rows, Table, Board, Cards) behind
// Display, every row answering PEP 0010's question in three parts (moving: the 7-day spin strip; improving: the headline
// and its 7-day change; waiting: its own count), under the decisions strip, with the sidebar beside it. Every number is
// the bundle's: the plays measure what the page drew against state.json and the track files it was given.
import { expect } from 'storybook/test';
import { debugShot } from '../../lib/spec-debug.js';
import { page, until, HOME } from '../_shared/page.js';
import { PAGE, PHONE } from '../_shared/layers.js';

const tracksIn = () => window.VT.doc.tracks.length;   // state.json's tracks, every level of the tree
const active = (t) => t.state.word !== 'done' && t.state.word !== 'archived';
const box = (el) => el.getBoundingClientRect();
const row = (root, id) => root.querySelector(`[data-testid="vt-home-track"][data-track-id="${id}"]`);
/** The args are the viewer's Display settings (VT.S), the same object the home keeps in localStorage. */
const render = ({ view, group, order, tabset, subs, ended, display }, ctx) =>
  page(ctx, { route: { name: 'home' }, prefs: { view, group, order, tabset, subs, ended }, pop: display ? 'display' : null });

export default {
  title: 'Pages/Home',
  tags: ['autodocs'],
  parameters: { ...PAGE.parameters, ...HOME, docs: { ...HOME.docs, description: { component: 'The home: every track, every level of the tree, in one ledger, with the sidebar beside it. '
    + 'Each row answers the one question in three parts, all read from the bundle: moving (agent time per day for 7 days, a mark on the day a producer wrote), improving (the headline and its 7-day change, or vt state\'s reason there is none), waiting (its own count). '
    + 'The decisions strip on top lists the tracks waiting on you, one line each, and opens Review. Four views over the same document (Rows, Table, Board, Cards) behind Display.' } } },
  argTypes: {
    view: { control: 'inline-radio', options: ['rows', 'table', 'board', 'cards'], description: 'VT.S.view' },
    group: { control: 'inline-radio', options: ['tree', 'health', 'state', 'none'], description: 'VT.S.group: Grouping' },
    order: { control: 'inline-radio', options: ['attention', 'recent', 'name'], description: 'VT.S.order: attention ranks needs-you, error and stale first' },
    tabset: { control: 'inline-radio', options: ['active', 'done', 'all'], description: 'VT.S.tabset: active tracks, finished ones, or all' },
    subs: { control: 'boolean', description: 'VT.S.subs: list each track\'s sessions under it' },
    ended: { control: 'boolean', description: 'VT.S.ended: include ended sessions' },
    display: { control: 'boolean', description: 'The Display popover open' },
  },
  args: { view: 'rows', group: 'tree', order: 'attention', tabset: 'all', subs: false, ended: false, display: false },
  render,
};

export const Rows = {
  tags: ['proves:VT-017', 'proves:VT-018'],
  parameters: { proves: { 'VT-017': 'Rows draws one row per track on one grid: every row\'s State cell starts at the same x', 'VT-018': 'The Rows view lists every track of the fixture' } },
  // debugShot: in a spec run's debug mode the story's screenshot goes to its test peek (storybook/lib/spec-debug.js)
  play: debugShot(async ({ canvasElement }) => {
    const rows = canvasElement.querySelectorAll('[data-testid="vt-home-track"]');
    await expect(rows.length).toBe(tracksIn());
    // one grid: the answer columns and the State column each start on one pixel column, at every depth
    for (const col of ['c-moving', 'c-improving', 'c-waiting', 'c-state']) {
      const lefts = new Set([...canvasElement.querySelectorAll(`[data-testid="vt-home-track"] .${col}`)].map((c) => Math.round(box(c).left)));
      await expect(lefts.size, col).toBe(1);
    }
  }),
};

/** MOVING: each row's spin strip is drawn from its track file's worked_daily: a day with agent time has a bar taller
 *  than a day without, and the mark sits on the day of the last producer write. */
export const Moving = {
  name: 'Moving · the 7-day spin strip',
  play: async ({ canvasElement }) => {
    const VT = window.VT;
    await until(() => canvasElement.querySelectorAll('[data-testid="vt-spin"][data-state="ready"]').length === tracksIn(), 'every strip drawn from its track file');
    for (const t of VT.doc.tracks) {
      const days = VT.B.track(t.id).data.worked_daily;
      const bars = [...row(canvasElement, t.id).querySelectorAll('[data-day]')];
      await expect(bars.map((g) => g.dataset.day), t.id).toEqual(days.map((d) => d.date));
      for (const g of bars) {
        const h = box(g.querySelector('.spin-bar')).height;
        if (+g.dataset.s > 0) await expect(h, `${t.id} ${g.dataset.day}`).toBeGreaterThan(1.5);
        else await expect(h, `${t.id} ${g.dataset.day}`).toBeLessThanOrEqual(1.01);
      }
    }
    // t-claim's producer last wrote on Oct 8: its strip carries the mark over that day, and only there
    const claim = row(canvasElement, 't-claim');
    const mark = claim.querySelector('[data-testid="vt-spin-write"]');
    await expect(mark.closest('[data-day]').dataset.day).toBe(VT.findTrack('t-claim').last_producer_write.slice(0, 10));
  },
};

/** IMPROVING and WAITING: the headline as vt state gave it (or its reason there is none), and each track's own count. */
export const ImprovingAndWaiting = {
  name: 'Improving and waiting',
  play: async ({ canvasElement }) => {
    const VT = window.VT;
    for (const t of VT.doc.tracks) {
      const im = row(canvasElement, t.id).querySelector('[data-testid="vt-home-improving"]');
      await expect(box(im).width, t.id).toBeGreaterThan(0);
      // V-12: printed as the tiles print it (the headline's format), never the raw float
      if (t.headline) await expect(im.textContent, t.id).toContain(VT.fmtKpi(t.headline.value, { format: t.headline.format || null }));
      else await expect(im.textContent, t.id).toContain(t.answer.improving.why);
      await expect(im.dataset.word, t.id).toBe(t.answer.improving.word || 'none');
      const w = row(canvasElement, t.id).querySelector('[data-testid="vt-home-waiting"]');
      // V-11: a row with sub-tracks says its subtree's waiting (state.json's rollup.waiting) when the bundle carries it
      const sub = (t.children || []).length && t.rollup && t.rollup.waiting ? t.rollup.waiting : null;
      await expect(+w.dataset.count, t.id).toBe(sub ? sub.count : t.answer.waiting.count);
    }
    // a waiting count opens that track's Review
    await expect(row(canvasElement, 't-needs').querySelector('[data-testid="vt-home-waiting"]').getAttribute('href')).toBe('#/review?track=t-needs');
  },
};

/** The decisions strip: one line per waiting track (its own count, its first ask), blocking first; no total. */
export const DecisionsStrip = {
  name: 'Decisions strip',
  play: async ({ canvasElement }) => {
    const VT = window.VT;
    const strip = canvasElement.querySelector('[data-testid="vt-decisions"]');
    const lines = [...strip.querySelectorAll('[data-testid="vt-decision"]')];
    const waiting = VT.doc.tracks.filter((t) => active(t) && t.answer.waiting.count > 0);
    await expect(lines.map((l) => l.dataset.trackId).sort()).toEqual(waiting.map((t) => t.id).sort());
    await expect(lines[0].dataset.trackId).toBe('t-needs');                       // the one blocking track leads
    await expect(lines[0].dataset.group).toBe('blocking');
    await expect(lines[0].textContent).toContain('Which gripper for the first real pick?');   // its file's first ask
    // WHY no digit in the head: vt state computes no total across tracks and the page sums none (P6)
    await expect(/\d/.test(strip.querySelector('.dshead').textContent)).toBe(false);
    // the strip sits over the ledger, every line inside it
    const s = box(strip), tree = box(canvasElement.querySelector('[data-testid="vt-home-tree"]'));
    await expect(s.bottom).toBeLessThanOrEqual(tree.top);
    for (const l of lines) { const b = box(l); await expect(b.height).toBeGreaterThan(20); await expect(b.left).toBeGreaterThanOrEqual(s.left); await expect(b.right).toBeLessThanOrEqual(s.right + 0.5); }
  },
};
export const Table = { args: { view: 'table' } };
export const Board = {
  tags: ['proves:VT-018'],
  parameters: { proves: { 'VT-018': 'The Board view draws the board with one lane per top-level track' } },
  args: { view: 'board' },
  play: async ({ canvasElement }) => {
    await expect(canvasElement.querySelector('[data-testid="vt-home-board"]')).not.toBeNull();
    await expect(canvasElement.querySelectorAll('[data-testid="vt-home-lane"]').length).toBeGreaterThan(0);
  },
};
export const Cards = { args: { view: 'cards' } };
/** The Display popover open over Rows (views.js#displayPop). */
export const DisplayPopover = {
  tags: ['proves:VT-018'],
  parameters: { proves: { 'VT-018': 'The Display button opens its popover over the page' } },
  name: 'Display popover',
  args: { display: true },
  play: async ({ canvasElement }) => {
    await expect(canvasElement.querySelector('[data-testid="vt-home-display"]')).not.toBeNull();
  },
};
/** Sessions listed under their tracks. */
export const WithSessions = { name: 'Rows with sessions', args: { subs: true } };
/** At 390 px the sidebar becomes a drawer behind the menu button; a row keeps its name and state, the strip its asks. */
export const Phone = {
  name: 'Phone · 390',
  ...PHONE,
  play: async ({ canvasElement }) => {
    await expect(document.documentElement.scrollWidth).toBeLessThanOrEqual(document.documentElement.clientWidth);
    const r = row(canvasElement, 't-needs');
    await expect(box(r.querySelector('.c-state')).width).toBeGreaterThan(0);
    await expect(box(r.querySelector('.c-moving')).width).toBe(0);
  },
};
