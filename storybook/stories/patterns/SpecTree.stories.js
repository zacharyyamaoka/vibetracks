// spec.js#VT.ui.specTree(props): the track's computed feature tree (docs/peps/0007). Area → feature → test, every
// state from the latest runs: pass, fail, not run yet, no tests; a test whose file changed since its run says so on
// its last-run line instead of changing colour. Synthetic data only (this repo is public).
import { expect } from 'storybook/test';
import '@home/spec.css';
import '@home/spec.js';
import { PART, frame } from '../_shared/parts.js';
import { PHONE } from '../_shared/layers.js';

const check = (id, title, state, purpose, extra = {}) => ({
  id: `unit:${id}`, kind: 'check', title, suite: extra.suite || 'unit', file: extra.file || 'tests/test_home.py',
  line: extra.line || 12, status: state === 'fail' ? 'fail' : state === 'notrun' ? 'skip' : 'pass', state,
  stale: !!extra.stale, purpose, purposes: purpose ? { [extra.feature || 'DM-1']: purpose } : {},
  run_id: 'spec-20261016T120000-0a1b2c3d-unit', sha: '0a1b2c3d4e5f', dirty: false, run_t: '2026-10-16T12:00:00-07:00',
  message: state === 'fail' ? 'AssertionError: 2 != 3' : null, children: [],
  // a regression check carries the report it guards (docs/peps/0007, "Bugs"): per feature, and on the row it under that feature
  bugs: extra.bug ? { [extra.feature || 'DM-1']: extra.bug } : {}, bug: extra.bug || null,
});
function roll(n) {
  if (n.kind === 'check') return [n];
  const mine = [].concat(...(n.children || []).map(roll));
  const uniq = [...new Map(mine.map((c) => [c.id, c])).values()];
  const rank = { fail: 0, pass: 1, notrun: 2, notests: 3 };
  n.state = uniq.length ? uniq.map((c) => c.state).sort((a, b) => rank[a] - rank[b])[0] : 'notests';
  n.total = uniq.length;
  n.passed = uniq.filter((c) => c.state === 'pass').length;
  n.failed = uniq.filter((c) => c.state === 'fail').length;
  n.skipped = uniq.filter((c) => c.state === 'notrun').length;
  n.stale = uniq.filter((c) => c.stale).length;
  n.suites = [...new Set(uniq.map((c) => c.suite))];
  // distinct reports under the node; one report guarded by several checks counts once, failing while any of them fails
  const reports = new Map();
  for (const c of uniq) if (c.bug) reports.set(c.bug.bug, (reports.get(c.bug.bug) || false) || c.state === 'fail');
  n.bugs = { total: reports.size, failing: [...reports.values()].filter(Boolean).length };
  n.last_run = uniq.length ? { t: '2026-10-16T12:00:00-07:00', sha: '0a1b2c3d4e5f' } : null;
  return uniq;
}
const feature = (id, title, status, children) => ({ id: `feature:${id}`, kind: 'feature', title, children,
  feature: { id, status, path: `features/${id} - ${title}.md`, area: 'home', description: `${title}.`, intent: '' } });
function tree({ stale = false, long = false, empty = false, regression = false } = {}) {
  const t = long ? ' when the page is narrow and the reviewer has opened every group at once, on a slow machine' : '';
  const root = { id: 'track', kind: 'track', title: 'Demo track', children: [
    { id: 'area:home', kind: 'area', title: 'Home', children: [
      feature('DM-1', `Rows on one grid${t}`, 'done', empty ? [] : [
        check('a', 'test_rows_share_one_x', 'pass', `Every row's State cell starts at the same x${t}`, { stale }),
        check('b', 'test_rows_survive_a_reload', 'pass', 'The view survives a reload', { stale })]),
      feature('DM-2', 'Rename in place', 'review', empty ? [] : [
        check('c', 'test_rename_keeps_the_old_title', 'fail', 'A failed write keeps the old title', { feature: 'DM-2',
          bug: regression ? { bug: 'Renaming a title lost what I typed', reported: '2026-10-16', source: 'chat' } : null }),
        check('d', 'test_rename_round_trip', 'pass', 'Enter saves the new title through the fence', { feature: 'DM-2' })]),
      feature('DM-5', 'Phone drawer', 'backlog', empty ? [] : [check('e', 'test_drawer', 'notrun', 'The drawer opens at 390 px', { feature: 'DM-5' })]),
    ] },
    { id: 'area:data', kind: 'area', title: 'Data / Backend', children: [feature('DM-3', 'Board writes', 'done', [])] },
  ] };
  if (!empty) root.children.push({ id: 'unlinked:unit', kind: 'unlinked', title: 'Unlinked checks · unit', children: [check('f', 'test_helper_parses_dates', 'pass', null)] });
  roll(root);
  return root;
}
const OPEN_ALL = { 'feature:DM-1': true, 'feature:DM-2': true, 'feature:DM-5': true, 'unlinked:unit': true };
const rows = (root) => [...root.querySelectorAll('[data-testid="vt-spec-row"]')];
const rowOf = (root, id) => root.querySelector(`[data-testid="vt-spec-row"][data-node="${id}"]`);

export default {
  title: 'Patterns/Spec tree',
  tags: ['autodocs'],
  parameters: { ...PART, docs: { description: { component: 'The Spec tab\'s tree: each feature note (grouped by area) with the tests that prove it, '
    + 'every state computed from the latest runs, never typed. Notion\'s row: the status dot, a chevron that shows on hover and folds, the title that '
    + 'opens the side peek, passed / total on the right, Re-run on hover. A failure rolls up to every ancestor. Under a feature a test reads as its purpose '
    + '(the sentence its marker gives); a test whose file changed since its run says "ran on <sha>, before the latest change". `VT.ui.specTree(props)`.' } } },
  argTypes: {
    root: { control: 'object', description: '`props.root`: vt-spec-tree/1 `root` (track → area → feature → check); null while reading', table: { type: { summary: 'Node | null' } } },
    open: { control: 'object', description: '`props.open`: node id → open, over the default (the track and its areas open)' },
    busy: { control: 'boolean', description: '`props.busy`: a run is going; Re-run is disabled' },
    canRun: { control: 'boolean', description: '`props.canRun`: whether Re-run is offered (the hub serves no writes)' },
    selected: { control: 'text', description: '`props.selected`: the node the side peek shows' },
    error: { control: 'text', description: '`props.error`: why the tree could not be read' },
  },
  args: { root: tree(), open: OPEN_ALL, busy: false, canRun: true, selected: null, error: '' },
  render: (args) => frame(window.VT.ui.specTree(args)),
};

export const Default = {
  play: async ({ canvasElement }) => {
    // a failing test rolls up to its feature, its area and the track
    for (const id of ['feature:DM-2', 'area:home', 'track']) await expect(rowOf(canvasElement, id).dataset.state).toBe('fail');
    await expect(rowOf(canvasElement, 'feature:DM-1').dataset.state).toBe('pass');
    await expect(rowOf(canvasElement, 'feature:DM-5').dataset.state).toBe('notrun');
    await expect(rowOf(canvasElement, 'feature:DM-3').dataset.state).toBe('notests');
    await expect(rowOf(canvasElement, 'feature:DM-3').textContent).toMatch(/No tests/);
    await expect(rowOf(canvasElement, 'track').querySelector('.vst-n').textContent).toBe('4/6');
    // under a feature a test reads as its purpose, its name after it
    const test = rowOf(canvasElement, 'unit:a');
    await expect(test.querySelector('.vst-t').textContent).toBe('Every row\'s State cell starts at the same x');
    await expect(test.querySelector('.vst-name').textContent).toMatch(/test_rows_share_one_x/);
    await expect(rows(canvasElement).every((r) => Number(getComputedStyle(r).paddingLeft.replace('px', '')) >= 6)).toBe(true);
  },
};
/** Before any run: every feature has no tests yet, in words, never a zero that reads like a failure. */
export const NotMeasured = {
  name: 'Not measured',
  args: { root: tree({ empty: true }), open: {} },
  play: async ({ canvasElement }) => {
    await expect(rowOf(canvasElement, 'track').dataset.state).toBe('notests');
    await expect(canvasElement.querySelectorAll('[data-testid="vt-spec-rerun"]').length).toBe(0);
  },
};
/** Folded by default: the track and its areas open, features folded with their counts. */
export const Folded = {
  args: { open: {} },
  play: async ({ canvasElement }) => {
    await expect(rowOf(canvasElement, 'feature:DM-1').getAttribute('aria-expanded')).toBe('false');
    await expect(rowOf(canvasElement, 'unit:a')).toBeNull();
    await expect(rowOf(canvasElement, 'feature:DM-1').querySelector('.vst-n').textContent).toBe('2/2');
  },
};
/** The file changed after the run: the state stays its result, the last-run line says so. */
export const Stale = {
  args: { root: tree({ stale: true }) },
  play: async ({ canvasElement }) => {
    await expect(rowOf(canvasElement, 'feature:DM-1').dataset.state).toBe('pass');
    await expect(rowOf(canvasElement, 'feature:DM-1').querySelector('[data-testid="vt-spec-stale"]').textContent).toBe('ran on 0a1b2c3, before the latest change');
  },
};
export const Busy = {
  args: { busy: true },
  play: async ({ canvasElement }) => {
    await expect([...canvasElement.querySelectorAll('[data-testid="vt-spec-rerun"]')].every((b) => b.disabled)).toBe(true);
  },
};
/** A regression check: a small bug glyph on its row (no new state colour), and its feature counts "N bugs · M still failing". */
export const Regressions = {
  args: { root: tree({ regression: true }) },
  play: async ({ canvasElement }) => {
    const test = rowOf(canvasElement, 'unit:c');
    await expect(test.querySelector('[data-testid="vt-spec-bug"]')).not.toBeNull();
    await expect(test.querySelector('[data-testid="vt-spec-bug"]').title).toBe('Reported Oct 16: “Renaming a title lost what I typed” (chat)');
    await expect(test.dataset.state).toBe('fail');
    await expect(rowOf(canvasElement, 'feature:DM-2').querySelector('[data-testid="vt-spec-bugs"]').textContent).toBe('1 bug · 1 still failing');
    await expect(rowOf(canvasElement, 'unit:d').querySelector('[data-testid="vt-spec-bug"]')).toBeNull();
    await expect(rowOf(canvasElement, 'feature:DM-1').querySelector('[data-testid="vt-spec-bugs"]')).toBeNull();
  },
};
export const LongText = { name: 'Long text', args: { root: tree({ long: true }) } };
export const ReadFailed = {
  name: 'Read failed',
  args: { root: null, error: 'HTTP 422: suite x: runner must be one of unittest, vitest, harness' },
  play: async ({ canvasElement }) => { await expect(canvasElement.querySelector('[data-testid="vt-spec-error"]').textContent).toMatch(/runner must be one of/); },
};
export const Phone = { name: 'Phone · 390', ...PHONE };
