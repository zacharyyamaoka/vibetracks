// panel.js · <vt-panel>: the panel of test results, live output and the processes behind them (docs/peps/0007,
// "Processes"). Zach, Oct 20: "When I run tests ... a bottom panel popped up like in an IDE that showed the results".
// The reference is VS Code's Panel; V2 and V3 are the other two docks he asked to see beside it. The panel is mounted
// in a frame here (`VT.panel.mount({host, embed: true, source})`) with a synthetic source standing in for
// GET ../processes, ../<results_url> and ../<log_url>&offset=; the page mounts the same element on <body>.
// Synthetic data only (this repo is public).
import { expect } from 'storybook/test';
import '@home/panel.css';
import '@home/panel.js';
import { PART, until } from '../_shared/parts.js';
import { PHONE } from '../_shared/layers.js';

const T0 = Date.parse('2026-10-20T12:00:00-07:00');
const iso = (s) => new Date(T0 + s * 1000).toISOString();
const cancel = (id) => ({ route: 'spec-run', body: { track: 'demo', action: 'cancel', process: id } });
const proc = (id, state, label, start, end, extra = {}) => ({
  id, kind: 'spec-run', label, track: 'demo', state, started_at: iso(start), ended_at: end == null ? null : iso(end),
  log_url: `spec/log?track=demo&process=${id}`, results_url: `spec/results?track=demo&process=${id}`,
  cancel: state === 'running' ? cancel(id) : null, head_line: 'HEAD 0a1b2c3d4e5f;', ...extra,
});
const test = (id, title, status, file, line, extra = {}) => ({ id: `unit:${id}`, title, status, duration_s: extra.d ?? 0.04, file, line, message: extra.message || null });
/** A failing run: two suites, failing tests first (as /spec/results orders them), the passed folded. */
function failing(p) {
  const unit = [test('rename', 'test_rename_keeps_the_old_title', 'fail', 'tests/test_rename.py', 41, { message: 'AssertionError: \'Old\' != \'New\'' }),
    test('drawer', 'test_drawer_opens_at_390', 'fail', 'tests/test_drawer.py', 12, { message: 'AssertionError: 412 not less than or equal to 390' }),
    test('skip', 'test_on_another_machine', 'skip', 'tests/test_hosts.py', 8),
    ...Array.from({ length: 6 }, (_, i) => test(`ok${i}`, `test_rows_share_one_grid_${i}`, 'pass', 'tests/test_grid.py', 10 + i))];
  const backend = Array.from({ length: 4 }, (_, i) => test(`b${i}`, `test_route_${i}`, 'pass', 'clank/backend/test_server.py', 20 + i));
  return { schema: 'vt-process-results/1', process: p, head_line: p.head_line, running: null, pending: [],
    totals: { run: 12, passed: 10, failed: 2, skipped: 1, checks: 13 },
    suites: [
      { suite: 'unit', title: 'Unit checks', run_id: `${p.id}-unit`, metrics: { run: 8, passed: 6, failed: 2, skipped: 1, duration_s: 41.2 }, tests: unit },
      { suite: 'backend', title: 'Backend tests', run_id: `${p.id}-backend`, metrics: { run: 4, passed: 4, failed: 0, skipped: 0, duration_s: 6.1 }, tests: backend }] };
}
const RUNNING = proc('spec-run-4', 'running', 'Demo track · storybook · headless', 600, null, { progress: { suite: 'storybook', suite_started_at: iso(600), passed: 12, failed: 1, done: [] } });
const PASSED = proc('spec-run-3', 'passed', 'Demo track · backend · headless', 400, 420);
const FAILED = proc('spec-run-2', 'failed', 'Demo track · every suite · headless', 200, 290);
const CANCELLED = proc('spec-run-1', 'cancelled', 'Demo track · browser · debug', 100, 130, { note: 'stopped from the page' });
const LOG = '\x1b[2mHEAD 0a1b2c3d4e5f;\x1b[0m\nsuite storybook (vitest) · target headless · mode headless\n'
  + ' \x1b[32m✓\x1b[0m stories/patterns/SpecTree.stories.js (12 tests) 812ms\n \x1b[31m✗\x1b[0m stories/patterns/Pivot.stories.js > Rollups\n'
  + '   \x1b[31mAssertionError: expected 4 to be 5\x1b[0m\n';

/** A source over the four processes; the running one's log gains a line per read (Output follows it). */
function source({ list = [RUNNING, PASSED, FAILED, CANCELLED], grow = true } = {}) {
  let reads = 0;
  const text = (p) => p.state === 'running' ? LOG + Array.from({ length: 30 + (grow ? reads : 0) }, (_, i) => ` \x1b[32m✓\x1b[0m stories/part-${i}.stories.js (${3 + (i % 5)} tests) ${200 + i * 7}ms`).join('\n') + '\n'
    : `HEAD 0a1b2c3d4e5f;\nsuite unit (unittest) · target headless\nRan 13 tests\n${p.state === 'cancelled' ? 'CANCELLED: stopped from the page\n' : 'FAILED (failures=2, skipped=1)\n'}`;
  return {
    processes: async () => list,
    results: async (p) => (p.state === 'running'
      ? { schema: 'vt-process-results/1', process: p, head_line: p.head_line, suites: [], totals: { run: 0, passed: 0, failed: 0, skipped: 0, checks: 0 }, running: { suite: 'storybook', title: 'Storybook play tests', started_at: p.started_at }, pending: ['browser'] }
      : p.state === 'cancelled' ? { schema: 'vt-process-results/1', process: p, head_line: p.head_line, suites: [], totals: {}, running: null, pending: [] } : failing(p)),
    log: async (p, offset) => {
      reads += 1;
      const bytes = new TextEncoder().encode(text(p));
      const start = offset == null ? 0 : Math.min(offset, bytes.length);
      return { start, size: bytes.length, bytes: bytes.slice(start) };
    },
  };
}

/** The frame: a main area with page text behind the panel, the panel docked in it as on the page. */
function mount(args) {
  const host = document.createElement('div');
  host.className = 'sb-panel-host';
  host.dataset.testid = 'sb-panel-host';
  host.style.cssText = `position:relative;overflow:hidden;height:${args.height || 560}px;width:100%;border-radius:8px;box-shadow:inset 0 0 0 1px var(--line);background:var(--page)`;
  host.innerHTML = '<div style="padding:18px 22px;color:var(--ink-2)"><h1 style="margin:0 0 6px">Demo track</h1><p>The track page sits here; the panel docks over the main area, never under the sidebar.</p></div>';
  const VT = window.VT;
  VT.panel.mount({ host, embed: true, source: source(args) });
  VT.panel.setVariant(args.variant);
  VT.panel.setMax(false);
  VT.panel.setSize({ h: 280, w: 420 });
  if (args.open) VT.panel.open({ tab: args.tab }); else VT.panel.close();
  if (args.maximized) VT.panel.setMax(true);
  return host;
}
const panel = (root) => root.querySelector('vt-panel');
const tabOf = (root) => root.querySelector('.vpn-tab[aria-selected="true"]');
const ctrlJ = () => document.dispatchEvent(new KeyboardEvent('keydown', { key: 'j', ctrlKey: true, bubbles: true, cancelable: true }));

export default {
  title: 'Patterns/Bottom panel',
  tags: ['autodocs'],
  parameters: { ...PART, docs: { description: { component: 'The panel (VS Code\'s Panel; Zach, Oct 20): **Test results** (the run as suite › failing tests first, '
    + 'with counts, durations and its HEAD), **Output** (a live log per process with a channel picker, ANSI colours, follow / scroll lock, find and clear) and '
    + '**Processes** (every process newest first, with Stop while it runs). Ctrl+J toggles it, the sash on its top edge resizes it, maximize fills the main area; '
    + 'it opens itself when a test run starts. Three docks over the same contents: V1 the VS Code panel, V2 Claude\'s side panel (default since Zach picked it, Oct 20) with a Background '
    + 'tasks card, V3 a status pill. `VT.panel.mount({host, embed, source})`.' } } },
  argTypes: {
    variant: { control: 'inline-radio', options: ['panel', 'side', 'pill'], description: 'The dock: V1 the VS Code panel, V2 Claude\'s side panel, V3 the status pill (the page\'s Prototype drop-down)' },
    open: { control: 'boolean', description: 'Open (Ctrl+J toggles it)' },
    tab: { control: 'inline-radio', options: ['results', 'output', 'processes'], description: 'The tab in front' },
    maximized: { control: 'boolean', description: 'Maximized: the panel fills the main area' },
    height: { control: { type: 'number', min: 320, max: 900 }, description: 'The frame\'s height (the main area)' },
  },
  args: { variant: 'panel', open: true, tab: 'results', maximized: false, height: 560 },
  render: (args) => mount(args),
};

/** Closed: nothing on the page until Ctrl+J (VS Code's toggle) or a run's start. */
export const Closed = {
  args: { open: false },
  play: async ({ canvasElement }) => {
    await expect(panel(canvasElement).hidden).toBe(true);
    ctrlJ();
    await until(() => !panel(canvasElement).hidden, 'Ctrl+J opens the panel');
    await expect(tabOf(canvasElement).dataset.tab).toBe('results');
    ctrlJ();
    await until(() => panel(canvasElement).hidden, 'Ctrl+J closes it again');
  },
};
/** A failing run in front: its failing tests lead, the passed are folded, the counts and HEAD in the head row. */
export const FailingRun = {
  name: 'Test results · a failing run',
  render: (args) => { const host = mount(args); window.VT.panel.select(FAILED.id); return host; },
  play: async ({ canvasElement }) => {
    await until(() => canvasElement.querySelector('[data-testid="vt-panel-counts"]'), 'the run\'s counts');
    await expect(canvasElement.querySelector('[data-testid="vt-panel-counts"]').textContent).toBe('10 passed · 2 failed · 1 skipped');
    await expect(canvasElement.querySelector('[data-testid="vt-panel-sha"]').textContent).toBe('HEAD 0a1b2c3');
    const tests = [...canvasElement.querySelectorAll('[data-testid="vt-panel-test"]')].map((b) => b.dataset.status);
    await expect(tests).toEqual(['fail', 'fail', 'skip']);
    await expect(canvasElement.querySelector('[data-testid="vt-panel-passed-fold"]').textContent).toBe('6 passed');
    await expect(canvasElement.querySelector('[data-testid="vt-panel-badge-results"]').textContent).toBe('2');
    // tab switching: Output, then Processes, then back (VS Code's tabs; arrows move within the strip)
    canvasElement.querySelector('[data-testid="vt-panel-tab-output"]').click();
    await until(() => !canvasElement.querySelector('[data-testid="vt-panel-output"]').hidden, 'the Output pane');
    await expect(canvasElement.querySelector('[data-testid="vt-panel-results"]').hidden).toBe(true);
    canvasElement.querySelector('[data-testid="vt-panel-tab-processes"]').click();
    await until(() => !canvasElement.querySelector('[data-testid="vt-panel-processes"]').hidden, 'the Processes pane');
    const tab = tabOf(canvasElement);
    tab.focus();
    tab.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight', bubbles: true, cancelable: true }));
    await until(() => tabOf(canvasElement).dataset.tab === 'results', 'ArrowRight wraps to Test results');
  },
};
/** Output following a running log: each read adds lines, the view stays at the bottom; scroll lock stops it. */
export const OutputFollowing = {
  name: 'Output · following a running log',
  args: { tab: 'output' },
  play: async ({ canvasElement }) => {
    const log = () => canvasElement.querySelector('[data-testid="vt-panel-log"]');
    await until(() => log().textContent.includes('part-29'), 'the running log', 8000);
    const first = log().textContent.length;
    await until(() => log().textContent.length > first, 'the log grows on the next read (about 1 s)', 6000);
    await expect(log().scrollHeight - log().scrollTop - log().clientHeight).toBeLessThan(10);
    await expect(log().querySelector('.ansi-green-fg')).not.toBeNull();
    await expect(canvasElement.querySelector('[data-testid="vt-panel-channel"]').value).toBe(RUNNING.id);
    // find (Ctrl+F inside the panel): a count, Enter steps
    log().focus();
    log().dispatchEvent(new KeyboardEvent('keydown', { key: 'f', ctrlKey: true, bubbles: true, cancelable: true }));
    await until(() => !canvasElement.querySelector('[data-testid="vt-panel-find"]').hidden, 'the find widget');
    const input = canvasElement.querySelector('[data-testid="vt-panel-find-input"]');
    input.value = 'Pivot';
    input.dispatchEvent(new Event('input', { bubbles: true }));
    await expect(canvasElement.querySelector('[data-testid="vt-panel-find-count"]').textContent).toBe('1 of 1');
    input.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }));
    await expect(canvasElement.querySelector('[data-testid="vt-panel-find"]').hidden).toBe(true);
    // scroll lock: on, the view no longer follows
    canvasElement.querySelector('[data-testid="vt-panel-lock"]').click();
    await expect(window.VT.panel.state().lock).toBe(true);
    canvasElement.querySelector('[data-testid="vt-panel-lock"]').click();
    // clear empties the view; new output still arrives
    canvasElement.querySelector('[data-testid="vt-panel-clear"]').click();
    await expect(log().textContent).toBe('');
    await until(() => log().textContent.length > 0, 'new output after a clear', 6000);
  },
};
/** Processes: running (with Stop), passed, failed and cancelled, newest first. */
export const Processes = {
  args: { tab: 'processes' },
  play: async ({ canvasElement }) => {
    await until(() => canvasElement.querySelectorAll('[data-testid="vt-panel-proc"]').length === 4, 'four processes');
    const rows = [...canvasElement.querySelectorAll('[data-testid="vt-panel-proc"]')];
    await expect(rows.map((r) => r.dataset.state)).toEqual(['running', 'passed', 'failed', 'cancelled']);
    await expect(canvasElement.querySelectorAll('[data-testid="vt-panel-stop"]').length).toBe(1);
    await expect(rows[0].querySelector('[data-testid="vt-panel-stop"]')).not.toBeNull();
    await expect(canvasElement.querySelector('[data-testid="vt-panel-finished"]').textContent).toBe('3 finished');
    await expect(canvasElement.querySelector('[data-testid="vt-panel-badge-processes"]').textContent).toBe('1');
    // a row opens its Output channel
    rows[2].querySelector('.vpn-pmain').click();
    await until(() => tabOf(canvasElement).dataset.tab === 'output', 'the row opens Output');
    await expect(window.VT.panel.state().sel).toBe(FAILED.id);
  },
};
/** Maximized: the panel fills the main area. */
export const Maximized = {
  args: { maximized: true },
  play: async ({ canvasElement }) => {
    const host = canvasElement.querySelector('[data-testid="sb-panel-host"]').getBoundingClientRect();
    const box = panel(canvasElement).getBoundingClientRect();
    await expect(Math.abs(box.height - host.height)).toBeLessThan(2);
    await expect(canvasElement.querySelector('[data-testid="vt-panel-max"]').getAttribute('aria-pressed')).toBe('true');
  },
};
/** The sash: dragging the top edge changes the height, which is remembered. */
export const SashDrag = {
  name: 'Sash drag',
  play: async ({ canvasElement }) => {
    const sash = canvasElement.querySelector('[data-testid="vt-panel-sash"]');
    const before = panel(canvasElement).getBoundingClientRect().height;
    const y = sash.getBoundingClientRect().top + 3;
    sash.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, cancelable: true, button: 0, pointerId: 1, clientX: 200, clientY: y }));
    sash.dispatchEvent(new PointerEvent('pointermove', { bubbles: true, pointerId: 1, clientX: 200, clientY: y - 90 }));
    sash.dispatchEvent(new PointerEvent('pointerup', { bubbles: true, pointerId: 1, clientX: 200, clientY: y - 90 }));
    const after = panel(canvasElement).getBoundingClientRect().height;
    await expect(Math.round(after - before)).toBe(90);
    await expect(Number(sash.getAttribute('aria-valuenow'))).toBe(Math.round(after));
    await expect(JSON.parse(localStorage.getItem('vt-panel')).h).toBe(Math.round(after));
  },
};
/** V2 · Claude's side panel: Results · Output +, maximize and close, and the Background tasks card below. */
export const SidePanel = {
  name: 'V2 · Claude side panel',
  args: { variant: 'side', tab: 'output' },
  play: async ({ canvasElement }) => {
    // Claude's card: the live task with its stop, the finished ones folded ("3 finished") until asked
    await until(() => canvasElement.querySelector('[data-testid="vt-panel-finished"]'), 'the Background tasks card');
    await expect(canvasElement.querySelectorAll('[data-testid="vt-panel-proc"]').length).toBe(1);
    await expect(canvasElement.querySelector('[data-testid="vt-panel-finished"]').textContent).toBe('3 finished');
    canvasElement.querySelector('[data-testid="vt-panel-finished"]').click();
    await until(() => canvasElement.querySelectorAll('[data-testid="vt-panel-proc"]').length === 4, 'the finished unfolded');
    await expect([...canvasElement.querySelectorAll('.vpn-tab')].map((t) => t.dataset.tab)).toEqual(['results', 'output']);
    await expect(canvasElement.querySelector('[data-testid="vt-panel-plus"]').hidden).toBe(false);
    await expect(canvasElement.querySelector('.vpn-card-h').textContent).toMatch(/^Background tasks/);
    const host = canvasElement.querySelector('[data-testid="sb-panel-host"]').getBoundingClientRect();
    const box = panel(canvasElement).getBoundingClientRect();
    await expect(Math.abs(box.right - host.right)).toBeLessThan(2);
  },
};
/** V3 · the status pill: the newest process in a quiet line; a click opens the compact popover with the same tabs. */
export const StatusPill = {
  name: 'V3 · Status pill',
  args: { variant: 'pill', open: false },
  play: async ({ canvasElement }) => {
    const pill = canvasElement.querySelector('[data-testid="vt-panel-pill"]');
    await until(() => /Running · storybook/.test(pill.textContent), 'the running process on the pill');
    await expect(canvasElement.querySelector('.vpn-box').getBoundingClientRect().height).toBe(0);
    pill.click();
    await until(() => canvasElement.querySelector('.vpn-box').getBoundingClientRect().height > 100, 'the popover');
    await expect(pill.getAttribute('aria-expanded')).toBe('true');
  },
};
/** 390 px: full width, no sideways scroll. */
export const Phone = {
  name: 'Phone · 390',
  ...PHONE,
  args: { tab: 'processes' },
  play: async ({ canvasElement }) => {
    const host = canvasElement.querySelector('[data-testid="sb-panel-host"]').getBoundingClientRect();
    const box = panel(canvasElement).getBoundingClientRect();
    await expect(Math.abs(box.width - host.width)).toBeLessThan(2);
    await expect(document.documentElement.scrollWidth).toBeLessThanOrEqual(window.innerWidth);
  },
};
