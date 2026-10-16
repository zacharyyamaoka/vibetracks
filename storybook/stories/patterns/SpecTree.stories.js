// spec.js#VT.ui.specTree(props): the track's computed feature tree (docs/peps/0007). Area → feature → test, every
// state from the latest runs: pass, fail, not run yet, no tests; a test whose file changed since its run says so on
// its last-run line instead of changing colour. Synthetic data only (this repo is public).
import { expect } from 'storybook/test';
import '@home/spec.css';
import '@home/media.css';
import '@home/media.js';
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
// ------------------------------------------------------------------ views (docs/peps/0007, "Views and debug runs")
/** One test under two features, one feature under two areas: each placement says "also under …" and every count is
 *  over distinct tests, so the track still counts 7 tests, not 9. */
function shared() {
  const root = tree();
  const home = root.children[0];
  const both = check('g', 'test_rename_keeps_rows', 'pass', 'A rename keeps the row on the grid', { feature: 'DM-1' });
  both.features = ['DM-1', 'DM-2'];
  both.purposes = { 'DM-1': 'A rename keeps the row on the grid', 'DM-2': 'A rename keeps its row' };
  home.children[0].children.push(Object.assign({}, both, { feature: 'DM-1', also: [{ id: 'feature:DM-2', title: 'Rename in place', label: 'DM-2' }] }));
  home.children[1].children.push(Object.assign({}, both, { feature: 'DM-2', purpose: 'A rename keeps its row', also: [{ id: 'feature:DM-1', title: 'Rows on one grid', label: 'DM-1' }] }));
  const writes = feature('DM-6', 'Shared rows', 'ready', [check('h', 'test_shared_rows', 'pass', 'Shared rows read the same in both areas', { feature: 'DM-6' })]);
  root.children[0].children.push(Object.assign({}, writes, { also: [{ id: 'area:data', title: 'Data / Backend', label: 'Data / Backend' }] }));
  root.children[1].children.push(Object.assign({}, writes, { also: [{ id: 'area:home', title: 'Home', label: 'Home' }] }));
  roll(root);
  return root;
}
const SUITES = [{ id: 'unit', title: 'Unit checks' }];
const distinctRows = (root) => new Set(rows(root).filter((r) => r.dataset.kind === 'check').map((r) => r.dataset.node));
export const AlsoUnder = {
  name: 'Also under',
  args: { root: shared(), open: { ...OPEN_ALL, 'feature:DM-6': true } },
  play: async ({ canvasElement }) => {
    const chips = [...canvasElement.querySelectorAll('[data-testid="vt-spec-also"]')].map((c) => c.textContent);
    await expect(chips).toEqual(['also under DM-2', 'also under DM-1', 'also under Data / Backend', 'also under Home']);
    // the test under DM-1 and DM-2 is drawn twice and counted once; DM-6 is drawn in both areas and counted once
    await expect(rowOf(canvasElement, 'track').querySelector('.vst-n').textContent).toBe('6/8');
    await expect(Number(rowOf(canvasElement, 'track').querySelector('.vst-n').textContent.split('/')[1])).toBe(distinctRows(canvasElement).size);
  },
};
/** Flat: every test once (a test under two features is one row), with a filter and a sort; the count is the run's. */
export const Flat = {
  args: { root: shared(), view: 'flat' },
  play: async ({ canvasElement }) => {
    const list = canvasElement.querySelector('[data-testid="vt-spec-tree"]');
    await expect(list.dataset.view).toBe('flat');
    await expect(rows(canvasElement).length).toBe(8);
    await expect(canvasElement.querySelector('[data-testid="vt-spec-flat-count"]').textContent).toBe('8 tests');
    await expect(rows(canvasElement)[0].dataset.state).toBe('fail');
    const both = rowOf(canvasElement, 'unit:g');
    await expect(both.querySelector('.vst-feats').textContent).toBe('DM-1 · DM-2');
  },
};
export const FlatFiltered = {
  name: 'Flat · filtered',
  args: { root: shared(), view: 'flat', filter: 'rename', sort: 'name' },
  play: async ({ canvasElement }) => {
    await expect(canvasElement.querySelector('[data-testid="vt-spec-flat-count"]').textContent).toBe('3 of 8 tests');
    await expect(rows(canvasElement).map((r) => r.dataset.node).sort()).toEqual(['unit:c', 'unit:d', 'unit:g']);
    await expect(canvasElement.querySelector('[data-testid="vt-spec-sort"]').value).toBe('name');
  },
};
/** By suite / file: the same distinct tests grouped by where they live, never by a folder of features. */
export const BySuiteFile = {
  name: 'By suite / file',
  args: { root: shared(), view: 'suite', suites: SUITES, open: { 'file:unit:tests/test_home.py': true } },
  play: async ({ canvasElement }) => {
    await expect(rowOf(canvasElement, 'suite:unit').querySelector('.vst-t').textContent).toBe('Unit checks');
    await expect(rowOf(canvasElement, 'suite:unit').querySelector('.vst-n').textContent).toBe('6/8');
    await expect(rowOf(canvasElement, 'file:unit:tests/test_home.py').dataset.state).toBe('fail');
    await expect(distinctRows(canvasElement).size).toBe(8);
  },
};
/** Failing first: the tree with every level ordered fail, not run yet, pass, no tests; failing branches open. */
export const FailingFirst = {
  name: 'Failing first',
  args: { root: tree(), view: 'failing', open: {} },
  play: async ({ canvasElement }) => {
    const features = rows(canvasElement).filter((r) => r.dataset.kind === 'feature').map((r) => r.dataset.node);
    await expect(features.slice(0, 3)).toEqual(['feature:DM-2', 'feature:DM-5', 'feature:DM-1']);
    await expect(rowOf(canvasElement, 'feature:DM-2').getAttribute('aria-expanded')).toBe('true');
    await expect(rowOf(canvasElement, 'feature:DM-1').getAttribute('aria-expanded')).toBe('false');
  },
};
/** The four views, as the Spec tab shows them above the tree. */
export const ViewSwitch = {
  name: 'View switch',
  render: () => frame(window.VT.ui.specViews('flat')),
  play: async ({ canvasElement }) => {
    const pressed = [...canvasElement.querySelectorAll('[data-testid="vt-spec-view"]')].map((b) => [b.textContent, b.getAttribute('aria-pressed')]);
    await expect(pressed).toEqual([['By feature', 'false'], ['Flat', 'true'], ['By suite / file', 'false'], ['Failing first', 'false']]);
  },
};
/** Every row offers Re-run and Re-run with debug. */
export const DebugRerun = {
  name: 'Re-run with debug',
  play: async ({ canvasElement }) => {
    const row = rowOf(canvasElement, 'feature:DM-2');
    await expect(row.querySelector('[data-testid="vt-spec-rerun"]').dataset.mode).toBe('headless');
    await expect(row.querySelector('[data-testid="vt-spec-rerun-debug"]').dataset.mode).toBe('debug');
    await expect(row.querySelector('[data-testid="vt-spec-rerun-debug"]').getAttribute('aria-label')).toBe('Re-run unit with debug');
  },
};
/** A debug run's test peek: its pictures and video in the media grid, its log folded, the trace as a download with
 *  the command that opens it locally, its links; a bug test never seen red says so. Synthetic files: the thumbnails
 *  show "couldn't load" here, since Storybook serves no /spec/artifact. */
export const TestPeekDebug = {
  name: 'Test peek · a debug run',
  render: () => {
    const c = Object.assign(check('c', 'test_rename_keeps_the_old_title', 'pass', 'A failed write keeps the old title', {
      feature: 'DM-2', bug: { bug: 'Renaming a title lost what I typed', reported: '2026-10-16', source: 'chat' } }), {
      mode: 'debug', features: ['DM-2'],
      red_first: { never_red: true, changed_with_fix: false, first_red: null, first_green: null },
      attachments: [
        { name: 'Screenshot at the check', source: 'spec-x-browser/home_b2/check-1/screenshot.png', type: 'image/png' },
        { name: 'Video of the context', source: 'spec-x-browser/home_b2/_contexts/1/page.webm', type: 'video/webm' },
        { name: 'Playwright trace', source: 'spec-x-browser/home_b2/_contexts/1/trace.zip', type: 'application/zip' },
        { name: 'server log', source: 'spec-x-python/t/server-log.txt', type: 'text/plain' }],
      links: [{ name: 'PEP 0007', url: 'https://github.com/zacharyyamaoka/vibetracks/blob/main/docs/peps/0007-feature-tree-computed-spec.md', type: 'link' }] });
    return frame(window.VT.spec.checkBody(c, 'demo', '/home/me/.local/share/vibetracks/spec/demo'), { width: 560 });
  },
  play: async ({ canvasElement }) => {
    await expect(canvasElement.querySelector('[data-testid="vt-spec-peek-never-red"]').textContent).toMatch(/^Never seen red\./);
    await expect(canvasElement.querySelectorAll('[data-testid="vt-spec-peek-media"] .vt-media-tile').length).toBe(2);
    await expect(canvasElement.querySelector('[data-testid="vt-spec-peek-trace-link"]').hasAttribute('download')).toBe(true);
    await expect(canvasElement.querySelector('[data-testid="vt-spec-peek-trace-cmd"]').textContent)
      .toBe('npx playwright show-trace /home/me/.local/share/vibetracks/spec/demo/artifacts/spec-x-browser/home_b2/_contexts/1/trace.zip');
    await expect(canvasElement.querySelector('[data-testid="vt-spec-peek-log"]').open).toBe(false);
    await expect(canvasElement.querySelector('[data-testid="vt-spec-peek-link"]').rel).toBe('noopener noreferrer');
  },
};
export const LongText = { name: 'Long text', args: { root: tree({ long: true }) } };
export const ReadFailed = {
  name: 'Read failed',
  args: { root: null, error: 'HTTP 422: suite x: runner must be one of unittest, vitest, harness' },
  play: async ({ canvasElement }) => { await expect(canvasElement.querySelector('[data-testid="vt-spec-error"]').textContent).toMatch(/runner must be one of/); },
};
export const Phone = { name: 'Phone · 390', ...PHONE };
