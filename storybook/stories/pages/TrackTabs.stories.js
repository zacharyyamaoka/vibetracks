// track.js: the track page's tabs (docs/peps/0006, "Tabs"), a page behaviour: the tab list (VT.ui.tabsBar, its own
// story under Patterns) plus the page's keys, the URL and the kept parts behind each tab. The standard tabs come first
// and are the same on every track (Overview · Results, only with vibe-kpi · Activity · Agents · Auditor); then the
// note's own tabs (vibe-tabs), each a self-contained HTML file in an <iframe sandbox="allow-scripts">. Results is
// <vt-pivot> over the run table (results.js; the synthetic pivot-runs.json, 3,000 runs). The real track page renders all
// of it over a track document whose files block (detail.page_files) is built from the story's args.
import { expect, userEvent } from 'storybook/test';
import { page as mount, trackRoute, derive, clone, until, HOME } from '../_shared/page.js';
import { PAGE, PHONE } from '../_shared/layers.js';
import { RUNS, FACETS, TAB_HTML, withFiles, cleanup } from '../patterns/_tabs.js';

const TAB_OPTIONS = ['overview', 'results', 'activity', 'agents', 'auditor', 'custom-0', 'custom-1'];
const HELLO = { title: 'Hello tab', html: TAB_HTML, path: '/home/fixture/out/tabs/hello.html' };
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
/** The richest fixture track's page, its files block built from the args (or the fixture's own, `fixture: true`). */
function render(args, ctx) {
  return mount(ctx, (set) => {
    const route = trackRoute(set, { tab: args.tab });
    if (args.fixture) return { route: { name: 'track', id: 't-claim', query: { tab: args.tab } }, prefs: { trackTab: args.tab } };
    const name = `track.${route.id}.json`;
    return { set: derive(set, { [name]: withFiles(args).track(clone(set.get(name))) }), route, prefs: { trackTab: args.tab } };
  });
}

export default {
  title: 'Pages/Track tabs',
  tags: ['autodocs'],
  parameters: { ...PAGE.parameters, ...HOME, docs: { ...HOME.docs, description: { component: 'Standard tabs first, the same on every track: Overview, Results (only when the note says `vibe-kpi`: the pivot over the run table), Activity, Agents, Auditor. '
    + 'Then the track\'s own tabs (`vibe-tabs: [{title, path}]`, at most six, titles up to 40 characters): its self-contained HTML in an iframe sandboxed `allow-scripts` only, served by GET ../trackfile?track=&kind=tab&i=<n> (addressed by index, never by path). '
    + 'The tab is in the URL (`?tab=`); the list is a keyboard tablist (arrows, Home, End). The pivot and the frames live in kept hosts (keep.js), so the 10 s re-render never rebuilds them. Input: `trackDoc.files` {readme, tabs[], problems[], kpi, runs_stamp}.' } } },
  argTypes: {
    tab: { control: 'select', options: TAB_OPTIONS, description: 'The open tab (`?tab=`); one the track lacks shows Overview' },
    kpi: { control: 'boolean', description: '`files.kpi`: the note says `vibe-kpi` (adds the Results tab)' },
    tabs: { control: 'object', description: '`files.tabs[]`: the note\'s custom tabs, {title, html (the file\'s body), state: ok | missing | too_big, ageDays}' },
    problems: { control: 'object', description: '`files.problems[]`: the note\'s refused vibe-readme / vibe-tabs entries, named on the page' },
    fixture: { control: 'boolean', description: 'Story only: the synthetic fixture\'s own t-claim files block instead of the args\'' },
  },
  args: { tab: 'overview', kpi: true, tabs: [HELLO], problems: [], fixture: false },
  beforeEach: cleanup,
  render,
};

/** Default: the standard tabs, then the note's own, in that order; one Tab stop; arrows move and the URL follows. */
export const Default = {
  play: async ({ canvasElement }) => {
    await loaded(canvasElement, 'overview');
    await expect(tabs(canvasElement).map((b) => b.textContent.trim().split(' ')[0])).toEqual(['Overview', 'Results', 'Activity', 'Agents', 'Auditor', 'Hello']);
    await expect(tabs(canvasElement).filter((b) => b.tabIndex === 0).length).toBe(1);
    await expect(canvasElement.querySelector('[role="tablist"]').getAttribute('aria-label')).toBe('Track sections');
    tabs(canvasElement)[0].focus();
    await userEvent.keyboard('{ArrowRight}');
    await loaded(canvasElement, 'results');
    await until(() => document.activeElement && document.activeElement.dataset.id === 'results', 'focus on Results');
    await userEvent.keyboard('{End}');
    await loaded(canvasElement, 'custom-0');
    await userEvent.keyboard('{Home}');
    await loaded(canvasElement, 'overview');
  },
};
/** No vibe-kpi and no custom tabs: exactly the four standard tabs. */
export const StandardOnly = {
  name: 'Standard only',
  args: { kpi: false, tabs: [] },
  play: async ({ canvasElement }) => {
    await loaded(canvasElement, 'overview');
    await expect(tabs(canvasElement).map((b) => b.dataset.id)).toEqual(['overview', 'activity', 'agents', 'auditor']);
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
/** Not measured: the declared file does not exist; the page names it, no empty frame. */
export const NotMeasured = {
  name: 'Not measured · file missing',
  args: { tab: 'custom-0', tabs: [{ ...HELLO, state: 'missing' }] },
  play: async ({ canvasElement }) => {
    await loaded(canvasElement, 'custom-0');
    await expect(canvasElement.querySelector('.pg-body').textContent).toMatch(/hello\.html, which does not exist/);
    await expect(document.querySelector('.vt-keep:not([hidden]) iframe')).toBeNull();
  },
};
/** Over the 8 MB cap: refused, with why. */
export const TooBig = {
  name: 'Too big',
  args: { tab: 'custom-0', tabs: [{ ...HELLO, state: 'too_big' }] },
  play: async ({ canvasElement }) => {
    await loaded(canvasElement, 'custom-0');
    await expect(canvasElement.querySelector('.pg-body').textContent).toMatch(/9\.0 MB, over the 8 MB/);
  },
};
/** Stale: the tab's file was last written nine days ago; its note says so. */
export const Stale = {
  args: { tab: 'custom-0', tabs: [{ ...HELLO, ageDays: 9 }] },
  play: async ({ canvasElement }) => {
    await loaded(canvasElement, 'custom-0');
    await expect(canvasElement.querySelector('.pg-body .pg-note').textContent).toMatch(/updated 9\.0 d ago/);
  },
};
/** Long text: six tabs with 40-character titles (the most a note may declare) and the note's refused entries. */
export const LongText = {
  name: 'Long text',
  args: { tabs: Array.from({ length: 6 }, (_, i) => ({ ...HELLO, title: `Tab ${i + 1} with a title forty chars long`.slice(0, 40) })),
    problems: ['grasping.md: vibe-tabs[6] (Seventh): at most 6 custom tabs; skipped', "grasping.md: vibe-tabs[0] path 'pivot.html' must be an absolute path; skipped"] },
  play: async ({ canvasElement }) => {
    await loaded(canvasElement, 'overview');
    await expect(tabs(canvasElement).length).toBe(11);
    await expect(canvasElement.querySelector('[data-testid="vt-track-files-problem"]').textContent).toMatch(/at most 6 custom tabs/);
    const custom = canvasElement.querySelector('.pg-tab-custom');
    await expect(custom.scrollWidth).toBeGreaterThanOrEqual(custom.clientWidth);
    await expect(custom.title).toBe(HELLO.path);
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

/** The committed fixture's own files (make_fixtures.py): t-claim declares a README, one custom tab and vibe-kpi, read
    from the fixture's documents as the backend wrote them. */
export const FromFixture = {
  name: 'From the fixture',
  args: { fixture: true, tab: 'overview' },
  parameters: { data: 'synthetic' },
  play: async ({ canvasElement }) => {
    await loaded(canvasElement, 'overview');
    await expect(tabs(canvasElement).map((b) => b.dataset.id)).toEqual(['overview', 'results', 'activity', 'agents', 'auditor', 'custom-0']);
    await until(() => canvasElement.querySelector('[data-testid="vt-readme"][data-state="ready"]'), 'the fixture README');
    await expect(canvasElement.querySelector('[data-testid="vt-readme-body"] h2').textContent).toBe('Claim fixture: where the track stands');
  },
};
