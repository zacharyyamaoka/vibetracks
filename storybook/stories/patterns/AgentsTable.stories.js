// track.js#VT.ui.agentsTable({ sessions, agents }): who works a track, on which provider, model and account, and how
// each session was joined to it. sessions: the home document's track.sessions[]; agents: the track document's agents{}.
import { expect } from 'storybook/test';
import { PART, frame, fixtureTrack, chip } from '../_shared/parts.js';
import { PHONE } from '../_shared/layers.js';

/** A session in the home document's shape (compose.py), synthetic. */
function session(id, extra) {
  return Object.assign({
    id, title: `Lane ${id}`, live: false, status: null, waiting_for: null, branch: `claude/${id}`, cwd: `/home/fix/repo/.claude/worktrees/${id}`,
    account: 'claude-fixa', entrypoint: 'claude-desktop', subagent_files: 0, join: { by: 'branch', value: 'claude/t-claim-*' },
    worked: { h24_s: 5400, d7_s: 18000 }, last_action: { ts: '2026-10-09T11:40:00-07:00' }, state: { word: 'idle' },
    open: { desktop: null, remote_control: null, resume: `claude --resume ${id}` }, remote: null,
  }, extra || {});
}
const SESSIONS = [
  session('lane-a', { live: true, status: 'busy', state: { word: 'working' }, open: { desktop: 'claude://resume?session=lane-a', remote_control: null, resume: null }, subagent_files: 3 }),
  session('lane-b', { live: true, status: 'waiting', waiting_for: 'input', state: { word: 'needs_you' } }),
  session('lane-c', { remote: { host: 'bam-laptop', as_of: '2026-10-09T11:34:00-07:00', current: true, last_event_ts: '2026-10-09T11:33:00-07:00', model: 'claude-opus-5-5', agent: 'claude-code' },
    state: { word: 'working' }, open: { desktop: null, remote_control: 'https://claude.ai/code/session-lane-c', resume: null } }),
  session('lane-d', { last_action: { ts: '2026-10-07T09:00:00-07:00' }, worked: { h24_s: 0, d7_s: 7200 }, state: { word: 'ended' } }),
];
const AGENTS = { 'lane-a': { model: 'claude-opus-5-5', model_source: 'transcript: message.model', provider: 'claude-code' },
  'lane-b': { model: 'gpt-6.1-sol', model_source: 'codex log', provider: 'codex' }, 'lane-d': { model: 'claude-sonnet-5-5', model_source: 'transcript: message.model' } };
const LONG = 'a-very-long-branch-name/that-an-agent-made-up-for-its-worktree-while-chasing-a-flaky-test-in-the-grasp-loop';

const rows = (root) => [...root.querySelectorAll('[data-testid="vt-track-agent"]')];

export default {
  title: 'Patterns/Agents table',
  tags: ['autodocs'],
  parameters: { ...PART, docs: { description: { component: 'Every agent session matched to a track in the last 7 days, live ones first: its status dot, branch and folder, provider, model, account, '
    + 'the rule that joined it to the track, its state and hours worked, and how to open it. A model nobody recorded reads "unknown"; a session on another machine says "as of" its last report. '
    + '`VT.ui.agentsTable({ sessions, agents })`.' } } },
  argTypes: {
    sessions: { control: 'object', description: '`props.sessions` (homeDoc track.sessions[]): { id, title, live, status, branch, cwd, account, join{ by, value }, worked{ h24_s, d7_s }, last_action{ ts }, state{ word }, open{ desktop, remote_control, resume }, remote }', table: { type: { summary: 'Session[]' } } },
    agents: { control: 'object', description: '`props.agents` (trackDoc.agents): { sessionId: { model, model_source, provider } }', table: { type: { summary: 'Object<string, AgentInfo>' } } },
  },
  args: { sessions: SESSIONS, agents: AGENTS },
  render: ({ sessions, agents }) => frame(window.VT.ui.agentsTable({ sessions, agents })),
};

export const Default = {
  play: async ({ canvasElement }) => {
    const r = rows(canvasElement);
    await expect(r.length).toBe(SESSIONS.length);
    // live (and current-elsewhere) sessions first, the ended one last
    await expect(r[r.length - 1].dataset.sessionId).toBe('lane-d');
    await expect(r.find((x) => x.dataset.sessionId === 'lane-c').textContent).toMatch(/as of/);
    await expect(r.find((x) => x.dataset.sessionId === 'lane-b').querySelector('.pg-x.wk').textContent).toMatch(/Codex/);
  },
};
/** No session matched this track: the empty state, never an empty table. */
export const NotMeasured = {
  name: 'Not measured (no agents)',
  args: { sessions: [] },
  play: async ({ canvasElement }) => { await expect(canvasElement.textContent).toMatch(/No agent matched this track/); },
};
/** No model recorded for any session: "unknown", never a guessed model. */
export const Stale = {
  name: 'Stale (model unknown)',
  args: { agents: {}, sessions: SESSIONS.filter((s) => !s.remote) },
  play: async ({ canvasElement }) => {
    for (const r of rows(canvasElement)) await expect(r.querySelectorAll('.pg-x.wk')[1].textContent).toBe('unknown');
  },
};
export const LongText = { name: 'Long text', args: { sessions: SESSIONS.map((s) => Object.assign({}, s, { title: `${s.title} · ${LONG}`, branch: LONG })) } };
export const Phone = { name: 'Phone · 390', ...PHONE };
/** The fixture's own track: the richest one with sessions, its sessions and agents as the page passes them. */
export const FromFixture = {
  name: 'From the fixture',
  argTypes: { sessions: { table: { disable: true } }, agents: { table: { disable: true } } },
  render: (args, ctx) => {
    const x = fixtureTrack(ctx, (d, t) => t.sessions.length > 0) || fixtureTrack(ctx);
    return chip(frame(window.VT.ui.agentsTable({ sessions: x.track.sessions, agents: x.doc.agents })), `${x.set.label} · ${x.track.title}`);
  },
  play: async ({ canvasElement }) => { await expect(rows(canvasElement).length).toBeGreaterThan(0); },
};
