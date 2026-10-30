// spec.js: a track's Spec tab as the page draws it from the BUNDLE (PEP 0011 contract C, the fix round's V-09). The
// counted numbers are vt state's spec block in the track file ({pass, fail, notrun} over each suite's latest RELEASE run,
// null with none: "not measured"); the lane runs sit apart, styled like what was claimed, "shown, never counted"; the
// tree is the file spec.tree names (VT.B.ref), which carries no run status; "is a run going" is vt serve's process
// registry (GET processes, read by the run panel). Each story derives the committed synthetic bundle (t-claim) the way
// vt state would write it for the case, mounts the real page, and MEASURES what was drawn (rects, computed styles, text).
// Round 1's provers found the cases on real tracks (vibetracks, ruckig, objectdb, scantunnel); the data here is synthetic.
import { expect } from 'storybook/test';
import '@home/spec.css';
import '@home/panel.css';
import '@home/media.css';
import '@home/media.js';
import '@home/spec.js';
import '@home/panel.js';
import { page, derive, clone, until, HOME } from '../_shared/page.js';
import { PAGE } from '../_shared/layers.js';
import { cleanup } from '../patterns/_tabs.js';

const TRACK = 't-claim';
const FILE = `tracks/${TRACK}.json`;
const TREE = 'f/work/self/producers/spec-claim/tree.json';

const RELEASE = { pass: 12, fail: 1, notrun: 0, notests: 2, sha: 'a1b2c3d4e5f6', branch: 'main', t: '2026-10-09T17:00:00Z',
  lane_runs: 3, lane: { pass: 14, fail: 0, notrun: 1, sha: 'f0e1d2c3b4a5', t: '2026-10-09T18:30:00Z' },
  failing: [{ id: 'unit:tests/test_claim.py::test_floor', title: 'test_floor', purpose: 'The success floor holds on the frozen ruler' }] };
const NO_RELEASE = { pass: null, fail: null, notrun: null, notests: 0, sha: null, branch: 'main', t: null,
  lane_runs: 2, lane: { pass: 9, fail: 0, notrun: 0, sha: 'f0e1d2c3b4a5', t: '2026-10-09T18:30:00Z' } };

/** A vt-spec-tree/1 file as spec writes it for the bundle (contract C 3): no checkout path, no `run` block. */
function treeDoc() {
  const check = { id: 'unit:tests/test_claim.py::test_floor', kind: 'check', title: 'test_floor', suite: 'unit', file: 'tests/test_claim.py', line: 7,
    status: 'fail', state: 'fail', stale: false, purpose: 'The success floor holds on the frozen ruler', purposes: { 'CL-1': 'The success floor holds on the frozen ruler' },
    run_id: 'spec-20261009T170000-0a1b2c-unit', sha: 'a1b2c3d4e5f6', dirty: false, run_t: '2026-10-09T17:00:00Z', message: 'AssertionError', children: [], bugs: {}, bug: null };
  const counts = (n, s) => Object.assign(n, { state: s, total: 1, passed: 0, failed: 1, skipped: 0, stale: 0, suites: ['unit'], bugs: { total: 0, failing: 0 } });
  const feature = counts({ id: 'feature:CL-1', kind: 'feature', title: 'The claim holds', feature: { id: 'CL-1', status: 'open', path: 'features/CL-1.md' }, children: [check] }, 'fail');
  const area = counts({ id: 'area:claim', kind: 'area', title: 'Claim', children: [feature] }, 'fail');
  const root = counts({ id: 'track', kind: 'track', title: 'Claim fixture', children: [area] }, 'fail');
  return { schema: 'vt-spec-tree/1', root, counts: { checks: 1, passed: 0, failed: 1, features: 1, features_with_checks: 1, unlinked: 0 },
    suites: [{ id: 'unit', title: 'Unit tests', state: 'fail', run: null }], head: { sha: 'a1b2c3d4e5f6', branch: 'main', dirty: false },
    results: 'producers/spec-claim', generated_at: '2026-10-09T17:00:00Z', problems: [] };
}

/** The synthetic set with t-claim's spec block (and its tree file) as vt state and spec would write them. */
function variant(set, note, spec, tree) {
  const file = clone(set.get(FILE));
  file.spec = spec == null ? null : Object.assign(clone(spec), tree ? { tree: TREE } : {});
  return derive(set, { [FILE]: file }, note, tree ? { [TREE]: JSON.stringify(tree) } : {});
}
/** The run panel's process list (vt serve's GET processes) for the busy story: a run of t-claim going. */
const RUNNING = { id: 'spec-20261009T185500-aa11bb', kind: 'spec', label: 'Unit tests', track: TRACK, state: 'running',
  started_at: '2026-10-09T18:59:30Z', ended_at: null, log_url: null, results_url: null, cancel: null };
function panelWith(list) {
  const host = document.createElement('div');
  host.style.cssText = 'position:absolute;left:-9999px;top:0;width:420px;height:400px;overflow:hidden';
  document.body.append(host);
  window.VT.panel.mount({ host, embed: true, source: { processes: async () => list, results: async () => ({}), log: async () => ({ start: 0, size: 0, bytes: new Uint8Array() }) } });
  window.VT.panel.close();
  return host;
}
const render = (note, spec, opts = {}) => (args, ctx) => {
  if (opts.processes) panelWith(opts.processes);
  return page(ctx, (set) => ({ set: variant(set, note, spec, opts.tree ? treeDoc() : null), route: { name: 'track', id: TRACK, query: { tab: 'spec' } } }));
};
const tabButton = (root) => root.querySelector('[data-testid="vt-track-tab-spec"]');
const text = (el) => (el ? el.textContent.replace(/\s+/g, ' ').trim() : '');
const visible = (el) => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; };

export default {
  title: 'Pages/Track · Spec',
  tags: ['autodocs'],
  parameters: { ...PAGE.parameters, ...HOME, data: 'synthetic', docs: { ...HOME.docs, description: { component: 'The Spec tab from vt state\'s spec block: release counts (each suite\'s latest clean run on the declared branch) or "not measured", the lane runs apart and "shown, never counted", the release run\'s failing tests folded, the tree from spec.tree, and run status from vt serve\'s processes.' } } },
  beforeEach: () => cleanup(),
};

/** Release counted, lane runs apart: the tab's note is the release pass / total; the lane box is dashed and says it is
 *  never counted; the release run's failing test is listed. */
export const ReleaseAndLane = {
  name: 'V-09 · release counted, lane apart',
  render: render('spec: release 12/13, 3 lane runs', RELEASE),
  play: async ({ canvasElement }) => {
    const tab = await until(() => tabButton(canvasElement), 'the Spec tab');
    await expect(text(tab)).toBe('Spec 12/13');
    const rel = await until(() => canvasElement.querySelector('[data-testid="vt-spec-release"]'), 'the release line');
    await expect(visible(rel)).toBe(true);
    await expect(text(rel.querySelector('[data-testid="vt-spec-release-counts"]'))).toBe('12 pass · 1 fail');
    await expect(getComputedStyle(rel).borderTopStyle).not.toBe('dashed');
    const lane = canvasElement.querySelector('[data-testid="vt-spec-lane"]');
    await expect(visible(lane)).toBe(true);
    await expect(getComputedStyle(lane).borderTopStyle).toBe('dashed');
    await expect(text(lane)).toContain('shown, never counted');
    await expect(text(lane)).toContain('3 lane runs since the last release run');
    await expect(text(lane.querySelector('[data-testid="vt-spec-lane-counts"]'))).toContain('14 pass · 0 fail · 1 not run');
    // the lane's numbers are never in the counted line
    await expect(text(rel)).not.toContain('14 pass');
    const failing = canvasElement.querySelector('[data-testid="vt-spec-failing"]');
    await expect(text(failing.querySelector('summary'))).toBe('1 failing in the release run');
    await expect(canvasElement.querySelector('[data-testid="vt-spec-notree"]')).not.toBeNull();
  },
};

/** No release run: the counted numbers are null and read "not measured", never 0; the lane runs still show, apart. */
export const NotMeasured = {
  name: 'V-09 · no release run: not measured',
  render: render('spec: no release run, 2 lane runs', NO_RELEASE),
  play: async ({ canvasElement }) => {
    const tab = await until(() => tabButton(canvasElement), 'the Spec tab');
    await expect(text(tab)).toBe('Spec not measured');
    const counts = await until(() => canvasElement.querySelector('[data-testid="vt-spec-release-counts"]'), 'the release counts');
    await expect(text(counts)).toBe('not measured');
    await expect(counts.classList.contains('unk')).toBe(true);
    await expect(/\d/.test(text(counts))).toBe(false);
    await expect(text(canvasElement.querySelector('[data-testid="vt-spec-release"]'))).toContain('no clean run on main yet');
    const lane = canvasElement.querySelector('[data-testid="vt-spec-lane"]');
    await expect(text(lane)).toContain('shown, never counted');
    await expect(text(lane)).toContain('2 lane runs');
    await expect(canvasElement.querySelector('[data-testid="vt-spec-failing"]')).toBeNull();
  },
};

/** A note with no vibe-spec and no spec item: vt state writes spec null; since PEP 0019 §6 the tab is on every track and
 *  says how to start a spec (it no longer disappears), with no count beside its name. */
export const NoSpec = {
  name: 'V-09 · spec null: the tab says how to start',
  render: render('spec: null', null),
  play: async ({ canvasElement }) => {
    const tab = await until(() => tabButton(canvasElement), 'the Spec tab');
    await expect(text(tab)).toBe('Spec');
    tab.click();
    const empty = await until(() => canvasElement.querySelector('[data-testid="vt-spec-empty"]'), 'the empty state');
    await expect(text(empty)).toContain(`vt spec ${TRACK} add --shall`);
    await expect(canvasElement.querySelector('[data-testid="vt-spec-state"]')).toBeNull();
  },
};

/** The tree from spec.tree (a file with no run block) under the counted line, and "a run is going" from vt serve's
 *  processes (the run panel's list), never from the tree file. */
export const TreeAndProcesses = {
  name: 'V-09 · tree from spec.tree, run status from processes',
  render: render('spec + tree.json; a run of t-claim going', RELEASE, { tree: true, processes: [RUNNING] }),
  play: async ({ canvasElement }) => {
    await until(() => (window.VT.panel.state().list || []).length, 'the panel to read the processes');
    window.VT.render();
    const rows = await until(() => { const r = canvasElement.querySelectorAll('[data-testid="vt-spec-row"]'); return r.length ? r : null; }, 'the tree');
    await expect(rows.length).toBeGreaterThan(0);
    // the counted line leads; the tree's own head says what its states are
    const state = canvasElement.querySelector('[data-testid="vt-spec-state"]');
    const head = canvasElement.querySelector('[data-testid="vt-spec-head"]');
    await expect(state.getBoundingClientRect().bottom).toBeLessThanOrEqual(head.getBoundingClientRect().top + 0.5);
    await expect(text(head)).toContain('latest run of each suite, release or lane');
    const busy = await until(() => canvasElement.querySelector('[data-testid="vt-spec-busy"]'), 'the run status');
    await expect(visible(busy)).toBe(true);
    await expect(text(busy)).toContain('Running Unit tests');
    await expect(canvasElement.querySelector('[data-testid="vt-spec-tab"]').dataset.busy).toBe('1');
    // a re-run button is there (the bundle grants rerun) and disabled while the run goes
    const rerun = canvasElement.querySelector('[data-testid="vt-spec-rerun-all"]');
    await expect(rerun.disabled).toBe(true);
  },
};
