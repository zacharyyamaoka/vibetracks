// track.js#VT.ui.auditRounds({ audits, open, bodies }): a track's audit rounds and their verdicts. Which rounds are open
// and the text of their files are props: the page keeps the open set and reads each file (audit?track=&name=).
import { expect } from 'storybook/test';
import { PART, frame, fixtureTrack, chip } from '../_shared/parts.js';
import { PHONE } from '../_shared/layers.js';

const round = (name, ts, verdict, tone, headline, extra) => Object.assign({ name, path: `/home/fix/audits/${name}`, ts, verdict, tone, headline, bytes: 120, took_s: null, prompt: null, model: null, effort: null, provider: null }, extra || {});
const ROUNDS = [
  round('2026-10-09-grasp-r3.md', '2026-10-09T16:10:00-07:00', 'Sound', 'green', 'SOUND: the ruler holds.', { took_s: 1380, model: 'gpt-6.1-sol', effort: 'xhigh', provider: 'openai' }),
  round('2026-10-08-grasp-r2.md', '2026-10-09T10:30:00-07:00', 'Sound With Fixes', 'yellow', 'SOUND WITH FIXES: two minor findings.', { took_s: 960, model: 'gpt-6.1-sol', effort: 'xhigh', provider: 'openai' }),
  round('2026-10-08-grasp-r1.md', '2026-10-09T10:20:00-07:00', 'Unsound', 'red', 'UNSOUND - the ruler can be gamed.', { took_s: 1200, model: 'gpt-6.1-sol', effort: 'xhigh', provider: 'openai' }),
];
const audits = (rounds, unknown) => ({ globs: ['audits/*-grasp-*.md'], rounds, unknown: unknown || null });
const BODY = '**SOUND WITH FIXES: two minor findings.**\n\n1. The ruler is frozen, but the prompt file was edited after the run started.\n2. Two picks are counted twice in the summary table.\n';
const render = ({ rounds, unknown, open, bodies }) => frame(window.VT.ui.auditRounds({ audits: audits(rounds, unknown || null), open, bodies }));

export default {
  title: 'Patterns/Audit rounds',
  tags: ['autodocs'],
  parameters: { ...PART, docs: { description: { component: 'Every audit round on a track: the last verdict, how many rounds, the split by verdict and the median time to a verdict, then one row per round (open it to read the file). '
    + 'Verdicts come from each file\'s first lines; model, effort and time from the files beside it. What was not recorded reads "unknown". '
    + '`VT.ui.auditRounds({ audits, open, bodies })`, audits from `trackDoc.audits`.' } } },
  argTypes: {
    rounds: { control: 'object', description: '`props.audits.rounds` (trackDoc.audits.rounds[]): { name, path, ts, verdict, tone: green | yellow | red | none, headline, took_s, model, effort }', table: { type: { summary: 'AuditRound[]' } } },
    unknown: { control: 'text', description: '`props.audits.unknown`: why there is no round (said when `rounds` is empty)' },
    open: { control: 'check', options: ROUNDS.map((r) => r.name), description: '`props.open`: the rounds expanded (by file name); the page keeps this set per visit' },
    bodies: { control: 'object', description: '`props.bodies`: an open round\'s file text, by name: { data } or { error }; absent: still reading' },
  },
  args: { rounds: ROUNDS, unknown: '', open: [], bodies: {} },
  render,
};

export const Default = {
  play: async ({ canvasElement }) => {
    const r = [...canvasElement.querySelectorAll('[data-testid="vt-audit-round"]')];
    await expect(r.length).toBe(3);
    // newest first; the last verdict leads the stats
    await expect(r[0].dataset.name).toBe(ROUNDS[0].name);
    await expect(canvasElement.querySelector('.pg-stats b').textContent).toBe('Sound');
    await expect(canvasElement.querySelector('[data-testid="vt-audit-body"]')).toBeNull();
  },
};
/** One round open, its file read: the text under its row, escaped as plain text. */
export const Open = {
  args: { open: [ROUNDS[1].name], bodies: { [ROUNDS[1].name]: { data: BODY, error: null } } },
  play: async ({ canvasElement }) => {
    const row = canvasElement.querySelector(`[data-testid="vt-audit-round"][data-name="${ROUNDS[1].name}"]`);
    await expect(row.querySelector('button').getAttribute('aria-expanded')).toBe('true');
    await expect(row.querySelector('[data-testid="vt-audit-body"]').textContent).toBe(BODY);
  },
};
/** Open while its file is read, and open with a file that could not be read. */
export const OpenReading = {
  name: 'Open · reading, and unreadable',
  args: { open: [ROUNDS[0].name, ROUNDS[2].name], bodies: { [ROUNDS[2].name]: { data: null, error: 'HTTP 404' } } },
  play: async ({ canvasElement }) => {
    const bodies = [...canvasElement.querySelectorAll('[data-testid="vt-audit-body"]')].map((b) => b.textContent);
    await expect(bodies).toEqual(['Reading…', 'Could not read the file: HTTP 404']);
  },
};
/** No round on file: the reason, never an empty table. */
export const NotMeasured = {
  name: 'Not measured (no rounds)',
  args: { rounds: [], unknown: 'no audit file matches this track\'s globs' },
  play: async ({ canvasElement }) => {
    await expect(canvasElement.textContent).toMatch(/no audit file matches/);
  },
};
/** Rounds with nothing recorded beside them: model, effort and time read "unknown". */
export const Stale = { name: 'Stale (unrecorded)', args: { rounds: ROUNDS.map((r) => Object.assign({}, r, { took_s: null, model: null, effort: null })) } };
export const LongText = { name: 'Long text', args: { rounds: [round('2026-10-09-a-very-long-audit-file-name-that-a-loop-wrote-for-its-third-wave-r12.md', '2026-10-09T16:10:00-07:00', 'Sound With Fixes', 'yellow', 'SOUND WITH FIXES: the ruler holds on the held-out set, but the hospital replay shows a four-point drop the summary does not mention, and the prompt file was edited after the run started', { took_s: 7300, model: 'gpt-6.1-sol', effort: 'xhigh' })].concat(ROUNDS) } };
export const Phone = { name: 'Phone · 390', ...PHONE };
export const FromFixture = {
  name: 'From the fixture',
  argTypes: { rounds: { table: { disable: true } }, unknown: { table: { disable: true } }, open: { table: { disable: true } } },
  render: (args, ctx) => {
    const x = fixtureTrack(ctx, (d) => ((d.audits || {}).rounds || []).length > 0) || fixtureTrack(ctx);
    return chip(frame(window.VT.ui.auditRounds({ audits: x.doc.audits, open: [], bodies: {} })), `${x.set.label} · ${x.track.title}`);
  },
};
