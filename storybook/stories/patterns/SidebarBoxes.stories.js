// boxes.js over sidebar.js (PEP 0024, PEP 0027): the sidebar when Vibe Tracks' own tree file lists boxes, with Claude's
// ··· menu (Open in › | Pin P, Mark as unread U, Rename R, Fork F | Move up/down, Move to section › | Pause Z, Archive A,
// Delete D), a paused row's look, Claude's view menu (Group by, Sort by, Show | New section | Reset, View all), and the
// drag, Headless Tree's (PEP 0030: vendor/headless-tree, served here at /vendor as vt serve serves it).
// GET tree.json is answered here from a small tree of six boxes, and act/tree's pause / resume from the same object, so
// the page's own code runs end to end; a move is only recorded (the tree stays as it was); nothing is sent anywhere.
import { expect, userEvent } from 'storybook/test';
import '@home/boxes.css';
import '@home/boxtree.js';
import '@home/boxpage.js';
import '@home/boxes.js';
import { PART, live, fixtureSet, useFixture, until } from '../_shared/parts.js';

const BOX = { tree: null, n: 0, moves: [] };
// WHY answered here for every story: a story that never sets a tree must read none (404), as on a machine with no file
const realFetch = window.fetch.bind(window);
window.fetch = (url, opts) => (url === 'tree.json'
  ? Promise.resolve(BOX.tree ? new Response(JSON.stringify(BOX.tree), { status: 200, headers: { 'Content-Type': 'application/json' } }) : new Response('{}', { status: 404 }))
  : realFetch(url, opts));

const box = (id, title, word, updated, parent = null) => ({ id, path: `~/${id}`, folder: `/home/someone/${id}`, parent, label: null,
  section: null, archived: false, pinned: false, title, state: { word, why: `status.json says ${word}` }, updated, created: updated,
  site: true, site_version: 1, agents_working: 0, waits: 0, problem: null, paused: null, repo_url: null });
function tree() {
  return { schema: 'vt-tree/1', pinned: [], sections: [], problems: [], openers: ['vscode'], version: `v${++BOX.n}`, tracks: [
    box('heron_agent', 'Heron Agent', 'idle', '2026-10-05T10:00:00Z'),
    box('petrel_agent', 'Petrel Agent', 'needs_you', '2026-10-08T10:00:00Z', 'heron_agent'),
    box('plover_agent', 'Plover Agent', 'working', '2026-10-07T10:00:00Z', 'heron_agent'),
    box('kestrel_agent', 'Kestrel Agent', 'idle', '2026-10-09T10:00:00Z'),
    box('avocet_agent', 'Avocet Agent', 'done', '2026-10-01T10:00:00Z'),
    box('dunlin_agent', 'Dunlin Agent', 'working', '2026-10-06T10:00:00Z'),
  ] };
}
/** act/tree as core.boxes.apply answers it, for the two ops these stories press: one record on the status list. */
function act(verb, body) {
  const t = BOX.tree && BOX.tree.tracks.find((x) => x.id === body.id);
  if (verb === 'tree' && body.op === 'move') { BOX.moves.push(body); return Promise.resolve({ ok: true, status: 202, body: { ok: true, id: body.id } }); }
  if (verb !== 'tree' || !t || !['pause', 'resume'].includes(body.op)) return Promise.resolve({ ok: false, status: 501, body: { error: 'not in this story' } });
  t.paused = body.op === 'pause' ? { at: '2026-10-09T19:00:00Z', status: 'paused', by: { person: 'owner@example.com', via: 'page' } } : null;
  BOX.tree.version = `v${++BOX.n}`;
  return Promise.resolve({ ok: true, status: 202, body: { ok: true, id: t.id, said: `${body.op}d ${t.id}` } });
}

function render(args, ctx) {
  const VT = window.VT;
  const set = fixtureSet(ctx.globals);
  useFixture(set);
  VT.B.actHook = act;
  VT.S.tree = {};
  VT.S.boxView = Object.assign({}, args.view);
  VT.S.boxArchived = false;
  VT.pop = null;
  BOX.tree = tree();
  if (args.sections) {
    BOX.tree.sections = ['BAM', 'Personal'];
    BOX.tree.tracks[0].section = 'BAM';
    BOX.tree.tracks[3].section = 'Personal';
    BOX.tree.tracks[5].section = 'Personal';
    if (args.sections === 'all') BOX.tree.tracks[4].section = 'Personal';
  }
  BOX.moves = [];
  const root = live(() => VT.ui.sidebar({ doc: set.doc, route: { name: 'home' }, width: 288, folded: VT.S.tree, menu: VT.pop === 'rowmenu' && VT.rowMenu ? VT.rowMenu.key : null })
    + (VT.pop ? VT.pages.sidebar.overlay(VT.pop) : ''), { bare: true });
  root.style.minHeight = '640px';
  VT.boxes.refresh();
  return root;
}

export default {
  title: 'Patterns/Sidebar over boxes',
  tags: ['autodocs'],
  parameters: { ...PART, layout: 'fullscreen', a11y: { test: 'error', config: { rules: [{ id: 'color-contrast', enabled: false }, { id: 'aria-required-children', enabled: false }] } },
    docs: { description: { component: 'The sidebar when the tree file lists boxes (PEP 0024): Claude\'s ··· menu item for item, a paused row (the pause glyph where the status dot sits, at the row\'s right end, and a muted title), and Claude\'s view menu: Group by, Sort by, Show (PEP 0027).' } } },
  args: { view: {} },
  render,
  // WHY: the next story in this frame must read no tree file
  beforeEach: () => () => { BOX.tree = null; window.VT.boxes.refresh(); },
};

const rowOf = (root, id) => root.querySelector(`[data-testid="vt-side-track"][data-track-id="${id}"]`);
const shownIds = (root) => [...root.querySelectorAll('[data-testid="vt-side-track"]')].map((r) => r.dataset.trackId);
const menuItems = (root, testid) => [...root.querySelectorAll(`[data-testid="${testid}"] > *`)]
  .map((el) => (el.getAttribute('role') === 'separator' ? '|' : el.querySelector('.ml').textContent + (el.dataset.key ? ` ${el.dataset.key}` : '')));
async function openRowMenu(root, id) {
  await until(() => rowOf(root, id), `the row of ${id}`);
  await userEvent.click(rowOf(root, id).querySelector('[data-testid="vt-side-more"]'));
  return until(() => root.querySelector('[data-testid="vt-side-rowmenu"]'), 'the ··· menu');
}

/** Claude's ··· menu (Zach's screenshot, Nov 24), with Pause Z before Archive (vibetracks_agent PEP 0002). */
export const RowMenu = {
  name: '··· menu · Claude\'s items, order, letters and separators',
  play: async ({ canvasElement }) => {
    await openRowMenu(canvasElement, 'kestrel_agent');
    const rename = window.VT.canRename() ? ['Rename R'] : [];
    await expect(menuItems(canvasElement, 'vt-side-rowmenu')).toEqual(['Open in', '|', 'Pin P', 'Mark as unread U', ...rename, 'Fork F', '|',
      'Move up', 'Move down', 'Move to section', '|', 'Pause Z', 'Archive A', 'Delete D']);
    await expect(canvasElement.querySelector('[data-testid="vt-side-rowmenu"] .mi.danger .ml').textContent).toBe('Delete');
    await expect(canvasElement.querySelectorAll('[data-testid="vt-side-rowmenu"] svg').length).toBe(0);
  },
};
/** The first row has no Move up; a child's menu moves it among its siblings. */
export const FirstRow = {
  name: '··· menu · no Move up on the first row',
  play: async ({ canvasElement }) => {
    await openRowMenu(canvasElement, 'heron_agent');
    const items = menuItems(canvasElement, 'vt-side-rowmenu');
    await expect(items).not.toContain('Move up');
    await expect(items).toContain('Move down');
  },
};
/** Z pauses: the row wears two bars in its dot's place (the row's right end) and a muted title; the menu then reads
 *  Resume, and Z resumes. */
export const PauseResume = {
  name: 'Pause Z · a paused row, then Resume Z',
  play: async ({ canvasElement }) => {
    await openRowMenu(canvasElement, 'plover_agent');
    await userEvent.keyboard('z');
    const glyph = await until(() => rowOf(canvasElement, 'plover_agent') && rowOf(canvasElement, 'plover_agent').querySelector('[data-testid="vt-side-paused"] svg[aria-label="Paused"]'), 'the pause glyph');
    const row = rowOf(canvasElement, 'plover_agent');
    await expect(row.querySelector('.tail .sd i')).toBeNull();
    await expect(glyph.closest('.tail')).not.toBeNull();
    const bars = [...glyph.querySelectorAll('rect')].map((r) => r.getBoundingClientRect());
    await expect(bars.length).toBe(2);
    await expect(bars[0].height).toBeGreaterThan(bars[0].width * 1.6);
    const title = row.querySelector('.t'), other = rowOf(canvasElement, 'dunlin_agent').querySelector('.t');
    await expect(getComputedStyle(title).color).not.toBe(getComputedStyle(other).color);
    await expect(row.getAttribute('title')).toMatch(/^Paused by owner@example\.com from the page/);
    await openRowMenu(canvasElement, 'plover_agent');
    await expect(menuItems(canvasElement, 'vt-side-rowmenu')).toContain('Resume Z');
    await userEvent.keyboard('z');
    await until(() => (rowOf(canvasElement, 'plover_agent').querySelector('[data-testid="vt-side-paused"]') ? null : true), 'the dot back');
    await expect(rowOf(canvasElement, 'plover_agent').querySelector('.tail .sd i')).not.toBeNull();
  },
};
/** U flips Mark as unread / Mark as read (this viewer's blue dot). */
export const MarkUnread = {
  name: 'Mark as unread U · the blue dot, then Mark as read',
  play: async ({ canvasElement }) => {
    await openRowMenu(canvasElement, 'kestrel_agent');
    await userEvent.keyboard('u');
    await until(() => rowOf(canvasElement, 'kestrel_agent').dataset.dot === 'ready' || null, 'the unread dot');
    await openRowMenu(canvasElement, 'kestrel_agent');
    await expect(menuItems(canvasElement, 'vt-side-rowmenu')).toContain('Mark as read U');
    await userEvent.keyboard('u');
    await until(() => rowOf(canvasElement, 'kestrel_agent').dataset.dot === 'idle' || null, 'read again');
  },
};
/** Claude's view menu: its entries, each submenu's pick on the right, the defaults (today's tree). */
export const ViewMenu = {
  name: 'View menu · Group by, Sort by, Show, New section, Reset, View all',
  play: async ({ canvasElement }) => {
    await until(() => rowOf(canvasElement, 'heron_agent'), 'the rows');
    await expect(shownIds(canvasElement)).toEqual(['heron_agent', 'petrel_agent', 'plover_agent', 'kestrel_agent', 'avocet_agent', 'dunlin_agent']);
    await userEvent.click(canvasElement.querySelector('[data-act="boxviewmenu"]'));
    const menu = await until(() => canvasElement.querySelector('[data-testid="vt-box-viewmenu"]'), 'the view menu');
    await expect(menuItems(canvasElement, 'vt-box-viewmenu')).toEqual(['Group by', 'Sort by', 'Show', '|', 'New section', '|', 'Reset to defaults', 'View all']);
    await expect([...menu.querySelectorAll('.mval')].map((v) => v.textContent)).toEqual(['Parent', 'Manual']);
    // WHY a real move first (boxes.js `movedSince`, main 08e9588): a menu answers hovering only once the pointer has
    // moved since it opened, so a submenu never opens under a still pointer; user-event's hover sends no movement
    document.dispatchEvent(new PointerEvent('pointermove', { bubbles: true, movementX: 4, movementY: 1 }));
    await userEvent.hover(menu.querySelector('[data-viewsub="group"]'));
    const sub = await until(() => canvasElement.querySelector('[data-testid="vt-box-view-group"]'), 'Group by ›');
    await expect([...sub.querySelectorAll('.ml')].map((x) => x.textContent)).toEqual(['None', 'Parent', 'State']);
    await expect(sub.querySelector('[aria-checked="true"] .ml').textContent).toBe('Parent');
  },
};
/** Group by None + Sort by Last updated: every track flat, newest first (Zach, Nov 24: "all of them flat shorted by recent"). */
export const FlatByRecent = {
  name: 'Group by None, Sort by Last updated · flat, newest first',
  args: { view: { group: 'none', sort: 'updated' } },
  play: async ({ canvasElement }) => {
    await until(() => rowOf(canvasElement, 'heron_agent'), 'the rows');
    await expect(shownIds(canvasElement)).toEqual(['kestrel_agent', 'petrel_agent', 'plover_agent', 'dunlin_agent', 'heron_agent', 'avocet_agent']);
    const xs = new Set([...canvasElement.querySelectorAll('[data-testid="vt-side-track"] .t')].map((t) => Math.round(t.getBoundingClientRect().left)));
    await expect(xs.size).toBe(1);
    await openRowMenu(canvasElement, 'plover_agent');
    await expect(menuItems(canvasElement, 'vt-side-rowmenu')).not.toContain('Move up');
  },
};
/** Group by State: a header per state word, each track under its own. */
export const ByState = {
  name: 'Group by State · under the state words',
  args: { view: { group: 'state', sort: 'name' } },
  play: async ({ canvasElement }) => {
    await until(() => rowOf(canvasElement, 'heron_agent'), 'the rows');
    const heads = [...canvasElement.querySelectorAll('[data-key^="state:"] .boxsech')].map((h) => h.textContent);
    await expect(heads).toEqual(['Blocked', 'Working', 'Idle', 'Done']);
    await expect(shownIds(canvasElement)).toEqual(['petrel_agent', 'dunlin_agent', 'plover_agent', 'heron_agent', 'kestrel_agent', 'avocet_agent']);
  },
};
/** Every track in a named section, none pinned (Zach's tree since Nov 25, BAM and Personal): no empty Tracks header above
 *  the first section; the view button sits on that section's header instead; a track still drags back out to the tree. */
export const AllInSections = {
  name: 'Sections · every track in one: no empty Tracks header, the view button on the first section',
  args: { sections: 'all' },
  play: async ({ canvasElement }) => {
    const root = canvasElement;
    await until(() => (rowOf(root, 'heron_agent') && rowOf(root, 'heron_agent').draggable) || null, 'Headless Tree on the rows');
    await expect(root.querySelector('[data-testid="vt-side-tracks-header"]')).toBeNull();
    const heads = [...root.querySelectorAll('.boxsec')];
    await expect(heads.map((h) => h.querySelector('.boxsech').textContent)).toEqual(['BAM', 'Personal']);
    await expect(root.querySelectorAll('[data-act="boxviewmenu"]').length).toBe(1);
    await expect(heads[0].querySelector('[data-act="boxviewmenu"]')).not.toBeNull();
    await expect(heads[0].querySelector('[data-act="boxsectionremove"]')).not.toBeNull();
    // measured: nothing drawn between the top of the list and BAM's header but the zero-height drop line
    const list = root.querySelector('[data-testid="vt-home-sidebar"] .side-list');
    const drop = root.querySelector('.box-drop-inline[data-box-heading="tracks"]');
    await expect(drop).not.toBeNull();
    await expect(drop.getBoundingClientRect().height).toBe(0);
    await expect(heads[0].getBoundingClientRect().top - list.getBoundingClientRect().top).toBeLessThanOrEqual(1);
    await userEvent.click(heads[0].querySelector('[data-act="boxviewmenu"]'));
    await until(() => root.querySelector('[data-testid="vt-box-viewmenu"]'), 'the view menu from BAM\'s header');
    await userEvent.keyboard('{Escape}');
    // the drop line opens while a row drags, and a drop on it puts the track back in the tree, out of its section
    const from = rowOf(root, 'kestrel_agent'), dt = new DataTransfer();
    const fire = (el, type, x, y) => el.dispatchEvent(new DragEvent(type, { bubbles: true, cancelable: true, composed: true, dataTransfer: dt, clientX: x, clientY: y }));
    const a = from.getBoundingClientRect();
    fire(from, 'dragstart', a.left + 60, a.top + a.height / 2);
    // read again: the view menu's open and close re-rendered the sidebar, so the line found above has left the page
    const drop2 = root.querySelector('.box-drop-inline[data-box-heading="tracks"]');
    const b = drop2.getBoundingClientRect();
    await expect(b.height).toBeGreaterThanOrEqual(8);
    fire(drop2, 'dragenter', b.left + 60, b.top + b.height / 2);
    fire(drop2, 'dragover', b.left + 60, b.top + b.height / 2);
    fire(drop2, 'drop', b.left + 60, b.top + b.height / 2);
    fire(from, 'dragend', b.left + 60, b.top + b.height / 2);
    await until(() => BOX.moves.length || null, 'the move');
    await expect(BOX.moves.at(-1)).toMatchObject({ op: 'move', id: 'kestrel_agent', parent: null, section: null });
  },
};
/** Show › Done off hides the done tracks; Reset to defaults puts Parent, Manual and done back. */
export const ShowAndReset = {
  name: 'Show › Done, then Reset to defaults',
  args: { view: { group: 'none', sort: 'name', done: false } },
  play: async ({ canvasElement }) => {
    await until(() => rowOf(canvasElement, 'heron_agent'), 'the rows');
    await expect(shownIds(canvasElement)).not.toContain('avocet_agent');
    await userEvent.click(canvasElement.querySelector('[data-act="boxviewmenu"]'));
    await userEvent.click(await until(() => canvasElement.querySelector('[data-act="boxviewreset"]'), 'Reset to defaults'));
    await until(() => (shownIds(canvasElement).join() === 'heron_agent,petrel_agent,plover_agent,kestrel_agent,avocet_agent,dunlin_agent') || null, 'the tree back');
    await expect(window.VT.S.boxView).toEqual({ group: 'parent', sort: 'manual', done: true });
  },
};

/** One HTML drag, as the browser sends it (dragstart, dragenter and dragover over the target, then drop and dragend), at a
 *  fraction of the target row's height and a distance from its left edge. `mid` reads the page while it is over the row. */
async function dragTo(root, fromId, toId, frac, dx = 60, mid = null) {
  const from = rowOf(root, fromId), to = rowOf(root, toId), dt = new DataTransfer();
  const fire = (el, type, x, y) => el.dispatchEvent(new DragEvent(type, { bubbles: true, cancelable: true, composed: true, dataTransfer: dt, clientX: x, clientY: y }));
  const a = from.getBoundingClientRect(), b = to.getBoundingClientRect();
  fire(from, 'dragstart', a.left + 60, a.top + a.height / 2);
  const x = b.left + dx, y = b.top + b.height * frac;
  fire(to.querySelector('.t'), 'dragenter', x, y);
  fire(to.querySelector('.t'), 'dragover', x, y);
  const seen = mid ? mid() : null;
  fire(to.querySelector('.t'), 'drop', x, y);
  fire(from, 'dragend', x, y);
  await new Promise((r) => setTimeout(r, 30));
  return seen;
}
const line = () => { const bar = document.querySelector('.boxdropline'); return bar && !bar.hidden ? bar.getBoundingClientRect() : null; };
const onto = (root) => [...root.querySelectorAll('.boxdroponto')].map((el) => el.dataset.trackId);
/** Headless Tree under the drag: between two rows (a line), onto a row (the row outlined), out to the left below a parent's
 *  last child; never into its own subtree; each move is act/tree's, as `vt tree move` makes it. */
export const Drag = {
  name: 'Drag · Headless Tree: between rows, onto a row, out to the left, never into its own subtree',
  play: async ({ canvasElement }) => {
    const root = canvasElement;
    await until(() => (rowOf(root, 'dunlin_agent') && rowOf(root, 'dunlin_agent').draggable) || null, 'Headless Tree on the rows');
    // between kestrel's row and the one above it: a drop line at kestrel's top
    const between = await dragTo(root, 'dunlin_agent', 'kestrel_agent', 0.1, 60, () => ({ line: line(), onto: onto(root) }));
    await expect(between.line).not.toBeNull();
    await expect(Math.abs(between.line.top + between.line.height / 2 - rowOf(root, 'kestrel_agent').getBoundingClientRect().top)).toBeLessThanOrEqual(2);
    await expect(between.line.height).toBeLessThanOrEqual(4);
    await expect(between.line.width).toBeGreaterThanOrEqual(40);
    await expect(BOX.moves.at(-1)).toEqual({ op: 'move', id: 'dunlin_agent', parent: null, before: 'kestrel_agent' });
    // onto kestrel's middle: kestrel outlined, no line, and it becomes kestrel's child
    const middle = await dragTo(root, 'avocet_agent', 'kestrel_agent', 0.5, 60, () => ({ line: line(), onto: onto(root) }));
    await expect(middle).toEqual({ line: null, onto: ['kestrel_agent'] });
    await expect(BOX.moves.at(-1)).toEqual({ op: 'move', id: 'avocet_agent', parent: 'kestrel_agent' });
    // out to the left below heron's last child: the line at the top level's indent, then top-level after heron
    const left = await dragTo(root, 'petrel_agent', 'plover_agent', 0.9, 4, () => ({ line: line() }));
    await expect(left.line).not.toBeNull();
    await expect(left.line.left).toBeLessThan(rowOf(root, 'plover_agent').querySelector('.t').getBoundingClientRect().left - 10);
    await expect(BOX.moves.at(-1)).toEqual({ op: 'move', id: 'petrel_agent', parent: null, before: 'kestrel_agent' });
    // heron into its own child: nothing shown, nothing sent
    const count = BOX.moves.length;
    const own = await dragTo(root, 'heron_agent', 'petrel_agent', 0.5, 60, () => ({ line: line(), onto: onto(root) }));
    await expect(own).toEqual({ line: null, onto: [] });
    await expect(BOX.moves.length).toBe(count);
    await expect(document.documentElement.classList.contains('vt-boxdragging')).toBe(false);
  },
};
/** The first drop in an automatic view moves the track, then reveals the result in Manual. */
export const SectionDrag = {
  name: 'Drag · across named sections from Last updated',
  args: { sections: true, view: { group: 'parent', sort: 'updated' } },
  play: async ({ canvasElement }) => {
    await until(() => rowOf(canvasElement, 'heron_agent')?.draggable || null, 'Headless Tree in BAM');
    const between = await dragTo(canvasElement, 'heron_agent', 'dunlin_agent', 0.1, 60, () => line());
    await expect(between).not.toBeNull();
    await expect(BOX.moves).toEqual([{ op: 'move', id: 'heron_agent', before: 'dunlin_agent', section: 'Personal' }]);
    await expect(window.VT.boxes.prefs().sort).toBe('manual');
  },
};
/** Headless Tree's keyboard drag: Ctrl+Shift+D on a row, ↑ to choose, Enter to drop (the arrows move no focus meanwhile). */
export const KeyboardDrag = {
  name: 'Drag · the keyboard: Ctrl+Shift+D, ↑ ↑ ↑, Enter',
  play: async ({ canvasElement }) => {
    const root = canvasElement;
    await until(() => (rowOf(root, 'plover_agent') && rowOf(root, 'plover_agent').draggable) || null, 'Headless Tree on the rows');
    rowOf(root, 'plover_agent').focus();
    await userEvent.keyboard('{Control>}{Shift>}D{/Shift}{/Control}');
    await userEvent.keyboard('{ArrowUp}{ArrowUp}{ArrowUp}');
    await expect(document.activeElement).toBe(rowOf(root, 'plover_agent'));
    await expect(line()).not.toBeNull();
    await expect(document.querySelector('[data-testid="vt-box-dragsaid"]').textContent).toMatch(/under Heron Agent, place 1\. Enter drops/);
    await userEvent.keyboard('{Enter}');
    await until(() => BOX.moves.length || null, 'the move');
    await expect(BOX.moves).toEqual([{ op: 'move', id: 'plover_agent', parent: 'heron_agent', before: 'petrel_agent' }]);
    await expect(line()).toBeNull();
  },
};
