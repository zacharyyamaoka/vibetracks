// track.js agentsTable + views.js: who worked on a track, as the page draws it from the BUNDLE (PEP 0011 contract F, the
// fix round's V-10). state.json's inputs [] means no agent event was ingested on this machine: the page says "not
// ingested", never "no agent matched" or "no agents"; a share that leaves sessions out says so; a subagent's row folds
// under its parent's by the row's `parent` field (never by parsing a sid), one indent in, and every row shows its
// worked_s_7d. Each story derives the committed synthetic bundle the way vt state would write it, mounts the real page
// and MEASURES what was drawn (DOM order, rects, text). Round 1 found the cases on real tracks (ruckig, scantunnel).
import { expect, userEvent } from 'storybook/test';
import { page, derive, clone, until, HOME } from '../_shared/page.js';
import { PAGE } from '../_shared/layers.js';

const text = (el) => (el ? el.textContent.replace(/\s+/g, ' ').trim() : '');

/** The set with state.json and track files changed by fn(state, files), as vt state would write them. */
function variant(set, note, fn) {
  const state = clone(set.get('state.json'));
  const bundle = clone(set.get('bundle.json'));
  const files = {};
  const file = (id) => (files[`tracks/${id}.json`] = files[`tracks/${id}.json`] || clone(set.get(`tracks/${id}.json`)));
  fn({ state, bundle, file });
  return derive(set, Object.assign({ 'state.json': state, 'bundle.json': bundle }, files), note);
}
const at = (route) => (note, fn) => (args, ctx) => page(ctx, (set) => ({ set: variant(set, note, fn), route }));
const agentsOf = (id) => at({ name: 'track', id, query: { tab: 'agents' } });
const home = at({ name: 'home' });

/** Nothing ingested on this machine (state.inputs []): the summary keeps vt state's counts, the rows are none. */
const notIngested = ({ state, file }) => {
  state.inputs = [];
  for (const t of state.tracks) { t.sessions = { live: 0, working: 0, total_7d: null }; t.answer.moving = Object.assign({}, t.answer.moving, { worked_s_24h: null, worked_s_7d: null, last_activity: t.last_producer_write || null, why: 'no agent events ingested on this machine yet (vt serve or vt tick ingests)' }); }
  for (const t of state.tracks) { const f = file(t.id); f.sessions = []; f.worked_daily = []; }
};

export default {
  title: 'Pages/Track · Agents',
  tags: ['autodocs'],
  parameters: { ...PAGE.parameters, ...HOME, data: 'synthetic', docs: { ...HOME.docs, description: { component: 'The Agents tab and the Home\'s agent cells from the bundle: "not ingested" when state.inputs is empty, "not in this share" when a share leaves sessions out, subagents folded under their parent by the row\'s parent field, worked over 7 d.' } } },
};

/** state.inputs []: the Agents tab says nothing was ingested here, never that no agent matched. */
export const NotIngested = {
  name: 'V-10 · nothing ingested: the Agents tab',
  render: agentsOf('t-needs')('state.inputs [] (nothing ingested)', notIngested),
  play: async ({ canvasElement }) => {
    const empty = await until(() => canvasElement.querySelector('[data-testid="vt-agents-empty"]'), 'the empty state');
    await expect(text(empty)).toContain('No agent events ingested on this machine yet');
    await expect(text(empty)).not.toContain('No agent matched');
    await expect(empty.dataset.why).toBe('not-ingested');
  },
};
/** Ingested, and no session joined this track: the old words stand. */
export const NoneMatched = {
  name: 'V-10 · ingested, none matched',
  render: agentsOf('t-needs')('t-needs: no session rows', ({ file }) => { file('t-needs').sessions = []; }),
  play: async ({ canvasElement }) => {
    const empty = await until(() => canvasElement.querySelector('[data-testid="vt-agents-empty"]'), 'the empty state');
    await expect(text(empty)).toBe('No agent matched this track in the last 7 days.');
  },
};
/** state.inputs []: the Home's Agents column says "not ingested", never "no agents"; a quiet row never claims "no
 *  activity in 7 d" for agents nobody observed. */
export const HomeNotIngested = {
  name: 'V-10 · nothing ingested: the Home',
  render: home('state.inputs [] (nothing ingested)', notIngested),
  play: async ({ canvasElement }) => {
    const rows = await until(() => { const r = [...canvasElement.querySelectorAll('[data-testid="vt-home-track"]')]; return r.length ? r : null; }, 'the rows');
    for (const r of rows) {
      const agents = r.querySelector('[data-testid="vt-home-agents"]');
      await expect(text(agents), r.dataset.trackId).toBe('not ingested');
      await expect(text(r.querySelector('[data-testid="vt-home-moving"] small')), r.dataset.trackId).not.toBe('no activity in 7 d');
    }
    // a track with no producer write either: nothing observed at all, said as such (a producer write still reads as one)
    const quiet = rows.filter((r) => !window.VT.findTrack(r.dataset.trackId).last_producer_write && !(window.VT.findTrack(r.dataset.trackId).children || []).length);
    await expect(quiet.length).toBeGreaterThan(0);
    for (const r of quiet) await expect(text(r.querySelector('[data-testid="vt-home-moving"] small')), r.dataset.trackId).toBe('agents not ingested');
  },
};

/** A subagent's row (its `parent` the orchestrator's sid, contract F) folds under its parent's: one click on "1
 *  subagent" shows it right after its parent, one indent in; every row says its worked time over 7 d. */
export const SubagentFolds = {
  name: 'V-10 · a subagent folds under its parent',
  render: agentsOf('t-subagent')('t-subagent: parent + worked_s_7d on the rows', ({ file }) => {
    const f = file('t-subagent');
    const parent = f.sessions.find((s) => !s.sid.includes('/'));
    for (const s of f.sessions) {
      s.parent = s === parent ? null : parent.sid;
      s.worked_s_7d = s === parent ? 7200 : 1800;
    }
  }),
  play: async ({ canvasElement }) => {
    const VT = window.VT;
    const f = VT.B.track('t-subagent').data;
    const parent = f.sessions.find((s) => !s.parent), child = f.sessions.find((s) => s.parent);
    const rowOf = (sid) => [...canvasElement.querySelectorAll('[data-testid="vt-track-agent"]')].find((r) => r.dataset.sessionId === sid) || null;
    await until(() => rowOf(parent.sid), `the parent row (${text(canvasElement.querySelector('.pg-body')).slice(0, 200)})`);
    // folded: the child is not a row of its own yet
    await expect(rowOf(child.sid)).toBeNull();
    const fold = rowOf(parent.sid).querySelector('[data-testid="vt-agent-fold"]');
    await expect(text(fold)).toBe('1 subagent');
    await expect(fold.getAttribute('aria-expanded')).toBe('false');
    // WHY read fresh and retried: a re-render (a track file arriving) between reading the fold and the click replaces it
    for (let k = 0; k < 5 && !rowOf(child.sid); k++) {
      await userEvent.click(rowOf(parent.sid).querySelector('[data-testid="vt-agent-fold"]'));
      await new Promise((r) => setTimeout(r, 50));
    }
    const kid = await until(() => rowOf(child.sid), 'the subagent row');
    await expect(rowOf(parent.sid).querySelector('[data-testid="vt-agent-fold"]').getAttribute('aria-expanded')).toBe('true');
    // DOM order: right after its parent
    const order = [...canvasElement.querySelectorAll('[data-testid="vt-track-agent"]')].map((r) => r.dataset.sessionId);
    await expect(order.indexOf(child.sid)).toBe(order.indexOf(parent.sid) + 1);
    await expect(kid.dataset.depth).toBe('1');
    await expect(kid.dataset.parent).toBe(parent.sid);
    // indentation, measured: the subagent's title starts at least 16 px further right than its parent's
    const x = (r) => r.querySelector('.nm .t').getBoundingClientRect().left;
    await expect(x(kid) - x(rowOf(parent.sid))).toBeGreaterThanOrEqual(16);
    // worked over 7 d, from the row's worked_s_7d (never "unknown" when the row carries it)
    const worked = (r) => text(r.querySelector('span.wk[title^="worked"] small'));
    await expect(worked(rowOf(parent.sid))).toContain(`${VT.dur(7200)} in 7 d`);
    await expect(worked(kid)).toContain(`${VT.dur(1800)} in 7 d`);
  },
};

/** A share that leaves sessions out (include sessions: none): the track file has no sessions and the summary no
 *  counts; the page says "not in this share", never "unknown" or "no agent matched". */
export const NotInShare = {
  name: 'V-10 · a share without sessions',
  render: agentsOf('t-needs')('a share: sessions none', ({ state, bundle, file }) => {
    bundle.audience = { kind: 'share', space: 'work', share: 'public', public: true };
    bundle.capabilities = {};
    delete state.inputs;
    for (const t of state.tracks) delete t.sessions;
    delete file('t-needs').sessions;
  }),
  play: async ({ canvasElement }) => {
    const empty = await until(() => canvasElement.querySelector('[data-testid="vt-agents-empty"]'), 'the empty state');
    await expect(text(empty)).toBe('Agent sessions are not in this share.');
    await expect(empty.dataset.why).toBe('share');
  },
};
export const HomeNotInShare = {
  name: 'V-12 · a share without sessions: the Home',
  render: home('a share: sessions none', ({ state, bundle }) => {
    bundle.audience = { kind: 'share', space: 'work', share: 'public', public: true };
    bundle.capabilities = {};
    delete state.inputs;
    for (const t of state.tracks) delete t.sessions;
  }),
  play: async ({ canvasElement }) => {
    const rows = await until(() => { const r = [...canvasElement.querySelectorAll('[data-testid="vt-home-track"]')]; return r.length ? r : null; }, 'the rows');
    for (const r of rows) await expect(text(r.querySelector('[data-testid="vt-home-agents"]')), r.dataset.trackId).toBe('not in this share');
  },
};
