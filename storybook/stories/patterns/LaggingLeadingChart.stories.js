// project.js#VT.ui.laggingLeadingChart(props): a project's lagging north star over its tracks' leading KPIs, all on one
// date axis. A component for now: the B2 page that fed it (GET project?id=) is gone, and the Overview wires it in when a
// producer writes the numbers (docs/VIEWS.md, "Project page").
import { expect } from 'storybook/test';
import { partWithout, frame, softKpi, fixtureSet, useFixture, chip } from '../_shared/parts.js';
import { PHONE } from '../_shared/layers.js';

const TODAY = '2026-10-09T12:00:00-07:00';
const DAYS = ['2026-10-03', '2026-10-04', '2026-10-05', '2026-10-06', '2026-10-07', '2026-10-08', '2026-10-09'];
const hours = (h) => DAYS.map((date, i) => ({ date, s: Math.round((h[i] || 0) * 3600) }));
const NORTH = {
  'measured KPI': { declared: { kind: 'kpi', track: 't-claim', kpi: 'rungs' }, kpi: softKpi('rungs', 'Rungs green or done', [3, 5, 8, 12, 16, 19], { target: { value: 62, label: 'of 62 rungs' }, status: { word: 'on plan' } }) },
  'KPI not measured': { declared: { kind: 'kpi', track: 't-claim', kpi: 'weighted' }, kpi: softKpi('weighted', 'Weighted capability', [null, null, null]) },
  'not declared': { declared: null, unknown: 'no north star declared in the project\'s descriptor' },
  'milestone': { declared: { kind: 'milestone', track: 't-claim' } },
};
const ROADMAP = { data: { summary: { milestone: { title: 'Hospital pilot', due: '2026-10-30', state: 'on plan' } } }, error: null };
const LEADING = [
  { track: 't-claim', title: 'Claim fixture', state: { word: 'working' }, kpi: softKpi('rungs', 'Rungs green or done', [3, 5, 8, 12, 16, 19], { target: { value: 62, label: 'of 62 rungs' } }), dot: { kind: 'running', title: 'Working: last action 4 min ago' } },
  { track: 't-stale', title: 'Stale fixture', state: { word: 'stale' }, kpi: softKpi('feasible', 'BT2 feasible', [30.2, 33, null, 38.9], { unit: '%' }), dot: { kind: 'idle', title: 'Stale: no write for 32 h' } },
  { track: 't-waiting', title: 'Waiting fixture', state: { word: 'needs_you' }, kpi: null, unknown: 'no KPI adapter yet', worked_daily: hours([0, 1.5, 6.2, 11.8, 3.4, 0, 9.1]), dot: { kind: 'awaiting', title: 'Needs you' } },
];

function render({ northStar, leading, roadmap, width, longText }) {
  const rows = longText ? leading.map((l) => Object.assign({}, l, { title: `${l.title}: a track whose title was written as a full sentence about what it is for` })) : leading;
  return frame(window.VT.ui.laggingLeadingChart({ northStar: NORTH[northStar], leading: rows, days: DAYS, descriptor: '/home/fix/projects/fixture.vibetrack',
    roadmap: northStar === 'milestone' ? (roadmap === 'read' ? ROADMAP : roadmap === 'failed' ? { data: null, error: 'HTTP 404' } : null) : null, today: Date.parse(TODAY), width }), { area: 'project' });
}

export default {
  title: 'Patterns/Lagging and leading chart',
  tags: ['autodocs'],
  // WHY link-in-text-block off too: the "from <track>" link sits in Claude's muted ink without an underline (tokens.css,
  // copied verbatim); whether such links get one is Zach's call, as with color-contrast.
  parameters: { ...partWithout('link-in-text-block'), docs: { description: { component: 'One time axis for a whole project: the lagging north star on top (a KPI, or a milestone from a track\'s roadmap, or "unknown" with the reason), '
    + 'then one row per track with its leading KPI, or its agent hours as bars when it has none. Week lines, a blue line for today, a gap for a reading not taken. '
    + '`VT.ui.laggingLeadingChart({ northStar, leading, days, descriptor, roadmap, today, width })`; `today` is a prop, so the axis never depends on the machine\'s clock.' } } },
  argTypes: {
    northStar: { control: 'select', options: Object.keys(NORTH), description: '`props.northStar` (projectDoc.north_star): a KPI with readings, a KPI never measured, none declared, or a milestone from a roadmap' },
    leading: { control: 'object', description: '`props.leading` (projectDoc.leading[], plus each track\'s `dot`): { track, title, state, kpi | null, unknown, worked_daily[], dot{ kind, title } }', table: { type: { summary: 'LeadingRow[]' } } },
    roadmap: { control: 'inline-radio', options: ['read', 'reading', 'failed'], description: '`props.roadmap` for a milestone north star: the roadmap read ({ data }), still reading (null), or failed ({ error })' },
    width: { control: { type: 'range', min: 200, max: 900, step: 10 }, description: '`props.width`: the plot width, px (the page measures it)' },
    longText: { control: 'boolean', description: 'Story only: very long track titles' },
  },
  args: { northStar: 'measured KPI', leading: LEADING, roadmap: 'read', width: 640, longText: false },
  render,
};

export const Default = {
  play: async ({ canvasElement, args }) => {
    // one axis: every row's plot starts at the same x
    const xs = [...canvasElement.querySelectorAll('.pg-chart .pg-pc')].map((c) => Math.round(c.getBoundingClientRect().left));
    await expect(new Set(xs).size).toBe(1);
    await expect(canvasElement.querySelectorAll('[data-testid="vt-project-leading-row"]').length).toBe(args.leading.length);
    // a track with no KPI shows agent hours as bars, said so
    await expect(canvasElement.querySelector('[data-track-id="t-waiting"]').textContent).toMatch(/bars: agent hours\/day, not a KPI/);
    // one "today" line per plot, drawn where props.today says
    await expect(canvasElement.querySelectorAll('[data-testid="vt-project-lagging"] .pg-today').length).toBe(1);
  },
};
/** The north star was never measured: "not measured yet", and a flat "none" rule instead of a line. */
export const NotMeasured = {
  name: 'Not measured',
  args: { northStar: 'KPI not measured' },
  play: async ({ canvasElement }) => {
    const lag = canvasElement.querySelector('[data-testid="vt-project-lagging"]');
    await expect(lag.textContent).toMatch(/not measured yet/);
    await expect(lag.querySelector('.pg-none')).not.toBeNull();
  },
};
/** A milestone north star: its due date drawn as a solid line, the days left counted from `today`. */
export const Milestone = {
  args: { northStar: 'milestone', roadmap: 'read' },
  play: async ({ canvasElement }) => {
    const lag = canvasElement.querySelector('[data-testid="vt-project-lagging"]');
    await expect(lag.textContent).toMatch(/Hospital pilot/);
    await expect(lag.textContent).toMatch(/22 days left/);
    await expect(canvasElement.querySelectorAll('.pg-due').length).toBeGreaterThan(0);
  },
};
/** Milestone, its roadmap still being read. */
export const MilestoneReading = { name: 'Milestone · reading', args: { northStar: 'milestone', roadmap: 'reading' }, play: async ({ canvasElement }) => { await expect(canvasElement.textContent).toMatch(/Reading t-claim's roadmap/); } };
/** No north star declared: "unknown" and the reason, never a blank chart. */
export const Stale = { name: 'Stale (not declared)', args: { northStar: 'not declared' }, play: async ({ canvasElement }) => { await expect(canvasElement.textContent).toMatch(/no north star declared/); } };
export const LongText = { name: 'Long text', args: { longText: true } };
export const Empty = { name: 'No tracks', args: { leading: [] }, play: async ({ canvasElement }) => { await expect(canvasElement.textContent).toMatch(/No tracks in this project/); } };
export const Phone = { name: 'Phone · 390', ...PHONE, args: { width: 220 } };

/** A headline (state.json's, vt state computed it) as the chart's KPI: its one latest point, never a series made up. */
const headlineKpi = (h) => (h ? softKpi(h.kpi, h.title || h.kpi, [h.value], { unit: h.unit || null, direction: h.direction || 'higher' }) : null);
/** The fixture bundle's biggest project (a top-level track, PEP 0008): its headline as the north star over its direct
 *  sub-tracks' headlines, each row's dot the page's own. The bundle carries no per-day KPI history for the chart (that
 *  is the views lane's to wire from the producers' series), so a row draws its latest point. */
export const FromFixture = {
  name: 'From the fixture',
  argTypes: { northStar: { table: { disable: true } }, leading: { table: { disable: true } }, roadmap: { table: { disable: true } }, longText: { table: { disable: true } } },
  render: (args, ctx) => {
    const set = fixtureSet(ctx.globals);
    useFixture(set);
    const VT = window.VT;
    const p = VT.B.projectsOf(set.doc).sort((a, b) => b.tracks.length - a.tracks.length)[0];
    const top = p.track;
    const file = set.get(`tracks/${top.id}.json`) || {};
    const northStar = top.headline ? { declared: { kind: 'kpi', track: top.id, kpi: top.headline.kpi }, kpi: headlineKpi(top.headline) }
      : { declared: null, unknown: 'no headline KPI on the project\'s track' };
    const leading = (top.children || []).map((id) => VT.findTrack(id)).filter(Boolean).map((t) => ({ track: t.id, title: t.title, state: t.state,
      kpi: headlineKpi(t.headline), unknown: t.headline ? null : 'no headline KPI', dot: { kind: VT.trackDot(t), title: VT.dotTitle(t) } }));
    const days = (file.worked_daily || []).map((d) => d.date);
    return chip(frame(VT.ui.laggingLeadingChart({ northStar, leading, days, descriptor: null, width: args.width }), { area: 'project' }), `${set.label} · ${p.name}`);
  },
  play: async ({ canvasElement }) => { await expect(canvasElement.querySelector('[data-testid="vt-project-chart"]')).not.toBeNull(); },
};
