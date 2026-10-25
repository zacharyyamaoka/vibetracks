// The sidebar's track tree (docs/peps/0005, "Nested tracks"; VT-024): vibe-parent at any depth, a parent leading with its
// subtree's dot (vt state's rollup.word; V-11 of the PEP 0011 fix round) and its own state in the title, folds remembered
// per viewer, ←/→ on the focused row.
// VT.ui.sidebar renders it from a synthetic state.json built here (this repo is public: synthetic data only), in the
// shape vt state writes (vt-state/1: flat tracks with parent, children and, on a parent, its rollup). A project is a
// top-level track (PEP 0008): Nest Lab, with Alpha, Foxtrot (and the chain under Alpha) below it.
// Notion's row (Zach, Oct 16): the dot and the fold chevron share one leading slot, the chevron showing on hover or
// focus; the title opens, the chevron folds; every row can unfold. A project is a top-level row, its tracks one level
// deeper (the one project model Zach picked; V2's section headers and V3's shelf were cut at the bar, PEP 0011 §10.4).
import { expect, userEvent } from 'storybook/test';
import { debugShot } from '../../lib/spec-debug.js';
import { live, until, fixtureSet, useFixture, chip } from '../_shared/parts.js';

const NOW = '2026-10-09T19:00:00Z';
const LONG = 'A very long sub-track title that keeps going past every sidebar width so the row must ellipsize it and keep all the rest';
const WORDS = ['needs_you', 'error', 'stale', 'working', 'idle', 'paused', 'done', 'archived'];
const HEALTH = { needs_you: 'yellow', error: 'red', stale: 'red', working: 'green', idle: 'green', paused: null, done: null, archived: null };

/** One state.json track summary (vt-state/1), synthetic. */
function track(id, title, word, parent, priority) {
  return {
    id, space: 'work', title, parent: parent || null, children: [], status: null, priority,
    state: { word, label: word, rule: 'synthetic', why: `${word.replace('_', ' ')} (synthetic)` }, health: HEALTH[word], rollup: null,
    answer: {
      moving: { word: 'moving', worked_s_24h: 1200, worked_s_7d: 1200, last_activity: '2026-10-09T18:40:00Z', why: 'synthetic' },
      improving: { word: null, kpi: null, from: null, to: null, window_d: 7, why: 'no headline KPI' },
      waiting: { count: word === 'needs_you' ? 1 : 0, blocking: 0, live: 0, oldest: word === 'needs_you' ? '2026-10-09T18:10:00Z' : null, why: 'synthetic' },
    },
    headline: null, destination: { status: 'unset', goal: null, due: null, met: 0, of: 0 }, sessions: { live: 0, working: 0, total_7d: 0 },
    last_producer_write: null, as_of: '2026-10-09T18:40:00Z', detail: `tracks/${id}.json`,
  };
}

/** What vt state writes over a flat list: each parent's children, and its roll-up (the worst word over itself and its
 *  subtree, with every word's count). WHY computed HERE: this builds the story's input, as vt state would; the page
 *  never computes it (P6). */
function nest(list) {
  const by = Object.fromEntries(list.map((t) => [t.id, t]));
  for (const t of list) if (t.parent) by[t.parent].children.push(t.id);
  const below = (t) => t.children.flatMap((c) => [by[c], ...below(by[c])]);
  for (const t of list) {
    if (!t.children.length) continue;
    const members = [t].concat(below(t));
    const counts = {};
    for (const m of members) counts[m.state.word] = (counts[m.state.word] || 0) + 1;
    const worst = members.slice().sort((a, b) => WORDS.indexOf(a.state.word) - WORDS.indexOf(b.state.word))[0];
    t.rollup = { word: worst.state.word, counts };
  }
  return list;
}

/** A state.json with one project (Nest Lab, a top-level track) whose tracks nest `depth` levels; the deepest needs you. */
function doc(args) {
  const T = (id, title, word, parent, priority) => track(id, args.longTitles && id !== 'alpha' ? `${title} · ${LONG}`.slice(0, 120) : title, word, parent, priority);
  const list = [T('nest-lab', 'Nest Lab', 'idle', null, 0), T('alpha', 'Alpha', 'working', 'nest-lab', 1)];
  const names = ['Bravo', 'Charlie', 'Delta', 'Echo'];
  for (let i = 1; i < args.depth; i++) list.push(T(names[i - 1].toLowerCase(), names[i - 1], i === args.depth - 1 ? 'needs_you' : 'idle', list[i].id, 1));
  list.push(T('foxtrot', 'Foxtrot', 'idle', 'nest-lab', 2));
  nest(list);
  return {
    schema: 'vt-state/1', generated_on: { host: '00000000-0000-4000-8000-000000000000', host_name: 'story', vt: '0.4.0' },
    inputs: [], tracks: list, other_sessions: 0, problems: [],
  };
}

/** The row being renamed (rename.js VT.editing), as a double-click would set it; 'none' clears it. */
function editing(args) {
  if (args.renaming === 'project') return { kind: 'project', id: 'nest-lab', where: 'side', original: 'Nest Lab' };
  if (args.renaming === 'track') return { kind: 'track', id: 'alpha', where: 'side', original: 'Alpha' };
  return null;
}

function render(args) {
  const VT = window.VT;
  const home = doc(args);
  useFixture(Object.assign({}, fixtureSet({ data: 'synthetic' }), { name: 'nest', doc: home }));
  // the folds are the viewer's state (VT.S.side, VT.S.tree, VT.S.leaf): seeded from the args; ← → and the chevron change them
  VT.S.side = {};
  VT.S.tree = args.collapsed ? { alpha: true } : {};
  VT.S.leaf = {};
  VT.editing = editing(args, home);
  VT.pop = null;
  const root = live(() => VT.ui.sidebar({ doc: home, route: { name: 'home' }, collapsed: VT.S.side, folded: VT.S.tree, opened: VT.S.leaf,
    menu: args.menuOpen ? 'track:alpha' : null }), { bare: true });
  const frame = document.createElement('div');
  // WHY the phone frame is the drawer's width: at 390 px the sidebar is a drawer min(300px, 86vw) wide (home.css)
  frame.style.cssText = `width:${args.width}px;height:${args.width < 768 ? 844 : 640}px;overflow:hidden;position:relative;--side-w:${args.width < 768 ? Math.min(300, Math.round(args.width * 0.86)) : 288}px`;
  frame.dataset.testid = 'sb-tree-frame';
  frame.append(root);
  // A title is a real link (#/track/<id>): the story records where it would go instead of moving Storybook's frame.
  frame.addEventListener('click', (ev) => {
    const a = ev.target.closest && ev.target.closest('a[href^="#"]');
    if (!a || ev.defaultPrevented) return;
    ev.preventDefault();
    frame.dataset.opened = a.getAttribute('href');
  });
  return frame;
}

const rows = (root) => [...root.querySelectorAll('[data-testid="vt-side-track"]')];
const row = (root, id) => root.querySelector(`[data-testid="vt-side-track"][data-track-id="${id}"]`);
const left = (root, id) => row(root, id).querySelector('.t').getBoundingClientRect().left;
/** A track at tree depth d sits at aria-level d+2: under its project's row, which is level 1. */
const level = (args, d) => String(d + 2);
const centre = (el) => { const b = el.getBoundingClientRect(); return { x: b.left + b.width / 2, y: b.top + b.height / 2 }; };

export default {
  title: 'Patterns/Sidebar tree',
  tags: ['autodocs'],
  render,
  // WHY color-contrast off and nothing else: the rows wear Claude Desktop's own muted ink (tokens.css, copied verbatim on
  // Zach's Oct 9 instruction, "do not retune these by eye"), which axe flags below 4.5:1; every other rule is a gate.
  parameters: { home: true, layout: 'fullscreen', a11y: { test: 'error', config: { rules: [{ id: 'color-contrast', enabled: false }] } } },
  argTypes: {
    depth: { control: { type: 'range', min: 1, max: 5, step: 1 }, description: 'Levels under Alpha, counting Alpha (1 = flat)' },
    collapsed: { control: 'boolean', description: 'Start with Alpha folded (the remembered per-viewer fold)' },
    longTitles: { control: 'boolean', description: 'Every sub-track title runs to 120 characters' },
    width: { control: { type: 'select' }, options: [288, 390], description: 'The sidebar at desktop width, or the phone drawer at 390 px' },
    renaming: { control: 'inline-radio', options: ['none', 'project', 'track'], description: '`VT.editing` (rename.js): the project or Alpha mid-rename' },
    menuOpen: { control: 'boolean', description: '`props.menu`: Alpha\'s `···` menu open, so the row keeps its hover look (chevron and `···` shown)' },
  },
  args: { depth: 3, collapsed: false, longTitles: false, width: 288, renaming: 'none', menuOpen: false },
};

/** No nesting: every track a tree item one level under its project; every row can unfold (Notion), so each says so. */
export const Flat = {
  args: { depth: 1 },
  play: async ({ canvasElement, args }) => {
    await until(() => rows(canvasElement).length, 'the rows');
    for (const r of rows(canvasElement)) {
      await expect(r.getAttribute('role')).toBe('treeitem');
      await expect(r.getAttribute('aria-level')).toBe(level(args, 0));
      await expect(r.getAttribute('aria-expanded')).toBe('false');
      await expect(r.querySelector('[data-testid="vt-tree-toggle"]')).not.toBeNull();
    }
  },
};

/** Alpha > Bravo > Charlie: each level 14 px in; each ancestor leads with its SUBTREE (vt state's rollup: Charlie needs
 *  you), its own state in the title (V-11, the fix round's needs_zach #3 default). */
export const ThreeLevelsDeep = {
  args: { depth: 3 },
  play: async ({ canvasElement, args }) => {
    await until(() => row(canvasElement, 'charlie'), 'Charlie');
    await expect(row(canvasElement, 'charlie').getAttribute('aria-level')).toBe(level(args, 2));
    const step1 = left(canvasElement, 'bravo') - left(canvasElement, 'alpha');
    const step2 = left(canvasElement, 'charlie') - left(canvasElement, 'bravo');
    await expect(step1).toBeGreaterThanOrEqual(10);
    await expect(step1).toBeLessThanOrEqual(24);
    await expect(step2).toBeCloseTo(step1, 1);
    // V-11: a row with sub-tracks wears its subtree's dot (state.json rollup.word); its own stays in data-own-dot
    await expect(row(canvasElement, 'alpha').dataset.dot).toBe('awaiting');
    await expect(row(canvasElement, 'alpha').dataset.ownDot).toBe('running');   // Alpha's own state (working)
    await expect(row(canvasElement, 'bravo').dataset.dot).toBe('awaiting');
    await expect(row(canvasElement, 'bravo').dataset.ownDot).toBe('idle');
    await expect(row(canvasElement, 'charlie').dataset.dot).toBe('awaiting');
    for (const id of ['alpha', 'bravo']) {
      await expect(row(canvasElement, id).dataset.rollup).toBe('needs_you');
      // one dot, the subtree's: no pip repeats it
      await expect(row(canvasElement, id).querySelector('[data-testid="vt-tree-pip"]')).toBeNull();
      // vt state's roll-up word and its counts (state.json rollup), said as written, then the row's own state
      await expect(row(canvasElement, id).getAttribute('title')).toMatch(/^Needs you across \d sub-tracks? · subtree Needs you \(.*1 needs you.*\) · own state (Working|Idle): /);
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

// WHY no group-parent story any more: vt-state/1 has no "group" (a parent with no work of its own); every track has its
// own state word, and a parent's subtree shows as vt state's roll-up pip (ThreeLevelsDeep).

/** Alpha folded: exactly its subtree is hidden, and a click on its chevron unfolds it in place. */
export const Collapsed = {
  args: { depth: 4, collapsed: true },
  play: async ({ canvasElement }) => {
    await until(() => row(canvasElement, 'alpha'), 'Alpha');
    await expect(rows(canvasElement).map((r) => r.dataset.trackId)).toEqual(['alpha', 'foxtrot']);
    await expect(row(canvasElement, 'alpha').getAttribute('aria-expanded')).toBe('false');
    // V-11: folded or not, Alpha leads with its subtree (a needs-you below it), its own working state in the title
    await expect(row(canvasElement, 'alpha').dataset.dot).toBe('awaiting');
    await expect(row(canvasElement, 'alpha').dataset.ownDot).toBe('running');
    await userEvent.click(row(canvasElement, 'alpha').querySelector('[data-testid="vt-tree-toggle"]'));
    await until(() => rows(canvasElement).length === 5, 'Alpha unfolded');
  },
};

/** The chevron folds and never opens; the title opens and never folds; a row with nothing below unfolds to say so. */
export const FoldVersusOpen = {
  name: 'Fold vs open',
  args: { depth: 2 },
  play: async ({ canvasElement }) => {
    const frame = canvasElement.querySelector('[data-testid="sb-tree-frame"]');
    await until(() => row(canvasElement, 'bravo'), 'Bravo');
    await userEvent.click(row(canvasElement, 'alpha').querySelector('[data-testid="vt-tree-toggle"]'));
    await until(() => row(canvasElement, 'alpha').getAttribute('aria-expanded') === 'false', 'Alpha folded by its chevron');
    await expect(frame.dataset.opened).toBeUndefined();
    await userEvent.click(row(canvasElement, 'alpha').querySelector('.t'));
    await until(() => frame.dataset.opened, 'the title to open');
    await expect(frame.dataset.opened).toBe('#/track/alpha');
    await expect(row(canvasElement, 'alpha').getAttribute('aria-expanded')).toBe('false');
    // Foxtrot has nothing below: its chevron unfolds it to a muted line one step in, then folds it again
    await userEvent.click(row(canvasElement, 'foxtrot').querySelector('[data-testid="vt-tree-toggle"]'));
    const line = await until(() => row(canvasElement, 'foxtrot').nextElementSibling, 'the line under Foxtrot');
    await expect(line.textContent.trim()).toBe('No sub-tracks');
    await expect(line.querySelector('.t').getBoundingClientRect().left - left(canvasElement, 'foxtrot')).toBeCloseTo(14, 0);
    await expect(row(canvasElement, 'foxtrot').getAttribute('aria-expanded')).toBe('true');
    await userEvent.click(row(canvasElement, 'foxtrot').querySelector('[data-testid="vt-tree-toggle"]'));
    await until(() => row(canvasElement, 'foxtrot').getAttribute('aria-expanded') === 'false', 'Foxtrot folded again');
  },
};

/** Keyboard focus shows what hover shows: the chevron in the dot's slot (same centre), the dot hidden, `···` on the right. */
export const FocusedRow = {
  name: 'Focused row (the hover look)',
  args: { depth: 2 },
  play: async ({ canvasElement }) => {
    await until(() => row(canvasElement, 'foxtrot'), 'the rows');
    const r = row(canvasElement, 'alpha');
    const dot = r.querySelector('.lead-slot > .sd'), chev = r.querySelector('.lchev'), more = r.querySelector('.more');
    await expect(+getComputedStyle(dot).opacity).toBe(1);
    await expect(+getComputedStyle(chev).opacity).toBe(0);
    await expect(getComputedStyle(more).display).toBe('none');
    const at = centre(dot);
    r.focus();
    await userEvent.keyboard('{ArrowDown}');
    await userEvent.keyboard('{ArrowUp}');
    await until(() => document.activeElement === row(canvasElement, 'alpha'), 'Alpha focused from the keyboard');
    const f = row(canvasElement, 'alpha');
    await until(() => +getComputedStyle(f.querySelector('.lchev')).opacity === 1, 'the chevron shown');
    await expect(+getComputedStyle(f.querySelector('.lead-slot > .sd')).opacity).toBe(0);
    await expect(getComputedStyle(f.querySelector('.more')).display).not.toBe('none');
    const c = centre(f.querySelector('.lchev'));
    await expect(Math.abs(c.x - at.x)).toBeLessThanOrEqual(1);
    await expect(Math.abs(c.y - at.y)).toBeLessThanOrEqual(1);
  },
};

/** Alpha's `···` menu open: the row keeps its hover look (chevron and `···`), as Notion's does. */
export const MenuOpen = {
  name: 'Row menu open',
  args: { depth: 2, menuOpen: true },
  play: async ({ canvasElement }) => {
    const r = await until(() => row(canvasElement, 'alpha'), 'Alpha');
    await expect(r.classList.contains('menu-open')).toBe(true);
    await expect(+getComputedStyle(r.querySelector('.lchev')).opacity).toBe(1);
    await expect(getComputedStyle(r.querySelector('.more')).display).not.toBe('none');
  },
};

/** Renaming keeps the input in its own 26 px row with the next row 28 px below. Before the fix a project
 *  header's rename left its row open, and the whole tree was laid out inside it, over the input (Zach's Oct 16
 *  screenshot, Sources/Images/Pasted image 20261016074518.png). */
const renameGeometry = async ({ canvasElement }) => {
  const input = await until(() => canvasElement.querySelector('[data-testid="vt-rename"]'), 'the rename input');
  const own = input.closest('.srow');
  const b = own.getBoundingClientRect(), ib = input.getBoundingClientRect();
  await expect(Math.round(b.height)).toBe(26);
  await expect(ib.top).toBeGreaterThanOrEqual(b.top - 0.5);
  await expect(ib.bottom).toBeLessThanOrEqual(b.bottom + 0.5);
  await expect(ib.width).toBeGreaterThan(100);
  await expect(own.querySelector('[data-testid="vt-side-track"]')).toBeNull();
  const next = rows(canvasElement).find((r) => !r.classList.contains('editing') && r.getBoundingClientRect().top > b.top);
  await expect(Math.round(next.getBoundingClientRect().top - b.top)).toBe(28);
  window.VT.editing = null;
};
// Regression checks (docs/peps/0007, "Bugs"; VT-012): the rename stories are the failing-first tests for Zach's Oct 16
// report. The proves entries are plain literals on purpose: the spec runner reads them from this file's text.
export const RenameProject = {
  // debugShot: in a spec run's debug mode the story's screenshot goes to its test peek (storybook/lib/spec-debug.js)
  name: 'Rename a project', args: { renaming: 'project' }, play: debugShot(renameGeometry), tags: ['proves:VT-012'],
  parameters: { proves: { 'VT-012': {
    purpose: 'A project renamed in the sidebar keeps its input in its own 26 px row, with its tracks below it and not laid out over the input',
    bug: 'Renaming of project is glitching out', reported: '2026-10-16',
    source: '/home/bam/zach_brain/Sources/Daily Notes/Daily Note - Oct 16 2026.md#Bottom Up',
  } } },
};
export const RenameTrack = {
  name: 'Rename a track', args: { renaming: 'track' }, play: renameGeometry, tags: ['proves:VT-012'],
  parameters: { proves: { 'VT-012': {
    purpose: 'A track renamed in the sidebar keeps its input in its own 26 px row, with the next row 28 px below',
    bug: 'Renaming of project is glitching out', reported: '2026-10-16',
    source: '/home/bam/zach_brain/Sources/Daily Notes/Daily Note - Oct 16 2026.md#Bottom Up',
  } } },
};

/** A project is a top-level row (PEP 0008: it IS its top-level track): it leads with vt state's roll-up of its subtree
 *  (V-11), its own state in its title. */
export const ProjectAsRow = {
  name: 'Project as a row',
  args: { depth: 3 },
  play: async ({ canvasElement }) => {
    const p = await until(() => canvasElement.querySelector('[data-testid="vt-side-project"]'), 'the project row');
    await expect(p.getAttribute('role')).toBe('treeitem');
    await expect(p.getAttribute('aria-level')).toBe('1');
    await expect(p.dataset.rollup).toBe('needs_you');       // vt state's roll-up: Charlie needs you
    await expect(p.dataset.dot).toBe('awaiting');           // V-11: the subtree's word leads, never a worst-of computed here
    await expect(p.dataset.ownDot).toBe('idle');            // Nest Lab's own state, second
    await expect(p.querySelector('[data-testid="vt-tree-pip"]')).toBeNull();
    await expect(p.getAttribute('title')).toMatch(/Needs you across its subtree \(.*1 needs you.*\) · own state: Idle: /);
    await expect(+getComputedStyle(p).fontWeight).toBeGreaterThan(400);
    await expect(p.querySelector('.fc')).toBeNull();     // no "N folders" label
  },
};

/** 120-character titles: each row ellipsizes, and the text keeps the whole title one hover away. */
export const VeryLongTitles = {
  args: { depth: 3, longTitles: true },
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
  args: { depth: 4, longTitles: true, width: 390 },
  play: async ({ canvasElement, args }) => {
    await until(() => row(canvasElement, 'delta'), 'Delta');
    const frame = canvasElement.querySelector('[data-testid="sb-tree-frame"]');
    await expect(frame.scrollWidth).toBeLessThanOrEqual(frame.clientWidth);
    // every row, the deepest included, ends inside the list (its resize handle may hang 4 px off the edge by design)
    const list = canvasElement.querySelector('.side-list').getBoundingClientRect();
    for (const r of rows(canvasElement)) await expect(r.getBoundingClientRect().right).toBeLessThanOrEqual(list.right + 0.5);
    await expect(row(canvasElement, 'delta').getAttribute('aria-level')).toBe(level(args, 3));
  },
};

/** The committed fixture's own nesting (make_fixtures.py: t-subagent under t-busy, t-waiting under t-subagent), as the
    page shows it: Busy leads with its subtree (Waiting's needs-you, V-11), its own working state second. */
export const FromFixture = {
  name: 'From the fixture',
  argTypes: { depth: { table: { disable: true } }, longTitles: { table: { disable: true } } },
  render: (args, ctx) => {
    const VT = window.VT;
    const set = fixtureSet(ctx.globals);
    useFixture(set);
    VT.S.side = {};
    VT.S.tree = args.collapsed ? { 't-busy': true } : {};
    VT.S.leaf = {};
    VT.editing = null;
    const root = live(() => VT.ui.sidebar({ doc: set.doc, route: { name: 'home' }, collapsed: VT.S.side, folded: VT.S.tree, opened: VT.S.leaf }), { bare: true });
    root.style.cssText = `width:${args.width}px;height:640px;overflow:hidden;position:relative;--side-w:288px`;
    return chip(root, set.label);
  },
  play: async ({ canvasElement, globals, args }) => {
    if (fixtureSet(globals).name !== 'synthetic') return;
    await until(() => row(canvasElement, 't-waiting'), 'the nested rows');
    await expect(row(canvasElement, 't-waiting').getAttribute('aria-level')).toBe(level(args, 2));
    await expect(row(canvasElement, 't-busy').dataset.rollup).toBe('needs_you');
    await expect(row(canvasElement, 't-busy').dataset.dot).toBe('awaiting');
    await expect(row(canvasElement, 't-busy').dataset.ownDot).toBe('running');
    await expect(row(canvasElement, 't-busy').querySelector('[data-testid="vt-tree-pip"]')).toBeNull();
  },
};
