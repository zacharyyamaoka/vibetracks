// vt-peek.js#<vt-peek>: the side peek, one generic container for every drill-down (docs/peps/0005, "Addendum (lane K)").
// A view registers per kind of first segment (VT.peek.register(kind, { crumbs, mount })); the URL holds the open stack
// (?peek=kind:id/kind:id, &peekfull=1), so Back pops one level and Esc closes it. The story registers a view of its own
// and opens it from the args; the plays drive the real element.
import { expect, userEvent } from 'storybook/test';
import '@home/vt-peek.css';
import '@home/vt-peek.js';
import { until } from '../_shared/page.js';
import { PHONE } from '../_shared/layers.js';

const LEVELS = ['SPPM', 'Oct 12 build', 'Run M3.dense · seen', 'Item 0042'];
let labels = LEVELS;
window.VT.peek.register('sb', {
  crumbs: (stack) => ['Grasping'].concat(stack.map((s, i) => labels[i] || s.id)),
  mount(body, stack) {
    const here = labels[stack.length - 1] || stack[stack.length - 1].id;
    body.innerHTML = `<h2 style="margin:0 0 8px">${window.VT.esc(here)}</h2><p class="faint">Level ${stack.length} of the drill-down: a view mounts here and is kept while it stays the same.</p>`;
  },
});
const peek = () => document.querySelector('vt-peek');
const crumbs = () => [...peek().querySelectorAll('.vtp-crumb')];
const clear = () => { history.replaceState(null, '', location.pathname + location.search); window.VT.peek.sync(); };

function render({ levels, full, names }) {
  labels = names && names.length ? names : LEVELS;
  const stack = Array.from({ length: levels }, (_, i) => ({ type: 'sb', id: `l${i + 1}` }));
  // replaceState: opening the story is not a navigation; the plays push levels the way a click does
  history.replaceState(null, '', window.VT.peek.hashFor(stack, full));
  window.VT.peek.sync();
  const page = document.createElement('div');
  page.className = 'sb-pad';
  page.innerHTML = '<p class="faint">The page beside the peek stays visible and usable (side), or is covered (full).</p>';
  return page;
}

export default {
  title: 'Components/Side peek',
  tags: ['autodocs'],
  parameters: { layout: 'fullscreen', docs: { story: { inline: false, iframeHeight: 520 }, description: { component: 'Notion\'s side peek: 45–60 % of the viewport beside the page, or the full page (⤢); always full under 761 px. '
    + 'The breadcrumb starts with the page it opened from (that crumb closes it), then one crumb per level; a crumb returns to its level, Back pops one, Esc closes it. '
    + 'Esc closes the innermost layer first: an open dialog (the media lightbox), a hover card or a maximized pivot takes it before the peek. The element lives on <body>, outside the page\'s re-render.' } } },
  argTypes: {
    levels: { control: { type: 'range', min: 1, max: 4, step: 1 }, description: 'Drill levels open (the `?peek=` stack\'s length)' },
    full: { control: 'boolean', description: 'Expanded to the full page (`&peekfull=1`)' },
    names: { control: 'object', description: 'Story only: the views\' crumb labels, one per level' },
  },
  args: { levels: 3, full: false, names: LEVELS },
  beforeEach: () => clear,
  render,
};

export const Default = {
  name: 'Side',
  play: async ({ args }) => {
    await until(() => peek() && !peek().hidden, 'the peek');
    await expect(peek().dataset.mode).toBe('side');
    const w = peek().getBoundingClientRect().width / window.innerWidth;
    await expect(w >= 0.449 && w <= 0.601).toBe(true);
    // the page crumb, then one per level; the last is where you are
    await expect(crumbs().map((c) => c.textContent)).toEqual(['Grasping'].concat(args.names.slice(0, args.levels)));
    await expect(crumbs().pop().getAttribute('aria-current')).toBe('page');
  },
};
export const Full = {
  args: { full: true },
  play: async () => {
    await until(() => peek() && !peek().hidden, 'the peek');
    await expect(peek().dataset.mode).toBe('full');
    await expect(Math.round(peek().getBoundingClientRect().width)).toBe(window.innerWidth);
  },
};
/** Back pops one level; a crumb returns to its level; Esc closes the peek. */
export const BackAndEsc = {
  name: 'Back, crumb, Esc',
  args: { levels: 2 },
  play: async () => {
    await until(() => peek() && !peek().hidden, 'the peek');
    window.VT.peek.push({ type: 'sb', id: 'l3' });
    await until(() => crumbs().length === 4, 'a third level');
    history.back();
    await until(() => crumbs().length === 3, 'Back to two levels');
    await userEvent.click(crumbs()[1]);
    await until(() => crumbs().length === 2, 'the first level, from its crumb');
    peek().focus();
    await userEvent.keyboard('{Escape}');
    await until(() => peek().hidden, 'Esc to close the peek');
    await expect(location.hash).not.toMatch(/peek=/);
  },
};
/** Esc with a dialog open over the peek (the media lightbox is a <dialog>): the dialog's, not the peek's. */
export const EscInnermostFirst = {
  name: 'Esc · innermost layer first',
  args: { levels: 3 },
  play: async () => {
    await until(() => peek() && !peek().hidden, 'the peek');
    const hash = location.hash;
    const dialog = document.createElement('dialog');
    dialog.innerHTML = '<p>A lightbox over the peek</p><button>Close</button>';
    peek().querySelector('.vtp-body').append(dialog);
    dialog.showModal();
    try {
      dialog.querySelector('button').focus();
      await userEvent.keyboard('{Escape}');
      await new Promise((r) => setTimeout(r, 100));
      await expect(peek().hidden).toBe(false);
      await expect(location.hash).toBe(hash);
      await expect(crumbs().length).toBe(4);
    } finally { dialog.close(); dialog.remove(); }
    peek().focus();
    await userEvent.keyboard('{Escape}');
    await until(() => peek().hidden, 'the second Esc to close the peek');
  },
};
/** Not measured: a stack whose first kind no view is registered for opens nothing (never an empty panel). */
export const NotMeasured = {
  name: 'Not measured (no view for the kind)',
  render: () => {
    history.replaceState(null, '', window.VT.peek.hashFor([{ type: 'nobody', id: 'x' }], false));
    window.VT.peek.sync();
    const page = document.createElement('div');
    page.className = 'sb-pad';
    page.textContent = 'No view is registered for "nobody": the peek stays closed.';
    return page;
  },
  play: async () => { await expect(!peek() || peek().hidden).toBe(true); },
};
/** Long labels: each crumb ellipsizes with its full label on hover; the current one keeps more room. */
export const LongText = {
  name: 'Long text',
  args: { levels: 4, names: ['Successful picks per minute (SPPM), the headline', 'The Oct 12 build of the M3 bandit with occlusion masks', 'Run 20261010T230917Z M3.dense graspnet1b seen realsense', 'Item 0042: a translucent bottle'] },
  play: async ({ args }) => {
    await until(() => peek() && !peek().hidden, 'the peek');
    for (const [i, c] of crumbs().slice(1).entries()) await expect(c.title).toBe(args.names[i]);
  },
};
/** Stale: the closest honest input is a level whose view keeps an old body until the new one mounts; the peek itself has no stale state. */
export const Stale = { name: 'Stale (one level)', args: { levels: 1 } };
export const Phone = {
  name: 'Phone · 390',
  ...PHONE,
  play: async () => {
    await until(() => peek() && !peek().hidden, 'the peek');
    await expect(Math.round(peek().getBoundingClientRect().width)).toBe(window.innerWidth);
  },
};
