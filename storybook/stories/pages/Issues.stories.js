// PEP 0016: the issue tracker. One list of every issue state.json carries, in data-ui's own views (static/issues.base):
// Table and Board, switched by data-ui's view tabs; a row opens data-ui's side peek with the issue's proof, its spec
// items and tests on main, and its holder. The data is storybook/fixtures/bundle-issues, vt state over fixtures/issues
// (one track with an issue of every kind, proof state and work state, and two agents' leases). Each play MEASURES what
// was drawn against that state.json: rows, badges, columns and their order, the peek's width as it is dragged and
// remembered, never DOM presence alone. Synthetic data only.
import { expect, userEvent } from 'storybook/test';
import { page, derive, clone, until, HOME } from '../_shared/page.js';
import { PAGE } from '../_shared/layers.js';
import { cleanup } from '../patterns/_tabs.js';
import '@home/tabs.css';
import '@home/keep.js';
import '@home/issues.css';
import '@home/feedback.css';
import '@home/media.js';
import '@home/feedback.js';
import '@home/issues.js';

// the kit and the .base, from Storybook's static dirs (.storybook/main.js), as vt serve's /vendor and /static serve them
window.VT_KIT_BASE = new URL('/vendor/data-ui/', location.href).href;
window.VT_FEEDBACK_BASE = new URL('/home-static/feedback.base', location.href).href;
const PEEK_KEY = 'data-ui/panel-width/peek:vt-issues-views';

const box = (el) => el.getBoundingClientRect();
const shown = (el) => !!el && box(el).height > 0 && (!el.checkVisibility || el.checkVisibility());
const views = () => window.VT.issues.element();
/** The page over the issues set (or a variant of it), the viewer's choices reset: no remembered width. */
const render = (opts = {}) => (args, ctx) => {
  const VT = window.VT;
  VT.feedback.reset();
  try { localStorage.removeItem(PEEK_KEY); if (opts.width) localStorage.setItem(PEEK_KEY, String(opts.width)); } catch (e) { /* private window */ }
  return page(ctx, (set) => ({ set: opts.variant ? opts.variant(set) : set, route: { name: 'issues', id: null, query: {} } }));
};
/** The list once data-ui drew this story's rows. */
async function drawn(what = 'the sheet drawn') {
  return until(() => { const el = views(); return el && el.model && el.model.rows.length && el.querySelector('.dv-view [data-id]') ? el : null; }, what);
}
const items = () => window.VT.doc.issues.items;
const rowEl = (el, item) => el.querySelector(`.dv-view [data-id="${CSS.escape(item.id)}"]`);
async function tab(el, name) {
  const t = await until(() => [...el.querySelectorAll('.dv-tab')].find((b) => b.dataset.name === name), `the ${name} tab`);
  await userEvent.click(t);
}

export default {
  title: 'Pages/Issues',
  tags: ['autodocs'],
  parameters: { ...PAGE.parameters, ...HOME, data: 'issues', docs: { ...HOME.docs, description: { component: 'PEP 0016, the issue tracker: issues are feedback from reality (a bug, a failure, a regression, a stale producer, a customer, feedback), filed by producers and by vt state itself. One list in data-ui\'s own views, Table and Board, each issue with two computed states: its proof on main (unguarded, red, green watching, closed, regressed) and its work (ready, claimed, in progress, in review, done), held by exactly one agent through a lease that only observed activity renews. The head says how many are solved.' } } },
  beforeEach: () => { const undo = cleanup(); return () => { undo(); if (window.VT.feedback) window.VT.feedback.reset(); }; },
};

/** The whole registry: every row once, newest first, the solved count on top; a tab of Home, its address #/feedback. */
export const Table = {
  name: 'Table · every row, newest first, a tab of Home',
  render: render(),
  play: async ({ canvasElement }) => {
    const el = await drawn();
    const counts = window.VT.doc.issues.counts;
    const head = canvasElement.querySelector('[data-testid="vt-issues-solved"]');
    await expect(head.querySelector('b').textContent).toBe(`${counts.solved} of ${counts.total} solved`);
    await expect([counts.solved, counts.total]).toEqual([1, 8]);
    await expect(el.model.rows.map((r) => r.row).slice().sort()).toEqual(items().map((x) => x.id).sort());
    await expect(el.model.rows.map((r) => r.added.value)).toEqual(el.model.rows.map((r) => r.added.value).slice().sort().reverse());
    for (const item of items().slice(0, 3)) await expect(rowEl(el, item).textContent).toContain(window.VT.feedback.rowsOf(window.VT.doc, null).find((x) => x.id === item.id).status);
    await expect(canvasElement.querySelector('[data-testid="vt-home-tab-feedback"]').getAttribute('aria-selected')).toBe('true');
    await expect(canvasElement.querySelector('[data-testid="vt-home-tab-tracks"]').getAttribute('href')).toBe('#/');
    const side = canvasElement.querySelector('[data-testid="vt-side-issues"]');
    await expect(side.classList.contains('sel')).toBe(true);
    await expect(side.querySelector('[data-testid="vt-side-issues-open"]').textContent).toBe(String(counts.open));
    await expect(document.documentElement.scrollWidth).toBeLessThanOrEqual(window.innerWidth);
  },
};

/** The board: one column per work state, left to right, each card on its own state's column. Nothing moves a row: both states are computed. */
export const Board = {
  name: 'Board · work-state columns, proof on each card',
  render: render(),
  play: async () => {
    const el = await drawn();
    await tab(el, 'Board');
    const names = ['Ready', 'Claimed', 'In progress', 'In review', 'Done'];
    const order = ['ready', 'claimed', 'in_progress', 'in_review', 'done'];
    const cols = await until(() => { const c = [...el.querySelectorAll('.dv-kanban-col')].filter(shown); return c.length === 5 ? c : null; }, 'five columns');
    for (let i = 0; i < 5; i += 1) await expect(cols[i].textContent.trim().startsWith(names[i])).toBe(true);
    for (const item of items()) await expect(rowEl(el, item).closest('.dv-kanban-col')).toBe(cols[order.indexOf(item.work.state)]);
    await expect(document.documentElement.scrollWidth).toBeLessThanOrEqual(window.innerWidth);
  },
};

/** The panel beside the list: docked, dragged 32 px wider with its handle, the width remembered. */
export const Detail = {
  name: 'Detail · the row in a side panel that resizes and remembers',
  render: render(),
  play: async () => {
    const el = await drawn();
    const item = items()[0];
    await userEvent.click(rowEl(el, item).querySelector('td[data-col="status"]'));
    const peek = await until(() => { const p = el.querySelector('.dv-peek'); return shown(p) && p.textContent.includes(item.id === p.dataset.id ? item.id : item.title) ? p : null; }, 'the panel');
    await expect(el.classList.contains('dv-split')).toBe(box(el).width >= 1000);
    await expect(box(peek).right).toBeLessThanOrEqual(box(el).right + 0.5);
    const handle = await until(() => { const h = el.querySelector('.dv-splitter'); return shown(h) ? h : null; }, "the panel's drag handle");
    const before = box(peek).width;
    handle.focus();
    await userEvent.keyboard('{ArrowLeft}{ArrowLeft}');
    await until(() => box(peek).width >= before + 31, 'the panel 32 px wider');
    await expect(Math.round(box(peek).width - before)).toBe(32);
    await until(() => Number(localStorage.getItem(PEEK_KEY)) === Math.round(box(peek).width), 'the width remembered');
  },
};

/** A remembered width comes back on the next visit. */
export const RememberedWidth = {
  name: 'Detail · a remembered panel width comes back',
  render: render({ width: 620 }),
  play: async () => {
    const el = await drawn();
    await userEvent.click(rowEl(el, items()[0]).querySelector('td[data-col="status"]'));
    const peek = await until(() => { const p = el.querySelector('.dv-peek'); return shown(p) ? p : null; }, 'the panel');
    await until(() => Math.abs(box(peek).width - 620) <= 1, 'the remembered 620 px');
  },
};

/** No row at all: the page says how one comes to be. */
export const Empty = {
  name: 'Empty · no feedback yet',
  render: render({ variant: (set) => { const doc = clone(set.doc); delete doc.issues; return derive(set, { 'state.json': doc }, 'state.json with no issues'); } }),
  play: async ({ canvasElement }) => {
    const empty = await until(() => canvasElement.querySelector('[data-testid="vt-issues-empty"]'), 'the empty line');
    await expect(empty.textContent).toContain('issues.jsonl');
    await expect(canvasElement.querySelector('[data-testid="vt-issues-slot"]')).toBeNull();
    await expect(canvasElement.querySelector('[data-testid="vt-side-issues-open"]')).toBeNull();
  },
};
