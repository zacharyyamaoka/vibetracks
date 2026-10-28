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
import '@home/issues.js';

// the kit and the .base, from Storybook's static dirs (.storybook/main.js), as vt serve's /vendor and /static serve them
window.VT_KIT_BASE = new URL('/vendor/data-ui/', location.href).href;
window.VT_ISSUES_BASE = new URL('/home-static/issues.base', location.href).href;
const PEEK_KEY = 'data-ui/panel-width/peek:vt-issues-views';

const box = (el) => el.getBoundingClientRect();
const shown = (el) => !!el && box(el).height > 0 && (!el.checkVisibility || el.checkVisibility());
const views = () => window.VT.issues.element();
/** The page over the issues set (or a variant of it), the viewer's choices reset: the Table view, no remembered width. */
const render = (opts = {}) => (args, ctx) => {
  const VT = window.VT;
  VT.issues.reset();
  VT.issues.prefs.view = opts.view || 'Table';
  try { localStorage.removeItem('vt-issues'); localStorage.removeItem(PEEK_KEY); if (opts.width) localStorage.setItem(PEEK_KEY, String(opts.width)); } catch (e) { /* ok */ }
  return page(ctx, (set) => ({ set: opts.variant ? opts.variant(set) : set, route: { name: 'issues', id: null, query: {} } }));
};
/** The list once data-ui drew this story's rows. */
async function drawn(what = 'the issues drawn') {
  return until(() => { const el = views(); return el && el.model && el.model.rows.length && el.querySelector('.dv-view [data-id]') ? el : null; }, what, 20000);
}
const items = () => window.VT.doc.issues.items;
const rowEl = (el, item) => el.querySelector(`.dv-view [data-id="${CSS.escape(`${item.track}/${item.id}`)}"]`);
async function tab(el, name) {
  const t = await until(() => [...el.querySelectorAll('.dv-tab')].find((b) => b.textContent.trim() === name), `the ${name} tab`);
  await userEvent.click(t);
}

export default {
  title: 'Pages/Issues',
  tags: ['autodocs'],
  parameters: { ...PAGE.parameters, ...HOME, data: 'issues', docs: { ...HOME.docs, description: { component: 'PEP 0016, the issue tracker: issues are feedback from reality (a bug, a failure, a regression, a stale producer, a customer, feedback), filed by producers and by vt state itself. One list in data-ui\'s own views, Table and Board, each issue with two computed states: its proof on main (unguarded, red, green watching, closed, regressed) and its work (ready, claimed, in progress, in review, done), held by exactly one agent through a lease that only observed activity renews. The head says how many are solved.' } } },
  beforeEach: () => { const undo = cleanup(); return () => { undo(); if (window.VT.issues) window.VT.issues.reset(); }; },
};

/** The Table: every issue once in vt state's order, its proof and work as vt state put them, the solved count on top. */
export const Table = {
  name: 'Table · every issue, its proof, its work, its holder',
  render: render(),
  play: async ({ canvasElement }) => {
    const el = await drawn();
    const counts = window.VT.doc.issues.counts;
    const head = canvasElement.querySelector('[data-testid="vt-issues-solved"]');
    await expect(head.querySelector('b').textContent).toBe(`${counts.solved} of ${counts.total} solved`);
    await expect([counts.solved, counts.total]).toEqual([1, 8]);
    // one drawn row per issue, in vt state's order (regressed, red, unguarded, green, closed)
    const drawnIds = [...el.querySelectorAll('.dv-view [data-id]')].filter(shown).map((r) => r.dataset.id);
    await expect(drawnIds).toEqual(items().map((x) => `${x.track}/${x.id}`));
    for (const item of items()) {
      const text = rowEl(el, item).textContent;
      await expect(text).toContain(window.VT.issues.PROOF[item.proof.state]);
      await expect(text).toContain(window.VT.issues.WORK[item.work.state]);
      if (item.work.holder) await expect(text).toContain(item.work.holder.name);
    }
    // the sidebar's Issues row: vt state's open count, and it is the page we are on
    const side = canvasElement.querySelector('[data-testid="vt-side-issues"]');
    await expect(side.classList.contains('sel')).toBe(true);
    await expect(side.querySelector('[data-testid="vt-side-issues-open"]').textContent).toBe(String(counts.open));
    await expect(views().view.name).toBe('Table');
  },
};

/** The Board: one column per work state in order, each with vt state's count; every card wears its proof. The view
 *  picked is remembered for this viewer. */
export const Board = {
  name: 'Board · work-state columns, proof on each card, remembered',
  render: render(),
  play: async () => {
    const el = await drawn();
    await tab(el, 'Board');
    const cols = await until(() => { const c = [...el.querySelectorAll('.dv-kanban-col')].filter(shown); return c.length === 5 ? c : null; }, 'five columns');
    const work = window.VT.doc.issues.counts.work;
    const order = ['ready', 'claimed', 'in_progress', 'in_review', 'done'];
    const names = order.map((s) => window.VT.issues.WORK[s]);
    // left to right in the work's order, each holding vt state's count of cards
    await expect(cols.map((c) => box(c).left)).toEqual(cols.map((c) => box(c).left).slice().sort((a, b) => a - b));
    for (let i = 0; i < 5; i++) {
      await expect(cols[i].textContent.trim().startsWith(names[i])).toBe(true);
      await expect(cols[i].querySelectorAll('[data-id]').length).toBe(work[order[i]]);
    }
    // every card wears its proof state, the second dimension
    for (const item of items()) {
      const card = el.querySelector(`.dv-kanban-col [data-id="${CSS.escape(`${item.track}/${item.id}`)}"]`);
      await expect(card.closest('.dv-kanban-col')).toBe(cols[order.indexOf(item.work.state)]);
      await expect(card.textContent).toContain(window.VT.issues.PROOF[item.proof.state]);
    }
    // a narrow list scrolls the board inside its own box (data-ui's 200 px columns are its minimum); the page itself
    // never scrolls sideways
    await expect(document.documentElement.scrollWidth).toBeLessThanOrEqual(window.innerWidth);
    await until(() => JSON.parse(localStorage.getItem('vt-issues') || '{}').view === 'Board', 'the view remembered');
    await expect(window.VT.issues.prefs.view).toBe('Board');
  },
};

/** One issue's detail: data-ui's side peek, docked beside the list, with the proof and why, the test's result on main,
 *  the spec item, the work, the one holder and its lease. Its edge resizes (keyboard here: 16 px a press) and the width
 *  is remembered under data-ui's own key. */
export const Detail = {
  name: 'Detail · proof, spec items and tests, holder; the peek resizes and remembers',
  render: render(),
  play: async () => {
    const el = await drawn();
    const item = items().find((x) => x.id === 'login:timeout-on-slow-network');
    await userEvent.click(rowEl(el, item).querySelector('td, [role="cell"]') || rowEl(el, item));
    const peek = await until(() => { const p = el.querySelector('.dv-peek'); return shown(p) && p.textContent.includes(item.title) ? p : null; }, 'the peek');
    const text = peek.textContent;
    for (const want of ['Red', item.proof.why, 'test_retries_on_slow_network fails at e5f6a7b', 'APP-003', 'In progress',
      item.work.holder.name, 'epoch 1 · acquired 16:30 · renewed 17:40 · expires 18:10 UTC']) {
      await expect(text).toContain(want);
    }
    // docked beside the list from 1000 px of list (issues.base, open.splitAt), an overlay below that: data-ui's rule,
    // read against the width the list has here; either way the peek stays inside the list's box
    await expect(el.classList.contains('dv-split')).toBe(box(el).width >= 1000);
    await expect(box(peek).right).toBeLessThanOrEqual(box(el).right + 0.5);
    // data-ui shows the handle once the peek is laid out (CONTRACT §11: it hides while its panel is hidden)
    const handle = await until(() => { const h = el.querySelector('.dv-splitter'); return shown(h) ? h : null; }, "the peek's drag handle");
    const before = box(peek).width;
    handle.focus();
    await userEvent.keyboard('{ArrowLeft}{ArrowLeft}');
    await until(() => box(peek).width >= before + 31, 'the peek 32 px wider');
    await expect(Math.round(box(peek).width - before)).toBe(32);
    await until(() => Number(localStorage.getItem(PEEK_KEY)) === Math.round(box(peek).width), 'the width remembered');
  },
};

/** A width this viewer dragged before comes back with the peek. */
export const RememberedWidth = {
  name: 'Detail · a remembered peek width comes back',
  render: render({ width: 620 }),
  play: async () => {
    const el = await drawn();
    const item = items()[0];
    await userEvent.click(rowEl(el, item).querySelector('td, [role="cell"]') || rowEl(el, item));
    const peek = await until(() => { const p = el.querySelector('.dv-peek'); return shown(p) ? p : null; }, 'the peek');
    await until(() => Math.abs(box(peek).width - 620) <= 1, 'the remembered 620 px');
  },
};

/** No issue in the bundle: one plain sentence says where issues come from; the sidebar row carries no count. */
export const Empty = {
  name: 'Empty · no issue yet',
  render: render({ variant: (set) => { const doc = clone(set.doc); delete doc.issues; return derive(set, { 'state.json': doc }, 'state.json with no issues'); } }),
  play: async ({ canvasElement }) => {
    const empty = await until(() => canvasElement.querySelector('[data-testid="vt-issues-empty"]'), 'the empty line');
    await expect(empty.textContent).toContain('issues.jsonl');
    await expect(canvasElement.querySelector('[data-testid="vt-issues-slot"]')).toBeNull();
    await expect(canvasElement.querySelector('[data-testid="vt-side-issues-open"]')).toBeNull();
  },
};
