// The sidebar's track tree (docs/peps/0005, "Nested tracks"; VT-024): vibe-parent at any depth, a group parent as a
// folder (Storybook's own sidebar is the model), a parent's own dot plus a roll-up pip for a worse sub-track, folds remembered per
// viewer, ←/→ on the focused row. VT.ui.sidebar renders it from a synthetic home document built here (this repo is
// public: synthetic data only), the shape compose.nest writes (tree + rollup on every track).
import { expect, userEvent } from 'storybook/test';
import { live, until, fixtureSet, useFixture, chip } from '../_shared/parts.js';

const NOW = '2026-10-09T12:00:00-07:00';
const LONG = 'A very long sub-track title that keeps going past every sidebar width so the row must ellipsize it and keep all the rest';
const WORDS = ['needs_you', 'error', 'stale', 'working', 'idle', 'done', 'archived'];
const HEALTH = { needs_you: 'yellow', error: 'red', stale: 'red', working: 'green', idle: 'green', done: 'none', archived: 'none' };

function track(id, title, word, parent, extra) {
  return Object.assign({
    id, title, kind: 'activity', project: 'Nest Lab', status: 'running', priority: 1,
    state: { word, why: `${word.replace('_', ' ')} (synthetic)`, rule: 'synthetic' }, health: { color: HEALTH[word] },
    sessions: [], last_action: { ts: '2026-10-09T11:40:00-07:00', age_s: 1200, type: 'assistant', body: '' },
    needs_you: { blocking: null, open: null, oldest_age_s: word === 'needs_you' ? 3000 : null, unknown_ages: 0, open_questions: [], waiting_sessions: 0 },
    tree: { parent: parent || null, children: [], ancestors: [], depth: 0, group: false, descendants: 0 }, problems: [],
  }, extra || {});
}

/** compose.nest's fields over a flat list: children, ancestors, depth, the roll-up (worst word, its source). */
function nest(list) {
  const by = Object.fromEntries(list.map((t) => [t.id, t]));
  for (const t of list) if (t.tree.parent) by[t.tree.parent].tree.children.push(t.id);
  const below = (t) => t.tree.children.flatMap((c) => [by[c], ...below(by[c])]);
  for (const t of list) {
    let p = t.tree.parent;
    while (p) { t.tree.ancestors.unshift(p); p = by[p].tree.parent; }
    t.tree.depth = t.tree.ancestors.length;
    t.tree.descendants = below(t).length;
    t.tree.group = !!t.group && t.tree.children.length > 0;
    const members = (t.tree.group ? [] : [t]).concat(below(t));
    const worst = (members.length ? members : [t]).slice().sort((a, b) => WORDS.indexOf(a.state.word) - WORDS.indexOf(b.state.word))[0];
    t.rollup = { word: worst.state.word, from: worst.id, health: worst.health.color, words: {}, needs_you: { open: 0, blocking: 0 }, sessions_live: 0, worked: { h24_s: 0, d7_s: 0 } };
  }
  return list;
}

/** A home document with one project whose tracks nest `depth` levels; the deepest needs you. */
function doc(args) {
  const T = (id, title, word, parent, extra) => track(id, args.longTitles && id !== 'alpha' ? `${title} · ${LONG}`.slice(0, 120) : title, word, parent, extra);
  const list = [T('alpha', 'Alpha', 'working', null)];
  const names = ['Bravo', 'Charlie', 'Delta', 'Echo'];
  for (let i = 1; i < args.depth; i++) list.push(T(names[i - 1].toLowerCase(), names[i - 1], i === args.depth - 1 ? 'needs_you' : 'idle', list[i - 1].id));
  list.push(T('foxtrot', 'Foxtrot', 'idle', null));
  if (args.group) {
    list.push(T('golf', 'Golf', 'stale', null, { group: true }));
    list.push(T('golf-one', 'Golf one', 'error', 'golf'));
    list.push(T('golf-two', 'Golf two', 'idle', 'golf'));
  }
  nest(list);
  return {
    schema: 'vibetracks-home/1', generated_at: NOW,
    summary: {}, review: { open: 0, blocking: 0, oldest_age_s: null, href: null, tracks: [] }, accounts: [], other_sessions: [],
    links: { workbench: null },
    projects: [{ id: 'nest-lab', name: 'Nest Lab', color: '#8d7cc3', roots: [{ path: '/home/fix/nest', exists: true }], sessions_live: 0,
      sessions_unpinned: [], health: 'yellow', rollup: {}, needs_you: { blocking: 0, open: 0, tracks: 1 }, tracks: list }],
    problems: [],
  };
}

function render(args) {
  const VT = window.VT;
  const home = doc(args);
  useFixture({ name: 'synthetic', doc: home, get: () => null });
  // the folds are the viewer's state (VT.S.tree): seeded from the args; ← → and the caret change them
  VT.S.tree = args.collapsed ? { alpha: true } : {};
  const root = live(() => VT.ui.sidebar({ doc: home, route: { name: 'home' }, collapsed: {}, folded: VT.S.tree }), { bare: true });
  const frame = document.createElement('div');
  // WHY the phone frame is the drawer's width: at 390 px the sidebar is a drawer min(300px, 86vw) wide (home.css)
  frame.style.cssText = `width:${args.width}px;height:${args.width < 768 ? 844 : 640}px;overflow:hidden;position:relative;--side-w:${args.width < 768 ? Math.min(300, Math.round(args.width * 0.86)) : 288}px`;
  frame.dataset.testid = 'sb-tree-frame';
  frame.append(root);
  return frame;
}

const rows = (root) => [...root.querySelectorAll('[data-testid="vt-side-track"]')];
const row = (root, id) => root.querySelector(`[data-testid="vt-side-track"][data-track-id="${id}"]`);
const left = (root, id) => row(root, id).querySelector('.t').getBoundingClientRect().left;

export default {
  title: 'Patterns/Sidebar tree',
  tags: ['autodocs'],
  render,
  // WHY color-contrast off and nothing else: the rows wear Claude Desktop's own muted ink (tokens.css, copied verbatim on
  // Zach's Oct 9 instruction, "do not retune these by eye"), which axe flags below 4.5:1; every other rule is a gate.
  parameters: { home: true, layout: 'fullscreen', a11y: { test: 'error', config: { rules: [{ id: 'color-contrast', enabled: false }] } } },
  argTypes: {
    depth: { control: { type: 'range', min: 1, max: 5, step: 1 }, description: 'Levels under Alpha, counting Alpha (1 = flat)' },
    group: { control: 'boolean', description: 'Add Golf: a parent with no KPIs or work of its own (a folder)' },
    collapsed: { control: 'boolean', description: 'Start with Alpha folded (the remembered per-viewer fold)' },
    longTitles: { control: 'boolean', description: 'Every sub-track title runs to 120 characters' },
    width: { control: { type: 'select' }, options: [288, 390], description: 'The sidebar at desktop width, or the phone drawer at 390 px' },
  },
  args: { depth: 3, group: false, collapsed: false, longTitles: false, width: 288 },
};

/** No nesting: every row a top-level tree item, the same rows the sidebar always drew. */
export const Flat = {
  args: { depth: 1 },
  play: async ({ canvasElement }) => {
    await until(() => rows(canvasElement).length, 'the rows');
    for (const r of rows(canvasElement)) {
      await expect(r.getAttribute('role')).toBe('treeitem');
      await expect(r.getAttribute('aria-level')).toBe('1');
      await expect(r.hasAttribute('aria-expanded')).toBe(false);
    }
  },
};

/** Alpha > Bravo > Charlie: each level 14 px in; each ancestor keeps its OWN dot and wears a pip for Charlie's needs-you. */
export const ThreeLevelsDeep = {
  args: { depth: 3 },
  play: async ({ canvasElement }) => {
    await until(() => row(canvasElement, 'charlie'), 'Charlie');
    await expect(row(canvasElement, 'charlie').getAttribute('aria-level')).toBe('3');
    const step1 = left(canvasElement, 'bravo') - left(canvasElement, 'alpha');
    const step2 = left(canvasElement, 'charlie') - left(canvasElement, 'bravo');
    await expect(step1).toBeGreaterThanOrEqual(10);
    await expect(step1).toBeLessThanOrEqual(24);
    await expect(step2).toBeCloseTo(step1, 1);
    await expect(row(canvasElement, 'alpha').dataset.dot).toBe('running');     // Alpha's own state (working), not Charlie's
    await expect(row(canvasElement, 'bravo').dataset.dot).toBe('idle');
    await expect(row(canvasElement, 'charlie').dataset.dot).toBe('awaiting');
    for (const id of ['alpha', 'bravo']) {
      await expect(row(canvasElement, id).dataset.dot).toBe(row(canvasElement, id).dataset.ownDot);
      await expect(row(canvasElement, id).dataset.rollup).toBe('needs_you');
      const pip = row(canvasElement, id).querySelector('[data-testid="vt-tree-pip"]');
      await expect(pip.dataset.pip).toBe('awaiting');
      await expect(pip.getAttribute('aria-label')).toBe('Sub-track Charlie: Needs you');
      await expect(pip.getAttribute('title')).toBe('Sub-track Charlie: Needs you');
    }
    await expect(row(canvasElement, 'charlie').querySelector('[data-testid="vt-tree-pip"]')).toBeNull();      // a leaf
    await expect(row(canvasElement, 'foxtrot').querySelector('[data-testid="vt-tree-pip"]')).toBeNull();
    // ← folds the focused row, → unfolds it, focus stays on it
    row(canvasElement, 'alpha').focus();
    await userEvent.keyboard('{ArrowLeft}');
    await until(() => row(canvasElement, 'alpha').getAttribute('aria-expanded') === 'false', 'Alpha folded');
    await expect(row(canvasElement, 'bravo')).toBeNull();
    await expect(document.activeElement.dataset.trackId).toBe('alpha');
    await userEvent.keyboard('{ArrowRight}');
    await until(() => row(canvasElement, 'bravo'), 'Alpha unfolded');
  },
};

/** Golf has no KPIs or work of its own: a folder wearing its worst child's state; Alpha keeps its dot. */
export const GroupParent = {
  args: { depth: 2, group: true },
  play: async ({ canvasElement }) => {
    await until(() => row(canvasElement, 'golf'), 'Golf');
    await expect(row(canvasElement, 'golf').querySelector('[data-testid="vt-tree-folder"]')).not.toBeNull();
    await expect(row(canvasElement, 'alpha').querySelector('[data-testid="vt-tree-folder"]')).toBeNull();
    await expect(row(canvasElement, 'golf').dataset.dot).toBe('error');      // Golf one's error, not Golf's own "stale"
    await expect(row(canvasElement, 'golf').querySelector('[data-testid="vt-tree-pip"]')).toBeNull();      // a group's glyph wears it, no pip
    await expect(left(canvasElement, 'golf-one') - left(canvasElement, 'golf')).toBeGreaterThanOrEqual(10);
  },
};

/** Alpha folded: exactly its subtree is hidden, its caret shows, and a click on the caret unfolds it in place. */
export const Collapsed = {
  args: { depth: 4, collapsed: true },
  play: async ({ canvasElement }) => {
    await until(() => row(canvasElement, 'alpha'), 'Alpha');
    await expect(rows(canvasElement).map((r) => r.dataset.trackId)).toEqual(['alpha', 'foxtrot']);
    await expect(row(canvasElement, 'alpha').getAttribute('aria-expanded')).toBe('false');
    await expect(row(canvasElement, 'alpha').dataset.dot).toBe('running');
    await expect(row(canvasElement, 'alpha').querySelector('[data-testid="vt-tree-pip"]').dataset.pip).toBe('awaiting');
    await userEvent.click(row(canvasElement, 'alpha').querySelector('[data-testid="vt-tree-toggle"]'));
    await until(() => rows(canvasElement).length === 5, 'Alpha unfolded');
  },
};

/** 120-character titles: each row ellipsizes, and the text keeps the whole title one hover away. */
export const VeryLongTitles = {
  args: { depth: 3, longTitles: true, group: true },
  play: async ({ canvasElement }) => {
    await until(() => row(canvasElement, 'charlie'), 'Charlie');
    for (const id of ['bravo', 'charlie']) {
      const t = row(canvasElement, id).querySelector('.t');
      await expect(t.scrollWidth).toBeGreaterThan(t.clientWidth);
      await expect(getComputedStyle(t).textOverflow).toBe('ellipsis');
      await expect(t.getAttribute('title')).toBe(t.textContent);
      await expect(t.textContent.length).toBe(120);
    }
  },
};

/** The phone drawer at 390 px: nothing scrolls sideways, the deepest row still fits. */
export const Phone390 = {
  args: { depth: 4, group: true, longTitles: true, width: 390 },
  play: async ({ canvasElement }) => {
    await until(() => row(canvasElement, 'delta'), 'Delta');
    const frame = canvasElement.querySelector('[data-testid="sb-tree-frame"]');
    await expect(frame.scrollWidth).toBeLessThanOrEqual(frame.clientWidth);
    // every row, the deepest included, ends inside the list (its resize handle may hang 4 px off the edge by design)
    const list = canvasElement.querySelector('.side-list').getBoundingClientRect();
    for (const r of rows(canvasElement)) await expect(r.getBoundingClientRect().right).toBeLessThanOrEqual(list.right + 0.5);
    await expect(row(canvasElement, 'delta').getAttribute('aria-level')).toBe('4');
  },
};

/** The committed fixture's own nesting (make_fixtures.py: t-subagent under t-busy, t-waiting under t-subagent), as the
    page shows it: Busy keeps its own dot and wears Waiting's needs-you as a pip. */
export const FromFixture = {
  name: 'From the fixture',
  argTypes: { depth: { table: { disable: true } }, group: { table: { disable: true } }, longTitles: { table: { disable: true } } },
  render: (args, ctx) => {
    const VT = window.VT;
    const set = fixtureSet(ctx.globals);
    useFixture(set);
    VT.S.tree = args.collapsed ? { 't-busy': true } : {};
    const root = live(() => VT.ui.sidebar({ doc: set.doc, route: { name: 'home' }, collapsed: {}, folded: VT.S.tree }), { bare: true });
    root.style.cssText = `width:${args.width}px;height:640px;overflow:hidden;position:relative;--side-w:288px`;
    return chip(root, set.label);
  },
  play: async ({ canvasElement, globals }) => {
    if (fixtureSet(globals).name !== 'synthetic') return;
    await until(() => row(canvasElement, 't-waiting'), 'the nested rows');
    await expect(row(canvasElement, 't-waiting').getAttribute('aria-level')).toBe('3');
    await expect(row(canvasElement, 't-busy').dataset.rollup).toBe('needs_you');
    await expect(row(canvasElement, 't-busy').dataset.dot).toBe(row(canvasElement, 't-busy').dataset.ownDot);
    await expect(row(canvasElement, 't-busy').querySelector('[data-testid="vt-tree-pip"]').dataset.pip).toBe('awaiting');
  },
};
