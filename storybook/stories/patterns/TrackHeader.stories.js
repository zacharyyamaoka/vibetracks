// track.js#VT.ui.trackHeader(props) and VT.ui.needsBanner(props): a track page's head (breadcrumb, title and mode, the
// state line, purpose, the "Needs you" callout, the tab list). The page builds the props from the home document's
// track and the track document; this story builds them from its args.
import { expect } from 'storybook/test';
import { PART, frame, fixtureTrack, chip } from '../_shared/parts.js';
import { PHONE } from '../_shared/layers.js';

const TABS = { tabs: [{ id: 'overview', label: 'Overview' }, { id: 'activity', label: 'Activity' }, { id: 'agents', label: 'Agents', note: '1 live' }, { id: 'auditor', label: 'Auditor', note: '2 rounds' }], selected: 'overview' };
const NEEDS = { href: '#/review?track=t-claim', blocking: 1, open: 2, questions: 1, waitingSessions: 0, why: 'loop triage: 1 blocking', waitingSeconds: 10800, unknownAges: 0 };

function render({ title, purpose, word, why, health, mode, needs, ancestors, lastAction, treeProblems, fileProblems }) {
  const VT = window.VT;
  const dot = { needs_you: 'awaiting', error: 'error', working: 'running', done: 'done', archived: 'done' }[word] || 'idle';
  return frame(VT.ui.trackHeader({
    id: 't-claim', title, purpose, mode: mode === 'none' ? null : { word: mode, why: `the loop says ${mode}` }, project: { id: 'fixture-robotics', name: 'Fixture Robotics' },
    ancestors, state: { word, why, dot, needCount: needs ? 3 : 0, waitingSeconds: needs ? 10800 : null, href: '#/review?track=t-claim' }, health,
    lastAction: lastAction || null, clankHref: null, needs: word === 'needs_you' && needs ? NEEDS : null, treeProblems, fileProblems, tabs: TABS,
  }) + `<div role="tabpanel" id="vt-tabpanel" aria-labelledby="vt-tab-overview"></div>`);
}

export default {
  title: 'Patterns/Track header',
  tags: ['autodocs'],
  parameters: { ...PART, docs: { description: { component: 'The head of a track page: Home / project / parent tracks / this track; the title (double-click renames it) and its mode; '
    + 'the state word, its reason, health and the last agent entry; the purpose; the amber "Needs you" callout when decisions wait (VT.ui.needsBanner: what waits, how long, one click to Review); then the tabs. '
    + 'A refused vibe-parent or vibe-readme / vibe-tabs entry is named in a banner, with the note to fix. `VT.ui.trackHeader(props)`.' } } },
  argTypes: {
    title: { control: 'text', description: '`props.title` (track.title)' },
    purpose: { control: 'text', description: '`props.purpose` (track.purpose)' },
    word: { control: 'select', options: ['needs_you', 'error', 'stale', 'working', 'idle', 'done'], description: '`props.state.word`' },
    why: { control: 'text', description: '`props.state.why`' },
    health: { control: 'inline-radio', options: ['green', 'yellow', 'red', 'none'], description: '`props.health`' },
    mode: { control: 'inline-radio', options: ['optimize', 'discover', 'none'], description: '`props.mode.word`; none: the backend reported no mode' },
    needs: { control: 'boolean', description: 'With needs_you: the callout (`props.needs`, VT.ui.needsBanner)' },
    ancestors: { control: 'object', description: '`props.ancestors`: parent tracks, top-level first ({ id, title })' },
    lastAction: { control: 'text', description: '`props.lastAction`: ISO time of vt state\'s last activity (agent or producer); empty: "no activity in 7 d"' },
    treeProblems: { control: 'object', description: '`props.treeProblems`: a refused vibe-parent, naming the note' },
    fileProblems: { control: 'object', description: '`props.fileProblems` (trackDoc.files.problems)' },
  },
  args: { title: 'Claim fixture', purpose: 'Prove the claim on a frozen ruler before the pilot.', word: 'needs_you', why: 'loop triage: 1 blocking · 2 open', health: 'yellow', mode: 'optimize',
    needs: true, ancestors: [{ id: 't-busy', title: 'Busy fixture' }], lastAction: '2026-10-09T11:40:00-07:00', treeProblems: [], fileProblems: [] },
  render,
};

export const Default = {
  tags: ['proves:VT-024'],
  parameters: { proves: { 'VT-024': 'A sub-track\'s page header walks its ancestry: Home / project / parent track / the track' } },
  play: async ({ canvasElement }) => {
    await expect(canvasElement.querySelector('[data-testid="vt-track-crumb"]').textContent).toBe('Home / Fixture Robotics / Busy fixture / Claim fixture');
    const callout = canvasElement.querySelector('[data-testid="vt-track-needs"]');
    await expect(callout.getAttribute('href')).toBe('#/review?track=t-claim');
    // V-12: blocking is part of the open count ("1 blocking · 2 open" read as three)
    await expect(callout.textContent).toMatch(/2 open, 1 of them blocking · 1 open question/);
    await expect(callout.querySelector('.age').textContent).toBe('3h');
    await expect(canvasElement.querySelector('[data-testid="vt-track-mode"]').textContent).toBe('Optimize');
    // V-12: the time is vt state's moving.last_activity, agent time or a producer write
    await expect(canvasElement.querySelector('.pg-tsub').textContent).toMatch(/last activity \(agent or producer\) 20 min ago/);
  },
};
export const Working = { args: { word: 'working', why: 'last action 4 min ago', health: 'green' }, play: async ({ canvasElement }) => { await expect(canvasElement.querySelector('[data-testid="vt-track-needs"]')).toBeNull(); } };
/** Nothing known: no mode reported, no agent entry in 7 days. */
export const NotMeasured = {
  name: 'Not measured',
  args: { word: 'idle', why: 'no activity observed', health: 'none', mode: 'none', lastAction: '', purpose: '', ancestors: [] },
  play: async ({ canvasElement }) => {
    await expect(canvasElement.querySelector('[data-testid="vt-track-mode"]').textContent).toBe('mode unknown');
    await expect(canvasElement.querySelector('.pg-tsub').textContent).toMatch(/no activity in 7 d/);
  },
};
export const Stale = { args: { word: 'stale', why: 'no agent entry or loop write for 32 h (stall rule 24 h)', health: 'red', lastAction: '2026-10-08T04:00:00-07:00' } };
/** Refused declarations: each said in a banner, naming the note to fix. */
export const Problems = {
  tags: ['proves:VT-024'],
  parameters: { proves: { 'VT-024': 'A refused vibe-parent is said in a banner that names the note to fix' } },
  args: { treeProblems: ['t-claim.md: vibe-parent t-gone is not a track; this track stands at top level'], fileProblems: ['t-claim.md: vibe-tabs[0] path \'notes.html\' must be an absolute path; skipped'] },
  play: async ({ canvasElement }) => {
    await expect(canvasElement.querySelector('[data-testid="vt-track-tree-problem"]').textContent).toMatch(/vibe-parent t-gone/);
    await expect(canvasElement.querySelector('[data-testid="vt-track-files-problem"]').textContent).toMatch(/must be an absolute path/);
  },
};
export const LongText = {
  name: 'Long text',
  args: { title: 'Pick every object class the hospital waste stream holds, including soft plastics and sharps containers', purpose: 'A purpose long enough to wrap: '.repeat(6),
    ancestors: [{ id: 'a', title: 'A parent track with a long title' }, { id: 'b', title: 'And its child, also long' }] },
};
export const Phone = { name: 'Phone · 390', ...PHONE };
/** The fixture's own needs-you track, its props built the way the page builds them. */
export const FromFixture = {
  name: 'From the fixture',
  parameters: { controls: { disable: true } },
  render: (args, ctx) => {
    const VT = window.VT;
    const x = fixtureTrack(ctx, (d, t) => t.state.word === 'needs_you') || fixtureTrack(ctx);
    const t = x.track, n = t.needs_you || {};
    // the page's own reading of the bundle (track.js#header): the top-level ancestor is the project, the rest the crumbs
    const up = VT.B.ancestors(t.id);
    return chip(frame(VT.ui.trackHeader({ id: t.id, title: t.title, purpose: null, mode: null, showMode: false, project: up[0] ? { id: up[0].id, name: up[0].title } : null,
      topLevel: !up.length, ancestors: up.slice(1).map((a) => ({ id: a.id, title: a.title })), freshness: VT.B.freshness(),
      state: VT.stateProps(t, x.set.doc), health: t.health.color, lastAction: t.last_action ? t.last_action.ts : null,
      needs: t.state.word === 'needs_you' ? { href: `#/review?track=${encodeURIComponent(t.id)}`, blocking: n.blocking, open: n.open, questions: (n.open_questions || []).length,
        waitingSessions: n.waiting_sessions, why: t.state.why, waitingSeconds: VT.needAge(t, x.set.doc), unknownAges: n.unknown_ages } : null,
      fileProblems: ((x.doc.files || {}).problems) || [], tabs: TABS }) + '<div role="tabpanel" id="vt-tabpanel" aria-labelledby="vt-tab-overview"></div>'), `${x.set.label} · ${t.title}`);
  },
};
