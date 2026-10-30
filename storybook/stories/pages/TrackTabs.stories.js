// track.js: the track page's tabs (docs/peps/0006, "Tabs"; PEP 0019 §6), a page behaviour: the tab list (VT.ui.tabsBar,
// its own story under Patterns) plus the page's keys, the URL and the kept parts behind each tab. Overview · Spec ·
// Feedback · Iterations lead (Pages › Black box; this file's page loads Overview only); the other standard tabs
// (Results, only with vibe-kpi · Activity · Agents · Auditor) and the note's own tabs (vibe-tabs), each a
// self-contained HTML file in an <iframe sandbox="allow-scripts">, are under More ▾. Results is
// <vt-pivot> over the run rows (results.js; the synthetic pivot-runs.json, 3,000 runs). The real track page renders all
// of it over a track file (vt-state-track/1) whose refs (tabs, a producer folder's catalog, series and runs) and
// problems are built from the story's args, the files they point at answered by the fixture set (lib/home.js).
import { expect, userEvent } from 'storybook/test';
import { page as mount, derive, clone, until, HOME } from '../_shared/page.js';
import { richestTrack } from '../../lib/home.js';
import { PAGE, PHONE } from '../_shared/layers.js';
import { RUNS, FACETS, TAB_HTML, cleanup } from '../patterns/_tabs.js';
import kpiDoc from '../../fixtures/synthetic/kpi-doc.syn.json';

const TAB_OPTIONS = ['overview', 'results', 'activity', 'agents', 'auditor', 'custom-0', 'custom-1'];
const HELLO = { title: 'Hello tab', html: TAB_HTML };
const jsonl = (rows) => rows.map((r) => JSON.stringify(r)).join('\n') + '\n';
const PRODUCER = 'f/work/self/producers/story';
const page = (root) => root.querySelector('[data-testid="vt-track-page"]');
const tabs = (root) => [...root.querySelectorAll('.pg-tabs [role="tab"]')];
const loaded = (root, tab) => until(() => page(root) && page(root).dataset.tab === tab && !root.querySelector('.pg-body > .faint.pg-p:only-child'), `the ${tab} tab`);
const grid = (el) => { const g = el && el.viewer && el.viewer.querySelector('perspective-viewer-datagrid'); return g && g.shadowRoot && g.shadowRoot.querySelector('regular-table'); };
/** Resolves once el's box has held still for two frames, so every ResizeObserver (keep.js lays the host over its slot
    from one) has delivered. WHY: the pivot grows as Perspective draws its rows; a box measured mid-growth compares the
    host's new height with the slot's previous one (Oct 14: off by 287 px, then equal a frame later). */
const frame = () => new Promise((r) => requestAnimationFrame(() => r()));
async function settled(el) {
  let last = null;
  for (let i = 0; i < 120; i++) {
    const r = el.getBoundingClientRect();
    const box = `${r.top},${r.height}`;
    if (box === last) { await frame(); return; }
    last = box;
    await frame();
  }
}
const families = [...new Set(RUNS.map((r) => FACETS.model[r.facets.model] && FACETS.model[r.facets.model].group).filter(Boolean))];
/** The richest fixture track's file with refs built from the args: each custom tab a file under the track's folder,
 *  `kpi` a producer folder holding the synthetic catalog, series and the 3,000 run rows; `problems` the file's own. */
function storySet(set, args) {
  const id = richestTrack(set);
  const file = clone(set.get(`tracks/${id}.json`));
  const text = {};
  const tabs = (args.tabs || []).map((t, i) => {
    const ref = `f/work/self/tracks/${id}/story-tab-${i}.html`;
    text[ref] = t.html || '';
    return { title: t.title, ref };
  });
  // WHY reports: [] here: these stories are about the standard tabs and the note's own; the Reports tab (only with
  // vibe-reports) has its own stories under Pages/Track
  file.refs = Object.assign({}, file.refs, { tabs, kpi: [], reports: [] });
  if (args.kpi) {
    text[`${PRODUCER}/kpi_catalog.json`] = JSON.stringify(Object.assign({ schema: 'vt-kpi-catalog/1' }, kpiDoc.catalog));
    text[`${PRODUCER}/kpi_series.jsonl`] = jsonl(kpiDoc.series);
    text[`${PRODUCER}/runs_table.jsonl`] = jsonl(RUNS);
    file.refs.kpi = [{ folder: 'producers/story', catalog: `${PRODUCER}/kpi_catalog.json`, series: `${PRODUCER}/kpi_series.jsonl`, runs: `${PRODUCER}/runs_table.jsonl`, local_only: false }];
    file.kpis = (file.kpis || []).map((k) => Object.assign({}, k, { folder: 'producers/story' }));
  }
  file.problems = (args.problems || []).slice();
  return { id, set: derive(set, { [`tracks/${id}.json`]: file }, 'tabs and KPIs from the story\'s args', text) };
}
/** The richest fixture track's page over the story's refs (or the fixture's own t-claim, `fixture: true`). */
function render(args, ctx) {
  return mount(ctx, (set) => {
    if (args.fixture) return { route: { name: 'track', id: 't-claim', query: { tab: args.tab } }, prefs: { trackTab: args.tab } };
    const x = storySet(set, args);
    // the hover cards' catalog for the pivot's model and environment names (the synthetic facets, already shaped)
    if (window.VT.cards) window.VT.cards.provide(FACETS, x.id);
    return { set: x.set, route: { name: 'track', id: x.id, query: { tab: args.tab } }, prefs: { trackTab: args.tab } };
  });
}

export default {
  title: 'Pages/Track tabs',
  tags: ['autodocs'],
  parameters: { ...PAGE.parameters, ...HOME, docs: { ...HOME.docs, description: { component: 'Standard tabs first, the same on every track: Overview, Results (only when the track file names a producer folder: the pivot over its run rows), Activity, Agents, Auditor. '
    + 'Then the track\'s own tabs (the track file\'s refs.tabs: [{title, ref}], at most six, titles up to 40 characters): the file a ref names, in an iframe sandboxed `allow-scripts` only (vt serve also sends it with a CSP sandbox). '
    + 'The tab is in the URL (`?tab=`); the list is a keyboard tablist (arrows, Home, End). The pivot and the frames live in kept hosts (keep.js), so the 10 s re-render never rebuilds them. Input: the track file\'s refs and problems.' } } },
  argTypes: {
    tab: { control: 'select', options: TAB_OPTIONS, description: 'The open tab (`?tab=`); one the track lacks shows Overview' },
    kpi: { control: 'boolean', description: '`refs.kpi`: a producer folder (adds the Results tab)' },
    tabs: { control: 'object', description: '`refs.tabs[]`: the note\'s custom tabs, {title, html (the file\'s body)}' },
    problems: { control: 'object', description: 'The track file\'s `problems[]` (vt state names refused refs there), shown on the page' },
    fixture: { control: 'boolean', description: 'Story only: the synthetic fixture\'s own t-claim instead of the args\'' },
  },
  args: { tab: 'overview', kpi: true, tabs: [HELLO], problems: [], fixture: false },
  beforeEach: cleanup,
  render,
};

/** The More menu's items (open it first). */
const menuItems = (root) => [...root.querySelectorAll('[data-testid="vt-more-menu"] [role="menuitem"]')];
async function openMore(root) {
  root.querySelector('[data-testid="vt-track-more"]').click();
  return until(() => root.querySelector('[data-testid="vt-more-menu"]'), 'the More menu');
}
/** Default: Overview leads (PEP 0019 §6: Overview · Spec · Feedback · Iterations, of which this story's page loads only
 *  Overview), the other standard tabs and the note's own under More ▾, in that order; one Tab stop; arrows move along
 *  the list onto More without opening it, Enter opens its menu, Enter picks, and the URL follows. */
export const Default = {
  play: async ({ canvasElement }) => {
    await loaded(canvasElement, 'overview');
    await expect(tabs(canvasElement).map((b) => b.dataset.id)).toEqual(['overview', 'pgmore']);
    await expect(tabs(canvasElement).filter((b) => b.tabIndex === 0).length).toBe(1);
    await expect(canvasElement.querySelector('[role="tablist"]').getAttribute('aria-label')).toBe('Track sections');
    tabs(canvasElement)[0].focus();
    await userEvent.keyboard('{ArrowRight}');
    await until(() => document.activeElement && document.activeElement.dataset.id === 'pgmore', 'focus on More');
    await expect(page(canvasElement).dataset.tab).toBe('overview');
    await userEvent.keyboard('{Enter}');
    await until(() => menuItems(canvasElement).length, 'the More menu');
    await expect(menuItems(canvasElement).map((b) => b.firstElementChild.textContent.split(' ')[0])).toEqual(['Results', 'Activity', 'Agents', 'Auditor', 'Hello']);
    await until(() => document.activeElement && document.activeElement.dataset.id === 'results', 'focus on Results');
    await userEvent.keyboard('{Enter}');
    await loaded(canvasElement, 'results');
    await until(() => document.activeElement && document.activeElement.dataset.id === 'results', 'focus on the Results tab');
    await expect(tabs(canvasElement).map((b) => b.dataset.id)).toEqual(['overview', 'results', 'pgmore']);
    await expect(location.hash).toContain('tab=results');
    await userEvent.keyboard('{ArrowUp}');
    await expect(document.activeElement.dataset.id).toBe('results');
    await userEvent.keyboard('{End}');
    await until(() => document.activeElement && document.activeElement.dataset.id === 'pgmore', 'End on More');
    await userEvent.keyboard('{ArrowUp}');
    await until(() => document.activeElement && document.activeElement.dataset.id === 'custom-0', 'the last item');
    await userEvent.keyboard('{Enter}');
    await loaded(canvasElement, 'custom-0');
    await userEvent.keyboard('{Home}');
    await loaded(canvasElement, 'overview');
  },
};
/** No vibe-kpi and no custom tabs: Overview, and the other standard tabs under More. */
export const StandardOnly = {
  name: 'Standard only',
  args: { kpi: false, tabs: [] },
  play: async ({ canvasElement }) => {
    await loaded(canvasElement, 'overview');
    await expect(tabs(canvasElement).map((b) => b.dataset.id)).toEqual(['overview', 'pgmore']);
    await openMore(canvasElement);
    await expect(menuItems(canvasElement).map((b) => b.dataset.id)).toEqual(['activity', 'agents', 'auditor']);
  },
};
/** Results: the pivot over the synthetic run table, collapsed to model families, laid exactly over its slot. */
export const Results = {
  args: { tab: 'results' },
  play: async ({ canvasElement }) => {
    await loaded(canvasElement, 'results');
    const el = await until(() => { const p = document.querySelector('[data-testid="vt-results-host"]:not([hidden]) vt-pivot'); return p && p.dataset.state === 'ready' && grid(p) && grid(p).querySelector('tbody td[data-col]') ? p : null; }, 'the pivot', 20000);
    await expect(el.querySelector('[data-ctl="meta"]').textContent).toBe(`${RUNS.length.toLocaleString('en-US')} runs`);
    const labels = [...grid(el).querySelectorAll('tbody tr')].map((tr) => [...tr.querySelectorAll('th')].pop().textContent.trim());
    await expect(labels[0]).toBe('All runs');
    await expect(new Set(labels.slice(1))).toEqual(new Set(families));
    await settled(document.querySelector('[data-testid="vt-results-host"]'));
    const slot = canvasElement.querySelector('[data-testid="vt-results-slot"]').getBoundingClientRect();
    const host = document.querySelector('[data-testid="vt-results-host"]').getBoundingClientRect();
    await expect(Math.abs(slot.left - host.left)).toBeLessThan(1.5);
    await expect(Math.abs(slot.top - host.top)).toBeLessThan(1.5);
    await expect(Math.abs(slot.height - host.height)).toBeLessThan(2);
  },
};
/** A custom tab: the note's HTML in an iframe sandboxed allow-scripts only (an opaque origin: its script runs, but it
    cannot reach this page). */
export const CustomTab = {
  name: 'Custom tab',
  args: { tab: 'custom-0' },
  play: async ({ canvasElement }) => {
    await loaded(canvasElement, 'custom-0');
    const frame = await until(() => document.querySelector('.vt-keep:not([hidden]) iframe[data-testid="vt-custom-frame"]'), 'the frame');
    await expect(frame.getAttribute('sandbox')).toBe('allow-scripts');
    await expect(frame.contentDocument).toBeNull();
    const slot = canvasElement.querySelector('[data-testid="vt-custom-slot"]').getBoundingClientRect();
    const box = frame.getBoundingClientRect();
    await expect(Math.abs(slot.top - box.top) + Math.abs(slot.left - box.left) + Math.abs(slot.width - box.width)).toBeLessThan(3);
    await expect(box.height).toBeGreaterThan(300);
  },
};
// WHY no "file missing", "too big" or "stale" tab stories any more: a bundle's track file names a tab by its ref only
// (vt-state-track/1 refs.tabs: {title, ref}); whether its file exists, its size and its age are vt state's to judge
// (a refused ref becomes one of the file's problems, shown below as Long text shows them), never the page's.
/** Long text: six tabs with 40-character titles (the most a note may declare) and the track file's problems. */
export const LongText = {
  name: 'Long text',
  args: { tabs: Array.from({ length: 6 }, (_, i) => ({ ...HELLO, title: `Tab ${i + 1} with a title forty chars long`.slice(0, 40) })),
    problems: ['grasping.md: vibe-tabs[6] (Seventh): at most 6 custom tabs; skipped', "grasping.md: vibe-tabs[0] path 'pivot.html' must be an absolute path; skipped"] },
  play: async ({ canvasElement }) => {
    await loaded(canvasElement, 'overview');
    await expect(canvasElement.querySelector('[data-testid="vt-track-files-problem"]').textContent).toMatch(/at most 6 custom tabs/);
    // under More: the four standard tabs and the six custom ones, each title in full (a menu row wraps, never clips)
    await openMore(canvasElement);
    await expect(menuItems(canvasElement).length).toBe(10);
    const custom = canvasElement.querySelector('[data-testid="vt-more-menu"] .pg-tab-custom');
    await expect(custom.textContent).toBe('Tab 1 with a title forty chars long');
    await expect(custom.scrollWidth).toBeLessThanOrEqual(custom.clientWidth + 1);
    await expect(custom.title).toMatch(/story-tab-0\.html$/);   // the tab's ref, in full on hover
    // an open custom tab shows in the list, where a long title ends in an explicit ellipsis (tabs.css)
    window.VT.actions.pgtab({ dataset: { id: 'custom-0' } }); window.VT.pop = null; window.VT.render();
    const pill = await until(() => canvasElement.querySelector('.pg-tabs .pg-tab-custom'), 'the open custom tab');
    await expect(getComputedStyle(pill).textOverflow).toBe('ellipsis');
  },
};
export const Phone = {
  name: 'Phone · 390',
  ...PHONE,
  args: { tab: 'results' },
  play: async ({ canvasElement }) => {
    await loaded(canvasElement, 'results');
    await until(() => { const p = document.querySelector('[data-testid="vt-results-host"]:not([hidden]) vt-pivot'); return p && p.dataset.state === 'ready'; }, 'the pivot', 20000);
    await expect(document.documentElement.scrollWidth).toBeLessThanOrEqual(document.documentElement.clientWidth);
  },
};

/** The committed fixture's own files (make_fixtures.py): t-claim declares a README, one custom tab, vibe-kpi and vibe-reports, read
    from the fixture's documents as the backend wrote them. */
export const FromFixture = {
  name: 'From the fixture',
  args: { fixture: true, tab: 'overview' },
  parameters: { data: 'synthetic' },
  play: async ({ canvasElement }) => {
    await loaded(canvasElement, 'overview');
    await expect(tabs(canvasElement).map((b) => b.dataset.id)).toEqual(['overview', 'pgmore']);
    await openMore(canvasElement);
    await expect(menuItems(canvasElement).map((b) => b.dataset.id)).toEqual(['results', 'activity', 'agents', 'auditor', 'reports', 'custom-0']);
    window.VT.pop = null; window.VT.render();
    await until(() => canvasElement.querySelector('[data-testid="vt-readme"][data-state="ready"]'), 'the fixture README');
    await expect(canvasElement.querySelector('[data-testid="vt-readme-body"] h2').textContent).toBe('Claim fixture: where the track stands');
  },
};
