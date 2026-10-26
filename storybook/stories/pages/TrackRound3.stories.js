// Round 3's views items (the in-app checks of 2026-10-25 on the real spaces: rig, grasping, kinsim, detection, fivebar,
// kincal, scantunnel, aruco-studio, bernini3d, vibetracks, claudeparty and the top-level tracks), each written here on
// the committed SYNTHETIC bundle (this repo is public): a story derives the case the way vt state would write it, mounts
// the real page and MEASURES what was drawn (rects, element at a point, the svg's own viewBox), never DOM presence
// alone. P6: the browser only displays; it never computes a state word, a count or a headline. Null reads "not
// measured", unknown reads "unknown", never 0 or ended.
import { expect } from 'storybook/test';
import '@home/panel.css';
import '@home/panel.js';
import { page, derive, clone, until, HOME } from '../_shared/page.js';
import { PAGE, PHONE } from '../_shared/layers.js';
import { cleanup } from '../patterns/_tabs.js';
// WHY the vendored ECharts itself: the page loads exactly this file lazily (kpi-chart.js K.echarts); importing it sets
// window.echarts first, so the drill-down draws with the same build and no network
import '@home/vendor/echarts/echarts.common.min.js';

const SYN = 'f/work/self/producers/syn';
const SERIES = `${SYN}/kpi_series.jsonl`;
const P = 'claude-code:11111111-0000-4000-8000-000000000007';          // t-subagent's parent session
const SUB = `${P}/a9f8e7d6c5b4a392`;                                     // its subagent (no title of its own)
const F = 'claude-code:22222222-0000-4000-8000-000000000099';           // a fork of P (K-06's copy_of)
const parse = (body) => String(body || '').split('\n').filter(Boolean).map((l) => JSON.parse(l));
const dump = (rows) => rows.map((r) => JSON.stringify(r)).join('\n') + '\n';
const text = (el) => (el ? el.textContent.replace(/\s+/g, ' ').trim() : '');
const shown = (el) => !!el && getComputedStyle(el).display !== 'none' && el.getBoundingClientRect().width > 0;
const noSideScroll = () => document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1;
const DESKTOP = { globals: { viewport: { value: 'desktop', isRotated: false } } };

/** The synthetic set with bundle.json, state.json, track files and the producer's series changed by fn, as vt state
 *  (and the producer) would write them for the case. */
function variant(set, note, fn) {
  const state = clone(set.get('state.json'));
  const bundle = clone(set.get('bundle.json'));
  const files = {};
  const file = (id) => (files[`tracks/${id}.json`] = files[`tracks/${id}.json`] || clone(set.get(`tracks/${id}.json`)));
  const rows = parse(set.get(SERIES));
  fn({ state, bundle, file, rows, summary: (id) => state.tracks.find((t) => t.id === id) });
  return derive(set, Object.assign({ 'state.json': state, 'bundle.json': bundle }, files), note, { [SERIES]: dump(rows) });
}
const at = (route, prefs) => (note, fn) => (args, ctx) => {
  if (window.VT.kpi && window.VT.kpi.drilldowns) for (const k of Object.keys(window.VT.kpi.drilldowns)) delete window.VT.kpi.drilldowns[k];
  try { history.replaceState(null, '', location.pathname + location.search); } catch (e) { /* ok */ }
  return page(ctx, (set) => ({ set: variant(set, note, fn || (() => {})), route: clone(route), prefs: prefs ? clone(prefs) : undefined }));
};
const agents = (id, prefs) => at({ name: 'track', id, query: { tab: 'agents' } }, prefs);
const home = (prefs) => at({ name: 'home' }, prefs);
const overview = (id) => at({ name: 'track', id, query: {} });

/** The page's own side panel (V2), mounted on <body> as app.js does; `open` opens it at a width. */
function mountPanel() {
  window.VT.panel.mount({ source: { processes: async () => [], results: async () => ({}), log: async () => ({ start: 0, size: 0, bytes: new Uint8Array() }) } });
  return document.querySelector('vt-panel');
}
function openPanel(w) {
  const el = mountPanel();
  window.VT.panel.setSize({ w });
  window.VT.panel.open({ tab: 'results' });
  return el;
}
function closePanel() {
  const VT = window.VT;
  if (VT.panel) { VT.panel.setSize({ w: 420 }); VT.panel.close(); }
  for (const el of document.querySelectorAll('vt-panel')) el.remove();
  document.documentElement.classList.remove('vpn-open');
}
function unpeek() {
  try { history.replaceState(null, '', location.pathname + location.search); } catch (e) { /* ok */ }
  if (window.VT.peek) window.VT.peek.sync();
}
/** Opens the side peek at a stack (the hash holds it, as on the page) and resolves with the drill-down and its chart. */
async function peek(track, stack) {
  await until(() => { const VT = window.VT; const e = VT.kpi.load(track); return e.data && !e.inflight && e.of === VT.B.track(track).data; }, 'this story\'s KPI document');
  history.replaceState(null, '', window.VT.peek.hashFor(stack, false));
  window.VT.peek.sync();
  const el = await until(() => document.querySelector('vt-peek:not([hidden]) vt-kpi-drilldown'), 'the drill-down');
  const chart = await until(() => { const c = el.querySelector('vt-kpi-progress'); return c && c.dataset.state === 'ready' && c.chart && c.model ? c : null; }, 'the chart');
  return { el, chart };
}
const ctrlJ = () => document.dispatchEvent(new KeyboardEvent('keydown', { key: 'j', ctrlKey: true, bubbles: true, cancelable: true }));

export default {
  title: 'Pages/Track · Round 3 (views)',
  tags: ['autodocs'],
  parameters: { ...PAGE.parameters, ...HOME, data: 'synthetic', docs: { ...HOME.docs, description: { component: 'Round 3\'s views items, each measured on the real page over a synthetic bundle derived for the case: the Agents columns at 1440 and beside the panel, unknown live drawn as unknown, live counts as vt state gives them (a parent\'s Board lane and card its subtree\'s), subagent and copy rows named and folded, runs on the Activity tab, a table\'s missing run list as not measured, the mini chart redrawn beside the panel, the moving slices\' fold inside its box, the peek beside the panel, freshness from the newest input, and one age formatter.' } } },
  beforeEach: () => { const undo = cleanup(); return () => { unpeek(); closePanel(); undo(); }; },
};

// ------------------------------------------------------------------ R3-01: the Agents columns at normal widths
const COLS = ['ag-prov', 'ag-model', 'ag-acct', 'ag-join', 'ag-work', 'ag-open'];
async function agentsTable(root) {
  return until(() => root.querySelector('[data-testid="vt-track-agents"]'), 'the Agents table');
}
/** rig at 1440 x 900, no side panel: Provider and Account measured 0 px (the 1180 px tier fired at a 1152 px main).
 *  Every column shows, as at 1920. */
export const R301AgentsAt1440 = {
  name: 'R3-01 · Agents at 1440: every column, Account included',
  ...DESKTOP,
  render: agents('t-subagent')('as computed'),
  play: async ({ canvasElement }) => {
    await expect(window.innerWidth).toBeGreaterThanOrEqual(1400);
    const table = await agentsTable(canvasElement);
    const main = canvasElement.querySelector('#vt-home > .main') || document.querySelector('.main');
    await expect(Math.round(main.getBoundingClientRect().width)).toBeLessThanOrEqual(1160);
    for (const c of COLS) {
      const th = table.querySelector(`.pg-th .${c}`);
      await expect(shown(th), `${c} shows at ${Math.round(main.getBoundingClientRect().width)} px`).toBe(true);
      await expect(th.getBoundingClientRect().width, c).toBeGreaterThanOrEqual(40);
    }
    const acct = [...table.querySelectorAll('[data-testid="vt-track-agent"] .ag-acct')];
    await expect(acct.length).toBeGreaterThan(0);
    for (const a of acct) { await expect(shown(a)).toBe(true); await expect(text(a)).toBe('fixa'); }
    await expect(noSideScroll()).toBe(true);
  },
};
/** The same at 1440 with the V2 panel open (main 732 px): Account stays (it shows nowhere else, docs/VIEWS.md); every
 *  shown cell keeps 40 px and stays left of the panel. */
export const R301AgentsBesidePanel = {
  name: 'R3-01 · Agents beside the panel: Account stays',
  ...DESKTOP,
  render: agents('t-subagent')('as computed'),
  play: async ({ canvasElement }) => {
    const panel = openPanel(420);
    await until(() => document.documentElement.classList.contains('vpn-open'), 'the panel open');
    window.VT.render();
    const table = await agentsTable(canvasElement);
    const left = panel.getBoundingClientRect().left;
    await expect(shown(table.querySelector('.pg-th .ag-acct')), 'Account beside the panel').toBe(true);
    for (const a of table.querySelectorAll('[data-testid="vt-track-agent"] .ag-acct')) await expect(a.getBoundingClientRect().width).toBeGreaterThanOrEqual(40);
    for (const c of table.querySelectorAll('.pg-th > div, .pg-tr > div')) {
      if (getComputedStyle(c).display === 'none') continue;
      const r = c.getBoundingClientRect();
      await expect(r.right, `"${text(c).slice(0, 24)}" under the panel`).toBeLessThanOrEqual(left + 0.5);
      if (text(c)) await expect(r.width, `"${text(c).slice(0, 24)}" squashed`).toBeGreaterThanOrEqual(40);
    }
    await expect(noSideScroll()).toBe(true);
  },
};
/** A phone (390): the table keeps the name and the state; the account rides in the row's second line. */
export const R301AgentsOnPhone = {
  name: 'R3-01 · Agents on a phone: the account in the row',
  ...PHONE,
  render: agents('t-subagent')('as computed'),
  play: async ({ canvasElement }) => {
    await expect(window.innerWidth).toBeLessThanOrEqual(400);
    const table = await agentsTable(canvasElement);
    const rows = [...table.querySelectorAll('[data-testid="vt-track-agent"]')];
    await expect(rows.length).toBeGreaterThan(0);
    for (const r of rows) {
      const inline = r.querySelector('[data-testid="vt-agent-account-inline"]');
      await expect(shown(inline), 'the account in the row').toBe(true);
      await expect(text(inline)).toContain('fixa');
      await expect(r.getBoundingClientRect().right).toBeLessThanOrEqual(window.innerWidth + 0.5);
    }
    await expect(noSideScroll()).toBe(true);
  },
};

/** aruco-studio's codex row: a session whose account is null read a blank Account cell; null reads "unknown". */
export const R301AccountUnknown = {
  name: 'R3-01 · a null account reads unknown, never blank',
  ...DESKTOP,
  render: agents('t-subagent')('the parent session\'s account null', ({ file }) => {
    file('t-subagent').sessions.find((s) => s.sid === P).account = null;
  }),
  play: async ({ canvasElement }) => {
    const table = await agentsTable(canvasElement);
    const cell = table.querySelector(`[data-session-id="${P}"] .ag-acct`);
    await expect(shown(cell)).toBe(true);
    await expect(text(cell)).toBe('unknown');
    await expect(cell.querySelector('.unk')).not.toBeNull();
  },
};

// ------------------------------------------------------------------ R3-02: unknown live is its own state
/** rig's codex row (live null, word unknown) wore the ended dot, title and dimming. Unknown has its own dot. */
export const R302UnknownLive = {
  name: 'R3-02 · unknown live is drawn as unknown, never ended',
  render: agents('t-subagent', { agOpen: { [P]: true } })('the parent live null (word unknown); its subagent ended', ({ file }) => {
    const f = file('t-subagent');
    Object.assign(f.sessions.find((s) => s.sid === P), { live: null, word: 'unknown' });
    Object.assign(f.sessions.find((s) => s.sid === SUB), { live: false, word: 'ended' });
  }),
  play: async ({ canvasElement }) => {
    const table = await agentsTable(canvasElement);
    const unknown = table.querySelector(`[data-session-id="${P}"]`);
    const ended = await until(() => table.querySelector(`[data-session-id="${SUB}"]`), 'the subagent row');
    const dot = unknown.querySelector('.nm .sd');
    await expect(dot.dataset.dot).toBe('unknown');
    await expect(dot.getAttribute('title') || dot.getAttribute('aria-label')).toMatch(/^live unknown/);
    await expect(unknown.classList.contains('ended')).toBe(false);
    await expect(getComputedStyle(unknown.querySelector('.nm')).opacity).toBe('1');
    // an ended row stays ended
    const edot = ended.querySelector('.nm .sd');
    await expect(edot.dataset.dot).toBe('idle');
    await expect(edot.getAttribute('title')).toBe('ended (no live process)');
    await expect(ended.classList.contains('ended')).toBe(true);
  },
};

// ------------------------------------------------------------------ R3-03: live counts are vt state's
/** VT.liveCount counted t.sessions when sessions_live was null, so unknown read 0 (nothing in the sidebar). It gives
 *  vt state's value or null, and the sidebar says unknown; a folded row with sub-tracks says its subtree's. */
export const R303SidebarLive = {
  name: 'R3-03 · the sidebar reads vt state\'s live counts',
  render: home({ tree: { 'fixture-robotics': true } })('side-project live unknown; fixture-robotics folded (own 1, subtree 6)'),
  play: async ({ canvasElement }) => {
    const VT = window.VT;
    await expect(VT.liveCount({ sessions_live: null, sessions: [{ live: true }, { live: true }] })).toBe(null);
    await expect(VT.liveCount({ sessions_live: 3, sessions: [] })).toBe(3);
    const row = (id) => canvasElement.querySelector(`[data-testid="vt-side-track"][data-track-id="${id}"]`);
    const side = await until(() => row('side-project'), 'the sidebar');
    const n = side.querySelector('.meta .n');
    await expect(n, 'an unknown live count shows').not.toBeNull();
    await expect(n.dataset.live).toBe('unknown');
    await expect(text(n)).toBe('?');
    await expect(side.getAttribute('title')).toContain('live unknown');
    const top = row('fixture-robotics');
    await expect(top.getAttribute('aria-expanded')).toBe('false');
    await expect(text(top.querySelector('.meta .n'))).toBe('6');
    await expect(top.getAttribute('title')).toContain('6 live sessions in this subtree');
  },
};
/** The Board lane and the Cards header group a top-level track's whole subtree: they read state's rollup.live (6 for
 *  fixture-robotics, whose own count is 1); a card whose live count is unknown says so. */
export const R303BoardAndCards = {
  name: 'R3-03 · the Board lane and Cards header read the subtree',
  render: home({ view: 'board', tabset: 'all' })('as computed: fixture-robotics own 1, rollup 6; side-project unknown'),
  play: async ({ canvasElement }) => {
    const lane = (id) => canvasElement.querySelector(`[data-testid="vt-home-lane"][data-track-id="${id}"] small`);
    await until(() => lane('fixture-robotics'), 'the lanes');
    await expect(text(lane('fixture-robotics'))).toBe('6 live');
    await expect(text(lane('side-project'))).toBe('live unknown');
    const card = canvasElement.querySelector('[data-testid="vt-home-card"][data-track-id="side-project"]');
    const badge = card.querySelector('[data-testid="vt-card-live"]');
    await expect(badge, 'an unknown live count shows on the card').not.toBeNull();
    await expect(badge.dataset.live).toBe('unknown');
    // Cards: the same subtree count in each top-level track's header
    window.VT.S.view = 'cards';
    window.VT.render();
    const psub = await until(() => canvasElement.querySelector('.pcard[data-track-id="fixture-robotics"] .psub'), 'the cards');
    await expect(text(psub)).toMatch(/^6 live · /);
    await expect(text(canvasElement.querySelector('.pcard[data-track-id="side-project"] .psub'))).toMatch(/^live unknown · /);
  },
};

// ------------------------------------------------------------------ R3-04: a subagent row is named for itself
/** Every subagent row read its PARENT's id prefix ("11111111"), so the rows could not be told apart from the parent or
 *  each other. An untitled subagent reads "subagent of <its parent's title>"; its own id is one hover away. */
export const R304SubagentNames = {
  name: 'R3-04 · an untitled subagent is "subagent of" its parent',
  render: agents('t-subagent', { agOpen: { [P]: true } })('as computed'),
  play: async ({ canvasElement }) => {
    const table = await agentsTable(canvasElement);
    const row = await until(() => table.querySelector(`[data-session-id="${SUB}"]`), 'the subagent row');
    const t = row.querySelector('.nm .t');
    await expect(text(t)).toBe('subagent of Subagent fixture session');
    await expect(text(t)).not.toContain('11111111');
    await expect(t.getAttribute('title')).toContain(SUB);
    await expect(text(table.querySelector(`[data-session-id="${P}"] .nm .t`))).toBe('Subagent fixture session');
  },
};
/** The Home's sessions under a track (Display: sessions, ended included) name a subagent the same way. */
export const R304HomeSubagentNames = {
  name: 'R3-04 · the Home names a subagent row the same way',
  render: home({ subs: true, ended: true })('as computed'),
  play: async ({ canvasElement }) => {
    const row = await until(() => canvasElement.querySelector(`[data-testid="vt-home-session"][data-session-id="${SUB}"]`), 'the subagent row');
    await expect(text(row.querySelector('.nm .t'))).toBe('subagent of Subagent fixture session');
  },
};

// ------------------------------------------------------------------ R3-05: a copy folds under its original
/** claudeparty's K-06 copy (an account move or a fork, copy_of in the track file) was a top-level row with no "copy of"
 *  label. It folds under its original with the subagents, labelled. */
export const R305CopiesFold = {
  name: 'R3-05 · a copy folds under its original, labelled',
  render: agents('t-subagent')('a fork of the parent: copy_of P', ({ file }) => {
    const f = file('t-subagent');
    const p = f.sessions.find((s) => s.sid === P);
    f.sessions.push(Object.assign(clone(p), { sid: F, account: 'fixb', live: false, word: 'ended', worked_s_24h: 50, worked_s_7d: 50,
      as_of: '2026-10-09T18:30:55Z', copy_of: P, open: [] }));
  }),
  play: async ({ canvasElement }) => {
    const table = await agentsTable(canvasElement);
    await expect(table.querySelector(`[data-session-id="${F}"]`), 'folded: no row of its own').toBeNull();
    const fold = table.querySelector(`[data-session-id="${P}"] [data-testid="vt-agent-fold"]`);
    await expect(text(fold)).toContain('1 copy');
    fold.click();
    const copy = await until(() => canvasElement.querySelector(`[data-session-id="${F}"]`), 'the copy row');
    await expect(copy.dataset.depth).toBe('1');
    await expect(copy.dataset.copyOf).toBe(P);
    await expect(text(copy.querySelector('[data-testid="vt-agent-copy-of"]'))).toBe('copy of Subagent fixture session');
  },
};

/** A copy whose original is not listed here (outside the 7 days) stays a row of its own, and still says what it is. */
export const R305CopyOfAnUnlistedOriginal = {
  name: 'R3-05 · a copy of an unlisted original still says so',
  render: agents('t-subagent')('a copy whose original left the 7 days', ({ file }) => {
    const f = file('t-subagent');
    const p = f.sessions.find((s) => s.sid === P);
    f.sessions.push(Object.assign(clone(p), { sid: F, title: null, live: false, word: 'ended', copy_of: 'claude-code:99999999-0000-4000-8000-000000000001', open: [] }));
  }),
  play: async ({ canvasElement }) => {
    const table = await agentsTable(canvasElement);
    const copy = await until(() => table.querySelector(`[data-session-id="${F}"]`), 'the copy row');
    await expect(copy.dataset.depth).toBe('0');
    await expect(text(copy.querySelector('[data-testid="vt-agent-copy-of"]'))).toBe('copy of 99999999');
  },
};

// ------------------------------------------------------------------ R3-07: runs are Activity entries
/** vt state lists producer and test runs (kind "run"); the Activity tab gives them a chip and a label. */
export const R307ActivityRuns = {
  name: 'R3-07 · producer runs on the Activity tab',
  render: at({ name: 'track', id: 't-claim', query: { tab: 'activity' } })('as computed'),
  play: async ({ canvasElement }) => {
    const runs = window.VT.B.track('t-claim').data.timeline.filter((e) => e.kind === 'run');
    await expect(runs.length).toBeGreaterThan(0);
    const chip = await until(() => canvasElement.querySelector('[data-testid="vt-activity-chip"][data-kind="run"]'), 'the Runs chip');
    await expect(text(chip)).toBe(`Runs ${runs.length}`);
    chip.click();
    await until(() => canvasElement.querySelectorAll('[data-testid="vt-timeline-event"]').length === runs.length, 'the run entries only');
    for (const ev of canvasElement.querySelectorAll('[data-testid="vt-timeline-event"]')) {
      await expect(ev.dataset.kind).toBe('run');
      await expect(text(ev.querySelector('.pg-ek'))).toBe('run');
    }
  },
};

// ------------------------------------------------------------------ R3-09: no run list reads not measured
/** kinsim's rungs_green rows read "runs 0" because their points name no run_ids: absent reads "not measured". */
export const R309TableRuns = {
  name: 'R3-09 · the table view\'s runs: absent reads not measured',
  render: overview('t-claim')('no point names run_ids but the newest sppm point (two)', ({ rows }) => {
    for (const p of rows) if (p.source) delete p.source.run_ids;
    const mine = rows.filter((p) => p.kpi === 'sppm' && (!p.slice || !Object.keys(p.slice).length) && (p.labels || {}).role !== 'reference');
    const last = mine.sort((a, b) => Date.parse(a.t) - Date.parse(b.t))[mine.length - 1];
    last.source = Object.assign({}, last.source, { run_ids: ['r-a', 'r-b'] });
  }),
  play: async () => {
    const { el } = await peek('t-claim', [{ type: 'kpi', id: 'sppm' }]);
    const details = await until(() => el.querySelector('.vtk-table details'), 'the table view');
    details.open = true;
    const heads = [...details.querySelectorAll('thead th')].map((th) => text(th));
    const at = heads.indexOf('runs');
    await expect(at).toBeGreaterThan(0);
    const cells = [...details.querySelectorAll('tbody tr')].map((tr) => text(tr.children[at]));
    await expect(cells.length).toBeGreaterThan(1);
    await expect(cells).not.toContain('0');
    await expect(cells.filter((c) => c === '2').length, 'the one point that names its runs').toBe(1);
    await expect(cells.filter((c) => c === 'not measured').length).toBe(cells.length - 1);
  },
};

// ------------------------------------------------------------------ R3-10: the mini chart follows the panel
const scaleOf = (svg) => svg.getBoundingClientRect().width / Number(svg.getAttribute('viewBox').split(' ')[2]);
/** kinsim: opening the V2 panel left the L0 mini chart at its old viewBox (scaled 0.66, labels 11 px) until the next
 *  poll. It is redrawn at the new width when its box changes, without a window resize or a poll. */
export const R310MiniFollowsPanel = {
  name: 'R3-10 · the mini chart is redrawn beside the panel',
  ...DESKTOP,
  render: overview('t-claim')('as computed'),
  play: async ({ canvasElement }) => {
    const svg = () => canvasElement.querySelector('[data-testid="vtk-l0"] .vtk-mini-svg');
    await until(() => { const VT = window.VT; const e = VT.kpi.load('t-claim'); return e.data && !e.inflight && e.of === VT.B.track('t-claim').data; }, 'the KPI document');
    await until(() => svg(), 'the L0 mini chart');
    await until(() => Math.abs(scaleOf(svg()) - 1) < 0.02, 'the mini chart at its own width');
    // settled: the README, the results and a viewport resize each draw the page once more as they arrive; wait until
    // nothing has drawn it for 700 ms (the story has no 10 s poll), so only the panel can draw it after this
    let last = performance.now();
    const real = window.VT.render;
    window.VT.render = (...a) => { last = performance.now(); return real(...a); };
    try {
      await until(() => performance.now() - last > 700, 'the page to settle', 8000);
      await expect(Math.abs(scaleOf(svg()) - 1)).toBeLessThan(0.02);
    } finally { window.VT.render = real; }
    mountPanel();
    window.VT.panel.open({ tab: 'results' });
    await until(() => document.documentElement.classList.contains('vpn-open'), 'the panel open');
    await until(() => Math.abs(scaleOf(svg()) - 1) < 0.02, 'redrawn beside the open panel', 3000);
    window.VT.panel.close();
    await until(() => Math.abs(scaleOf(svg()) - 1) < 0.02, 'redrawn when the panel closes', 3000);
  },
};

// ------------------------------------------------------------------ R3-11: the "N more" fold stays in its box
/** aruco-studio: opening the moving slices' "7 more" pushed its buttons to 1593–1642 px against a 1420 px box. */
export const R311MovingMoreFits = {
  name: 'R3-11 · the moving slices\' fold stays inside its box',
  ...DESKTOP,
  render: overview('t-claim')('12 moving slices with long names', ({ file }) => {
    const mv = file('t-claim').kpis.find((k) => k.id === 'sppm').moving;
    const base = mv.slices[0];
    mv.slices = Array.from({ length: 12 }, (_, i) => Object.assign(clone(base), {
      slice: { cells: 9 + i, feature: 'aruco_extrude_with_a_long_feature_name', host: `fusion-workstation-${i}`, layout: '8x2-rectangle-print3d-plan' },
      facet: 'cells', value: 9 + i, from: 10 + i, to: 12 + i, change: 2 - i * 0.1 }));
  }),
  play: async () => {
    const { el } = await peek('t-claim', [{ type: 'kpi', id: 'sppm' }]);
    const box = el.querySelector('[data-testid="vtk-moving"]');
    const more = await until(() => box.querySelector('.vtk-mv-more'), 'the fold');
    more.open = true;
    await new Promise((r) => requestAnimationFrame(r));
    const right = box.getBoundingClientRect().right;
    const buttons = [...box.querySelectorAll('[data-testid="vtk-moving-item"]')].filter((b) => b.getBoundingClientRect().width > 0);
    await expect(buttons.length).toBe(12);
    for (const b of buttons) {
      await expect(b.getBoundingClientRect().right, b.dataset.value).toBeLessThanOrEqual(right + 0.5);
      await expect(b.getBoundingClientRect().right, b.dataset.value).toBeLessThanOrEqual(window.innerWidth);
    }
  },
};

// ------------------------------------------------------------------ R3-12: the peek beside the panel
/** fivebar: Ctrl+J with the peek open set the panel open under the peek (691–1440 over 1020–1440). The panel docks: the
 *  peek moves to its left, both usable; closing the panel gives the peek its edge back. */
export const R312PeekBesidePanel = {
  name: 'R3-12 · Ctrl+J with the peek open: the panel beside it',
  ...DESKTOP,
  render: overview('t-claim')('as computed'),
  play: async () => {
    const panel = mountPanel();
    const { el, chart } = await peek('t-claim', [{ type: 'kpi', id: 'sppm' }]);
    const peekEl = el.closest('vt-peek');
    await expect(Math.round(peekEl.getBoundingClientRect().right)).toBe(window.innerWidth);
    const before = chart.getBoundingClientRect().width;
    ctrlJ();
    await until(() => document.documentElement.classList.contains('vpn-open') && !panel.hidden, 'the panel open');
    const p = panel.getBoundingClientRect();
    await expect(p.width).toBeGreaterThan(300);
    const hit = document.elementFromPoint(p.left + p.width / 2, p.top + p.height / 2);
    await expect(!!hit && panel.contains(hit), 'the panel is on top where it docks').toBe(true);
    await until(() => peekEl.getBoundingClientRect().right <= p.left + 0.5, 'the peek left of the panel');
    await until(() => chart.getBoundingClientRect().width < before - 50, 'the drill-down reflowed');
    await expect(chart.getBoundingClientRect().right).toBeLessThanOrEqual(p.left + 0.5);
    ctrlJ();
    await until(() => !document.documentElement.classList.contains('vpn-open'), 'the panel closed');
    await until(() => Math.round(peekEl.getBoundingClientRect().right) === window.innerWidth, 'the peek back at the edge');
  },
};

// ------------------------------------------------------------------ R3-13: freshness from the newest input
const ws = (iso) => `${window.VT.fmtTime(iso)}`;
/** fivebar, kincal, tycoon-crm: the freshness line read bundle.as_of (this host's live file) while a producer had
 *  written since. It reads state's newest_input (K-12) when that is newer, and names it. */
export const R313FreshnessNewestInput = {
  name: 'R3-13 · freshness reads the newest input',
  render: home()('live file 18:00; a producer write at 18:40', ({ bundle }) => {
    bundle.as_of[0].as_of = '2026-10-09T18:00:00Z';
    bundle.newest_input = { t: '2026-10-09T18:40:00Z', what: 'a producer write in work/producers/syn' };
  }),
  play: async ({ canvasElement }) => {
    const line = await until(() => canvasElement.querySelector('[data-testid="vt-home-freshness"]'), 'the freshness line');
    await expect(text(line)).toContain(`computed on ws as of ${ws('2026-10-09T18:40:00Z')}`);
    await expect(text(line)).toContain('a producer write in work/producers/syn');
    await expect(text(line)).not.toContain(ws('2026-10-09T18:00:00Z'));
    await expect(text(line)).toContain('laptop as of');
  },
};
/** The live file newer than every input (a quiet machine that ticks): "as of" is the live file's time, as before. */
export const R313FreshnessLiveNewer = {
  name: 'R3-13 · freshness when the live file is newer',
  render: home()('live file 18:59:30; newest input 18:40', ({ bundle }) => {
    bundle.newest_input = { t: '2026-10-09T18:40:00Z', what: 'an event from ws in home' };
  }),
  play: async ({ canvasElement }) => {
    const line = await until(() => canvasElement.querySelector('[data-testid="vt-home-freshness"]'), 'the freshness line');
    await expect(text(line)).toContain(`computed on ws as of ${ws('2026-10-09T18:59:30Z')}`);
    await expect(text(line)).not.toContain('an event from ws');
  },
};

// ------------------------------------------------------------------ R3-15: one age formatter
const DAY = 86400;
/** detection: one timestamp read "21d" on the needs age and "21.2 d ago" on last activity (a day apart past .95). One
 *  formatter gives both. */
export const R315OneAgeFormatter = {
  name: 'R3-15 · one timestamp, one age',
  render: home()('t-waiting: oldest ask and last activity the same instant, 21.96 d ago', ({ summary }) => {
    const t = summary('t-waiting');
    const then = new Date(Date.parse('2026-10-09T19:00:01Z') - 21.96 * DAY * 1000).toISOString().replace(/\.\d+Z$/, 'Z');
    t.answer.waiting.oldest = then;
    Object.assign(t.answer.moving, { word: 'still', worked_s_24h: 0, last_activity: then });
  }),
  play: async ({ canvasElement }) => {
    const VT = window.VT;
    for (const s of [45, 30 * 60, 3 * 3600, 30 * 3600, 1.5 * DAY, 21.2 * DAY, 21.96 * DAY]) {
      const iso = new Date(Date.now() - s * 1000).toISOString();
      const ago = VT.ago(iso), short = VT.short(s);
      const n = (str) => (str.match(/\d+/) || ['now'])[0];
      await expect(n(short), `${s} s: "${short}" vs "${ago}"`).toBe(n(ago));
    }
    const row = await until(() => canvasElement.querySelector('[data-testid="vt-home-track"][data-track-id="t-waiting"]'), 'the row');
    const badge = text(row.querySelector('[data-testid="vt-home-waiting"] .age'));
    const moving = text(row.querySelector('[data-testid="vt-home-moving"] small'));
    await expect(badge).toBe('21d');
    await expect(moving).toBe('still · 21 d ago');
  },
};
