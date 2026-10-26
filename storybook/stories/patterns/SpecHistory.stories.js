// spec-history.js#VT.ui.specHistory(props): the Spec tab's History view (docs/peps/0012 §4, V1). Tests grouped by area
// down, the release branch's first-parent commits across (oldest → newest, short sha heads), a cell per test per
// commit: pass, fail, flaky (its own purple), infra (hatched), skip, not run (empty). Lane runs sit under it, "not
// counted". The data is the golden fixture's grid, byte for byte the frozen view fixture (synthetic).
import { expect } from 'storybook/test';
import '@home/spec.css';
import '@home/spec-history.css';
import '@home/spec.js';
import '@home/spec-history.js';
import grid from '../../../fixtures/spaces/work/producers/spec-t-history/history_grid.json';
import { PART, frame } from '../_shared/parts.js';
import { PHONE } from '../_shared/layers.js';

const cell = (root, sha, test) => root.querySelector(`[data-testid="vt-history-cell"][data-sha^="${sha}"][data-test$="${test}"]`);
const bg = (el) => getComputedStyle(el).backgroundColor;

export default {
  title: 'Patterns/Spec history',
  tags: ['autodocs'],
  parameters: { ...PART, docs: { description: { component: 'The Spec tab\'s fifth view: what each test did at each commit on the release branch, '
    + 'oldest on the left, so "an exact point where things started to go badly" reads off one column. Every state is the spec producer\'s '
    + '(history_grid.json); flaky is its own purple and infra is hatched, because neither is a regression. Each cell opens the side peek. '
    + '`VT.ui.specHistory(props)`.' } } },
  argTypes: {
    grid: { control: 'object', description: '`props.grid`: vt-spec-history-grid/1 as the producer wrote it; null while reading', table: { type: { summary: 'Grid | null' } } },
    selected: { control: 'text', description: '`props.selected`: the cell the side peek shows, `<sha>|<test id>`' },
    greenOpen: { control: 'boolean', description: '`props.greenOpen`: the summary row of tests green at every tested commit is open' },
    error: { control: 'text', description: '`props.error`: why the grid could not be read' },
  },
  args: { grid, selected: null, error: '', greenOpen: false },
  render: (args) => frame(window.VT.ui.specHistory(args)),
};

export const Default = {
  play: async ({ canvasElement }) => {
    const cols = [...canvasElement.querySelectorAll('[data-testid="vt-history-col"]')];
    await expect(cols.map((c) => c.dataset.sha.slice(0, 2))).toEqual(['01', '02', '03', '04', '05', '06', '07', '08', '09', '10', '11', '12']);
    await expect(cols.every((c, i) => i === 0 || c.getBoundingClientRect().x > cols[i - 1].getBoundingClientRect().x)).toBe(true);
    await expect(cols[8].textContent).toBe('09aaaaa');
    // the producer's cells, drawn as they are: red from the 9th, the 8th never ran, the 3rd an infra error
    await expect(cell(canvasElement, '09aaaaa', 'test_configured_kinematic_pick').dataset.state).toBe('fail');
    await expect(cell(canvasElement, '08aaaaa', 'test_configured_kinematic_pick').dataset.state).toBe('none');
    await expect(cell(canvasElement, '03aaaaa', 'test_configured_kinematic_pick').dataset.state).toBe('infra');
    const flaky = bg(cell(canvasElement, '05aaaaa', 'test_collision_batch_integration'));
    await expect(flaky).not.toBe(bg(cell(canvasElement, '09aaaaa', 'test_configured_kinematic_pick')));
    await expect(flaky).not.toBe(bg(cell(canvasElement, '01aaaaa', 'test_configured_kinematic_pick')));
    // rows grouped by area, in the grid's order
    await expect([...canvasElement.querySelectorAll('.vsh-area th')].map((t) => t.textContent)).toEqual(['Kinematic pick', 'Sim']);
    await expect(canvasElement.querySelector('[data-testid="vt-history-red-since"]').textContent).toMatch(/09aaaaa/);
    // the lane run is listed apart and said not counted; it is in no cell
    await expect(canvasElement.querySelector('[data-testid="vt-history-lane"]').textContent).toMatch(/not counted/);
    await expect(canvasElement.querySelectorAll('[data-testid="vt-history-cell"]').length).toBe(36);
  },
};
/** The peek's cell is marked in the grid. */
export const Selected = {
  args: { selected: '09aaaaaaaaaa|tests/test_kinematic_pick.py::test_configured_kinematic_pick' },
  play: async ({ canvasElement }) => {
    await expect(cell(canvasElement, '09aaaaa', 'test_configured_kinematic_pick').classList.contains('sel')).toBe(true);
    await expect(canvasElement.querySelectorAll('.vsh-c.sel').length).toBe(1);
  },
};
/** A cell's side peek: the test, the commit, its first red and last green (7-character shas), the gap, the latest
 *  failure and the run's log. */
export const CellPeek = {
  name: 'Cell peek',
  render: () => frame(window.VT.specHistory.cellBody(grid, '09aaaaaaaaaa|tests/test_kinematic_pick.py::test_configured_kinematic_pick', 't-history'), { width: 560 }),
  play: async ({ canvasElement }) => {
    await expect(canvasElement.querySelector('[data-testid="vt-history-peek-first-red"]').textContent).toMatch(/09aaaaa/);
    await expect(canvasElement.querySelector('[data-testid="vt-history-peek-last-green"]').textContent).toMatch(/07aaaaa/);
    await expect(canvasElement.querySelector('[data-testid="vt-history-peek-gap"]').textContent).toMatch(/08aaaaa/);
    await expect(canvasElement.querySelector('[data-testid="vt-history-peek-message"]').textContent).toMatch(/joint 3 exceeds limit/);
    await expect(canvasElement.querySelector('[data-testid="vt-history-peek-state"]').textContent).toBe('Fail');
  },
};
/** Before the producer has written a commit: said, never an empty grid. */
export const NoCommits = {
  name: 'No commits yet',
  args: { grid: { ...grid, commits: [], tests: [], lane_runs: [] } },
  play: async ({ canvasElement }) => {
    await expect(canvasElement.querySelector('[data-testid="vt-history-empty"]').textContent).toMatch(/No commit on main/);
  },
};
/** A real-sized suite (round 3): the failing row leads whatever its name, and the tests green at every tested commit
 *  fold into one closed summary row whose rows are not drawn at all. Synthetic: the fixture grid plus 40 all-green tests. */
const big = { ...grid, tests: [...Array.from({ length: 40 }, (_, i) => ({ id: `tests/test_a.py::test_green_${i}`, title: `test_green_${i}`,
  file: 'tests/test_a.py', suite: 'tests', area: 'Alpha', cells: Object.fromEntries(grid.commits.filter((c) => c.sha !== '08aaaaaaaaaa').map((c) => [c.sha, 'pass'])),
  first_red: null, last_green: '12aaaaaaaaaa', gap: [], message: null })), ...grid.tests] };
export const LargeSuite = {
  name: 'Large suite · failing first, green folded',
  args: { grid: big },
  play: async ({ canvasElement }) => {
    const order = [...canvasElement.querySelectorAll('.vsh-row')].map((r) => r.dataset.test.split('::').pop());
    await expect(order).toEqual(['test_configured_kinematic_pick', 'test_kinematic_pick_contract', 'test_collision_batch_integration']);
    const fold = canvasElement.querySelector('[data-testid="vt-history-green"]');
    await expect(fold.textContent).toBe('40 tests passed at every tested commit');
    await expect(fold.getAttribute('aria-expanded')).toBe('false');
    // folded rows are not in the DOM: no hidden cell to click
    await expect(canvasElement.querySelectorAll('[data-test^="tests/test_a.py"]').length).toBe(0);
    await expect(canvasElement.querySelectorAll('[data-testid="vt-history-cell"]').length).toBe(36);
  },
};
export const LargeSuiteOpen = {
  name: 'Large suite · green opened',
  args: { grid: big, greenOpen: true },
  play: async ({ canvasElement }) => {
    await expect(canvasElement.querySelector('[data-testid="vt-history-green"]').getAttribute('aria-expanded')).toBe('true');
    await expect(canvasElement.querySelectorAll('[data-testid="vt-history-cell"]').length).toBe(36 + 40 * 12);
  },
};
/** No green before the first red in the window: the row says "red since at least", and the peek's gap is "untested
 *  before the first red", never "between the last green and the first red". */
const unbounded = { ...grid, tests: grid.tests.map((t) => (t.first_red ? { ...t, last_green: null, gap: ['08aaaaaaaaaa'],
  cells: Object.fromEntries(Object.entries(t.cells).filter(([sha]) => +sha.slice(0, 2) >= 9)) } : t)) };
export const RedSinceAtLeast = {
  name: 'Red since at least',
  args: { grid: unbounded },
  play: async ({ canvasElement }) => {
    const note = canvasElement.querySelector('[data-testid="vt-history-red-since"]');
    await expect(note.textContent).toBe('red since at least 09aaaaa');
    await expect(note.title).toBe('no earlier green in this window');
  },
};
export const RedSinceAtLeastPeek = {
  name: 'Red since at least · peek',
  render: () => frame(window.VT.specHistory.cellBody(unbounded, '09aaaaaaaaaa|tests/test_kinematic_pick.py::test_configured_kinematic_pick', 't-history'), { width: 560 }),
  play: async ({ canvasElement }) => {
    const gap = canvasElement.querySelector('[data-testid="vt-history-peek-gap"]').textContent;
    await expect(gap).toMatch(/untested before the first red/);
    await expect(gap).not.toMatch(/last green/);
  },
};
export const Reading = { args: { grid: null } };
export const Unreadable = { args: { grid: null, error: 'HTTP 404' } };
/** 390 px: the grid scrolls sideways inside its own box; the page never does. */
export const Phone = {
  ...PHONE,
  play: async ({ canvasElement }) => {
    const wrap = canvasElement.querySelector('.vsh-wrap');
    await expect(wrap.scrollWidth).toBeGreaterThan(wrap.clientWidth);
    await expect(document.documentElement.scrollWidth).toBeLessThanOrEqual(document.documentElement.clientWidth + 1);
  },
};
