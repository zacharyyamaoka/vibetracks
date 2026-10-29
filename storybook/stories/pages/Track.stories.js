// track.js: the track page (docs/VIEWS.md, "Track · Overview" and the tabs after it). The Overview reads in the brief's
// order: README -> destination -> KPIs with a claimed column styled apart -> gates as a rung ladder,
// the next leg marked -> rules of the road and dead ends -> sub-tracks; Define is the empty state. Then Activity (vt
// state's timeline with filter chips), Agents (live yes / no / unknown), Auditor (the audit claims) and Reports. The
// plays measure the drawn layout (getBoundingClientRect) against the track file the page was given.
import { expect } from 'storybook/test';
import { page, derive, clone, until, HOME } from '../_shared/page.js';
import { PAGE, PHONE } from '../_shared/layers.js';
// the page's other files (kpi-chart, readme, keep, results, the vendored marked and DOMPurify), loaded as index.html
// loads them; cleanup takes down the kept frames between stories
import { cleanup } from '../patterns/_tabs.js';

const TABS = ['overview', 'activity', 'agents', 'auditor', 'reports'];
const top = (root, sel) => { const el = root.querySelector(sel); return el ? el.getBoundingClientRect().top : null; };
const visible = (el) => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
const loaded = (root, tab) => until(() => { const p = root.querySelector('[data-testid="vt-track-page"]'); return p && p.dataset.tab === (tab || 'overview') && !root.querySelector('.pg-body > .faint.pg-p:only-child') ? p : null; }, 'the track file');
/** Three gates in `order` (pass, fail, never evaluated) on t-claim: the ladder's input, built from the story's args. */
const GATES = [
  { id: 'gate.sim_twin', title: 'Sim twin within 5 %', pass: true, t: '2026-10-07T16:33:06Z', order: 1, due: '2026-10-08', milestone: 'M1' },
  { id: 'gate.success_floor', title: 'Success rate ≥ 55 %', pass: false, t: '2026-10-07T16:33:06Z', order: 2, due: '2026-10-22', milestone: 'M2' },
  { id: 'gate.real_pick', title: 'One real pick', pass: null, t: null, order: 3, due: null, milestone: 'M3' },
];
/** What vt state writes for a track an agent added (PEP 0011 §15, §16): its create record and who made it. */
const ADDED_BY = { record: 'rec-story-create-1', ts: '2026-10-09T18:30:00Z', decision: null,
  by: { person: 'owner@example.com', agent: 'claude-code', model: 'claude-opus-5-5', sid: 'claude-code:11111111-0000-4000-8000-000000000009', via: 'cli' } };
const render = ({ track, tab, kind, gates, addedBy }, ctx) => page(ctx, (set) => {
  const query = { tab };
  if (kind) query.kind = kind;
  if (!gates && !addedBy) return { route: { name: 'track', id: track, query }, prefs: { trackTab: tab } };
  const file = clone(set.get(`tracks/${track}.json`));
  if (gates) file.gates = GATES;
  if (addedBy) file.added_by = ADDED_BY;
  return { set: derive(set, { [`tracks/${track}.json`]: file }, [gates && 'three ordered gates', addedBy && 'added by an agent'].filter(Boolean).join(', ')), route: { name: 'track', id: track, query }, prefs: { trackTab: tab } };
});

export default {
  title: 'Pages/Track',
  tags: ['autodocs'],
  parameters: { ...PAGE.parameters, ...HOME, docs: { ...HOME.docs, description: { component: 'One track. Overview, in the brief\'s order: the README, "added by agent" when an agent added the track, the destination, the KPIs beside what was claimed, the gates as a rung ladder by order with the next leg marked, the rules of the road and dead ends, the sub-tracks; '
    + 'a track missing parts of its contract shows Define. Activity: vt state\'s timeline with filter chips. Agents: who works it, live yes / no / unknown. Auditor: the audit claims. Reports: what vibe-reports matched.' } } },
  argTypes: {
    track: { control: 'select', options: ['t-claim', 't-needs', 't-busy', 't-openask', 't-ratelimit', 'side-project'], description: 'The fixture track' },
    tab: { control: 'inline-radio', options: TABS, description: 'The tab (`?tab=`)' },
    kind: { control: 'select', options: ['', 'session', 'kpi', 'gate', 'need', 'claim', 'memory', 'decision'], description: 'Activity: the filter chip (`?kind=`)' },
    gates: { control: 'boolean', description: 'Story only: give the track three ordered gates (pass, fail, never evaluated)' },
    addedBy: { control: 'boolean', description: 'Story only: an agent added the track (the track file\'s added_by)' },
  },
  args: { track: 't-claim', tab: 'overview', kind: '', gates: false, addedBy: false },
  beforeEach: cleanup,
  render,
};

/** The brief's order, measured top to bottom; the claimed column beside the computed KPIs, never inside them. */
export const Overview = {
  play: async ({ canvasElement }) => {
    await loaded(canvasElement);
    await until(() => canvasElement.querySelector('[data-testid="vt-readme"][data-state="ready"]') && canvasElement.querySelector('[data-testid="vtk-l0"]'), 'the README and the KPI head');
    // WHY the KPIs above the README (PEP 0014; Zach, Oct 27: "The overview page should really almost feel like a landing
    // page ... at a glance I kinda want to be able to see like the important KPIs at the top"): Oct 14's order put the
    // README first; this ruler follows the new pick
    const order = ['[data-testid="vt-kpi-grid"]', '[data-testid="vt-readme"]', '[data-testid="vt-destination"]', '[data-testid="vt-gates"]', '[data-testid="vt-memory-rules"]'].map((s) => top(canvasElement, s));
    await expect(order.every((y) => y != null)).toBe(true);
    await expect(order).toEqual(order.slice().sort((a, b) => a - b));
    const comp = canvasElement.querySelector('[data-testid="vt-kpi-computed"]').getBoundingClientRect();
    const said = canvasElement.querySelector('[data-testid="vt-claimed"]').getBoundingClientRect();
    await expect(said.left).toBeGreaterThanOrEqual(comp.right);        // beside, never under or inside
    await expect(getComputedStyle(canvasElement.querySelector('[data-testid="vt-claimed"]')).borderTopStyle).toBe('dashed');
    // the claim that the gate contradicts reads "disagrees", in the claimed column only
    await expect(canvasElement.querySelector('[data-testid="vt-claim"]').dataset.check).toBe('disagrees');
    // vt state's destination word, and the one failing gate marked as the next leg
    await expect(canvasElement.querySelector('[data-testid="vt-dest-status"]').textContent).toBe('set · 0 of 1 met');
    await expect(canvasElement.querySelector('[data-testid="vt-gate"][data-next="1"]').dataset.gateId).toBe('gate.success_floor');
  },
};
/** Gates as a rung ladder by `order`: one square per gate, left to right in order, the first failing one ringed. */
export const GateLadder = {
  name: 'Gates · a rung ladder',
  args: { gates: true },
  play: async ({ canvasElement }) => {
    await loaded(canvasElement);
    const rungs = [...canvasElement.querySelectorAll('[data-testid="vt-gate-rung"]')];
    await expect(rungs.map((r) => r.dataset.gateId)).toEqual(GATES.map((g) => g.id));
    const xs = rungs.map((r) => r.getBoundingClientRect().left);
    await expect(xs).toEqual(xs.slice().sort((a, b) => a - b));
    await expect(rungs.map((r) => r.dataset.pass)).toEqual(['pass', 'fail', 'not evaluated']);
    await expect(getComputedStyle(rungs[1]).outlineStyle).toBe('solid');   // the next leg, ringed
    await expect(getComputedStyle(rungs[0]).outlineStyle).toBe('none');
    const next = canvasElement.querySelector('[data-testid="vt-next-leg"]');
    await expect(next.closest('[data-testid="vt-gate"]').dataset.gateId).toBe('gate.success_floor');
    await expect(canvasElement.querySelector('[data-testid="vt-gate"][data-gate-id="gate.success_floor"]').textContent).toMatch(/due Oct 22/);
  },
};
/** Define, the empty state: a track with no destination and no KPI says which parts of its contract are missing, and
 *  the sections it would fill are absent, not empty boxes. */
export const Define = {
  args: { track: 't-busy' },
  play: async ({ canvasElement }) => {
    await loaded(canvasElement);
    const parts = [...canvasElement.querySelectorAll('[data-testid="vt-define-part"]')];
    await expect(parts.filter((p) => p.dataset.have === 'false').map((p) => p.dataset.key)).toEqual(['vibe-goal · vibe-done-when', 'vibe-kpi']);
    await expect(parts.find((p) => p.dataset.key === 'vibe-sessions').dataset.have).toBe('true');
    await expect(canvasElement.querySelector('[data-testid="vt-destination"]')).toBeNull();
    await expect(canvasElement.querySelector('[data-testid="vt-gates"]')).toBeNull();
    await expect(top(canvasElement, '[data-testid="vt-define"]')).toBeLessThan(top(canvasElement, '[data-testid="vt-subtracks"]'));
  },
};
/** A track an agent added (PEP 0011 §15, §16: no accept needed): the Overview opens by saying so, who and which model,
 *  styled apart as what was said (an accent rule), with Reject where the bundle grants edit. No proposals remain. */
export const AddedByAgent = {
  args: { track: 't-needs', addedBy: true },
  play: async ({ canvasElement }) => {
    await loaded(canvasElement);
    const a = await until(() => canvasElement.querySelector('[data-testid="vt-added-by"]'), 'the added-by callout');
    await expect(visible(a)).toBe(true);
    await expect(getComputedStyle(a).boxShadow).toMatch(/inset/);
    await expect(a.textContent).toMatch(/added by agent/);
    await expect(a.textContent).toMatch(/claude-code · claude-opus-5-5/);
    await expect([...a.querySelectorAll('[data-testid="vt-added-reject"]')].filter(visible).length).toBe(1);
    await expect(canvasElement.querySelector('[data-testid="vt-proposal"]')).toBeNull();
    await expect(top(canvasElement, '[data-testid="vt-added-by"]')).toBeLessThan(top(canvasElement, '[data-section="readme"]'));
  },
};
/** Activity: vt state's timeline; a chip shows only its kinds, and its number is the list's own length. */
export const Activity = {
  args: { tab: 'activity', kind: 'kpi' },
  play: async ({ canvasElement }) => {
    await loaded(canvasElement, 'activity');
    const all = window.VT.B.track('t-claim').data.timeline;
    const evs = [...canvasElement.querySelectorAll('[data-testid="vt-timeline-event"]')].filter(visible);
    await expect(evs.length).toBe(all.filter((e) => e.kind === 'kpi').length);
    await expect(evs.every((e) => e.dataset.kind === 'kpi')).toBe(true);
    const chip = canvasElement.querySelector('[data-testid="vt-activity-chip"][data-kind="kpi"]');
    await expect(chip.getAttribute('aria-pressed')).toBe('true');
    await expect(chip.textContent).toMatch(new RegExp(`${evs.length}$`));
  },
};
/** What was said is styled apart in the timeline too: the claims read "claimed", in italics. */
export const ActivityClaims = {
  name: 'Activity · claimed',
  args: { tab: 'activity', kind: 'claim' },
  play: async ({ canvasElement }) => {
    await loaded(canvasElement, 'activity');
    const evs = [...canvasElement.querySelectorAll('[data-testid="vt-timeline-event"]')].filter(visible);
    await expect(evs.length).toBeGreaterThan(0);
    for (const e of evs) await expect(getComputedStyle(e.querySelector('.pg-etl')).fontStyle).toBe('italic');
  },
};
/** Agents: live reads yes, no or unknown from the live files, never "idle" for unknown. */
export const Agents = {
  args: { track: 't-subagent', tab: 'agents' },
  play: async ({ canvasElement }) => {
    await loaded(canvasElement, 'agents');
    const sessions = window.VT.B.track('t-subagent').data.sessions;
    const rows = [...canvasElement.querySelectorAll('[data-testid="vt-track-agent"]')];
    // V-10: a subagent's row (its `parent` one of these rows) starts folded under its parent's "N subagents"
    const nested = sessions.filter((s) => s.parent && sessions.some((x) => x.sid === s.parent));
    await expect(rows.length).toBe(sessions.length - nested.length);
    for (const s of nested) {
      const parent = rows.find((r) => r.dataset.sessionId === s.parent);
      await expect(parent.querySelector('[data-testid="vt-agent-fold"]').getAttribute('aria-expanded')).toBe('false');
    }
    for (const r of rows) {
      const s = sessions.find((x) => x.sid === r.dataset.sessionId);
      const word = s.live === true ? 'yes' : s.live === false ? 'no' : 'unknown';
      await expect(r.querySelector('[data-testid="vt-agent-live"]').textContent).toMatch(new RegExp(`^live ${word}`));
    }
  },
};
/** Auditor: the track's audit claims, one round each, newest first. */
export const Auditor = {
  args: { tab: 'auditor' },
  play: async ({ canvasElement }) => {
    await loaded(canvasElement, 'auditor');
    const audits = window.VT.B.track('t-claim').data.claims.filter((c) => c.kind === 'audit');
    const rounds = [...canvasElement.querySelectorAll('[data-testid="vt-audit-round"]')];
    await expect(rounds.map((r) => r.dataset.name)).toEqual(audits.slice().sort((a, b) => Date.parse(b.ts) - Date.parse(a.ts)).map((c) => c.id));
  },
};
/** Reports: present because the note declares vibe-reports; the selected report in a sandboxed frame. */
export const Reports = {
  args: { tab: 'reports' },
  play: async ({ canvasElement }) => {
    await loaded(canvasElement, 'reports');
    await expect(canvasElement.querySelectorAll('[data-testid="vt-report"]').length).toBe(window.VT.B.track('t-claim').data.refs.reports.length);
    const frame = await until(() => document.querySelector('.vt-keep:not([hidden]) iframe[data-testid="vt-report-frame"]'), 'the report frame');
    await expect(frame.getAttribute('sandbox')).toBe('allow-scripts');
    const slot = canvasElement.querySelector('[data-testid="vt-report-slot"]').getBoundingClientRect(), box = frame.getBoundingClientRect();
    await expect(Math.abs(slot.top - box.top) + Math.abs(slot.left - box.left)).toBeLessThan(3);
  },
};
/** A track with no reports has no Reports tab at all (absent, not greyed). */
export const NoReports = {
  name: 'No Reports tab without vibe-reports',
  args: { track: 't-needs' },
  play: async ({ canvasElement }) => {
    await loaded(canvasElement);
    await expect(canvasElement.querySelector('[data-testid="vt-track-tab-reports"]')).toBeNull();
  },
};
export const Phone = {
  name: 'Phone · 390',
  ...PHONE,
  play: async ({ canvasElement }) => {
    await loaded(canvasElement);
    await expect(document.documentElement.scrollWidth).toBeLessThanOrEqual(document.documentElement.clientWidth);
    // the claimed column stacks under the KPIs on a phone
    const comp = canvasElement.querySelector('[data-testid="vt-kpi-computed"]').getBoundingClientRect();
    const said = canvasElement.querySelector('[data-testid="vt-claimed"]').getBoundingClientRect();
    await expect(said.top).toBeGreaterThanOrEqual(comp.bottom - 0.5);
  },
};
