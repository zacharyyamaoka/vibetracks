// review.js: Review (docs/VIEWS.md, "Review"): the Oct 9 V1 default, Inbox -> Zen. The inbox is one line per top-level
// track (its tree of tracks; PEP 0011 §14), unfolding to one row per decision; Zen shows one decision at a time. Every need is a track file's (vt-state-track/1
// needs[], in the group vt state gave it). The plays measure what is on screen against those files.
import { expect, userEvent } from 'storybook/test';
import { page, derive, clone, until, HOME } from '../_shared/page.js';
import { PAGE, PHONE } from '../_shared/layers.js';

const WAITING = ['blocking', 'no_default', 'waiting'];
const RANK = { blocking: 0, no_default: 1, waiting: 2, defaulted: 3 };
/** Every waiting (and defaulted) need of the set's active tracks, from their files. */
function needsOf(filter) {
  const VT = window.VT;
  const out = [];
  for (const t of VT.doc.tracks) {
    if (filter ? t.id !== filter : ['done', 'archived'].includes(t.state.word)) continue;
    for (const n of VT.B.track(t.id).data.needs || []) out.push(Object.assign({ track: t.id }, n));
  }
  return out;
}
// WHY the closed-details test as well as the box: Chromium lays out a closed <details>' content (content-visibility:
// hidden) and reports its boxes, though nothing of it is painted
const visible = (el) => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0 && !el.closest('details:not([open])'); };
const boxes = (root, sel) => [...root.querySelectorAll(sel)].filter(visible);
/** The set seen as an export would carry it: audience share, no capabilities (PEP 0011 §4). */
const asShare = (set) => {
  const bundle = clone(set.bundle);
  bundle.audience = { kind: 'share', share: 'public', public: true };
  bundle.capabilities = {};
  return derive(set, { 'bundle.json': bundle }, 'as a share sees it (no capabilities)');
};
const render = ({ mode, track, open, share }, ctx) => page(ctx, (set) => {
  const query = {};
  if (mode === 'zen') query.zen = '1';
  if (track) query.track = track;
  if (open) query.open = open;
  return { route: { name: 'review', id: null, query }, set: share ? asShare(set) : set };
});

export default {
  title: 'Pages/Review',
  tags: ['autodocs'],
  parameters: { ...PAGE.parameters, ...HOME, docs: { ...HOME.docs, description: { component: 'What waits on you. The inbox: one line per top-level track (the tracks of its tree that wait, each with its own count and age), unfolding to one row per decision, what defaults without you folded into one optional line. '
    + 'Start review (Enter) runs Zen: one decision at a time, the one-line ask leading, media first, the full question below, "(Recommended)" first; Enter takes the recommendation, 1-9 an option, S skips, Esc returns. '
    + 'An answer is one record the loop reads with vt answers, only where the bundle grants `answer`; an export reads as a read-only list.' } } },
  argTypes: {
    mode: { control: 'inline-radio', options: ['inbox', 'zen'], description: 'The inbox, or Zen (`?zen=1`)' },
    track: { control: 'text', description: '`?track=`: one track\'s review' },
    open: { control: 'text', description: '`?open=`: the lines unfolded (a top-level track id, or all)' },
    share: { control: 'boolean', description: 'Story only: the bundle as a share sees it (no answer capability)' },
  },
  args: { mode: 'inbox', track: '', open: '', share: false },
  render,
};

/** The first screen: one line per top-level track, nothing unfolded; each line names its tree's waiting tracks. */
export const Inbox = {
  play: async ({ canvasElement }) => {
    const VT = window.VT;
    const lines = boxes(canvasElement, '[data-testid="vt-review-top-line"]');
    await expect(lines.length).toBe(1);   // the fixture's one tree holds every waiting track
    // the line opens its top-level track's page, the page every track has (PEP 0011 §14)
    await expect(lines[0].querySelector('.rpname').getAttribute('href')).toBe('#/track/fixture-robotics');
    await expect(boxes(canvasElement, '[data-testid="vt-review-row"]').length).toBe(0);
    const chips = boxes(canvasElement, '[data-testid="vt-review-chip"]').map((c) => c.dataset.trackId).sort();
    await expect(chips).toEqual(VT.doc.tracks.filter((t) => t.answer.waiting.count > 0).map((t) => t.id).sort());
    // one line: its chips sit on the line's own row
    const line = lines[0].getBoundingClientRect();
    for (const c of boxes(canvasElement, '[data-testid="vt-review-chip"]')) await expect(c.getBoundingClientRect().bottom).toBeLessThanOrEqual(line.bottom + 0.5);
    await expect(visible(canvasElement.querySelector('[data-testid="vt-review-start"]'))).toBe(true);
  },
};
/** Unfolded: one row per waiting decision in triage order (the groups vt state gave), the defaulted one folded away. */
export const Unfolded = {
  args: { open: 'all' },
  play: async ({ canvasElement }) => {
    const rows = boxes(canvasElement, '[data-testid="vt-review-row"]');
    const want = needsOf().filter((n) => WAITING.includes(n.group));
    await expect(rows.length).toBe(want.length);
    const groups = rows.map((r) => r.dataset.group);
    await expect(groups).toEqual(groups.slice().sort((a, b) => RANK[a] - RANK[b]));
    // the optional line holds the defaulted need, folded: its row has no box until it is opened
    const opt = canvasElement.querySelector('[data-testid="vt-review-optional"]');
    await expect(opt.querySelector('summary').textContent).toMatch(/^1 defaulting without you/);
    await expect(boxes(opt, '[data-testid="vt-review-row"]').length).toBe(0);
    // rows lie on top of one another, never side by side
    for (let i = 1; i < rows.length; i++) await expect(rows[i].getBoundingClientRect().top).toBeGreaterThanOrEqual(rows[i - 1].getBoundingClientRect().bottom - 0.5);
  },
};
/** Zen: one decision, its ask leading, its options with the recommended one first; S steps to the next. */
export const Zen = {
  args: { mode: 'zen' },
  play: async ({ canvasElement }) => {
    const card = await until(() => canvasElement.querySelector('[data-testid="vt-review-item"]'), 'the Zen card');
    const zen = canvasElement.querySelector('[data-testid="vt-review-zen"]');
    await expect(+zen.dataset.of).toBe(needsOf().filter((n) => WAITING.includes(n.group) || n.group === 'defaulted').length);
    await expect(card.dataset.group).toBe('blocking');
    // the ask leads: it is the card's first text block, above the question
    const ask = card.querySelector('[data-testid="vt-review-ask"]').getBoundingClientRect();
    const q = card.querySelector('[data-testid="vt-review-question"]').getBoundingClientRect();
    await expect(ask.bottom).toBeLessThanOrEqual(q.top);
    // Recommended first, answerable here (the owner bundle grants answer)
    const opts = boxes(card, '.zopt');
    await expect(opts[0].textContent).toMatch(/\(Recommended\)/);
    await expect(boxes(card, '[data-testid="vt-review-answer"], [data-testid="vt-review-answer-other"]').length).toBeGreaterThan(1);
    await userEvent.keyboard('s');
    await until(() => canvasElement.querySelector('[data-testid="vt-review-zen"]').dataset.at === '1', 'the next decision');
  },
};
/** Start review from the inbox opens Zen at the first decision. */
export const StartReview = {
  name: 'Inbox → Start review',
  play: async ({ canvasElement }) => {
    canvasElement.querySelector('[data-testid="vt-review-start"]').click();
    const zen = await until(() => canvasElement.querySelector('[data-testid="vt-review-zen"]'), 'Zen');
    await expect(zen.dataset.at).toBe('0');
  },
};
/** Per-track review is the same view with ?track=: only that track's decisions, its line unfolded. */
export const OneTrack = {
  name: 'One track (?track=)',
  args: { track: 't-needs' },
  play: async ({ canvasElement }) => {
    const rows = boxes(canvasElement, '[data-testid="vt-review-row"]');
    await expect(rows.length).toBe(needsOf('t-needs').filter((n) => WAITING.includes(n.group)).length);
    await expect(canvasElement.querySelector('[data-testid="vt-review-top"]').dataset.open).toBe('true');
  },
};
/** A share's viewer (online, an export): the same Zen, read-only: no answer control has a box. */
export const ReadOnly = {
  name: 'Read-only (a share)',
  args: { mode: 'zen', share: true },
  play: async ({ canvasElement }) => {
    const card = await until(() => canvasElement.querySelector('[data-testid="vt-review-item"]'), 'the Zen card');
    await expect(boxes(card, '[data-testid="vt-review-answer"], [data-testid="vt-review-answer-other"], [data-testid="vt-review-dismiss"]').length).toBe(0);
    await expect(boxes(card, '.zopt').length).toBeGreaterThan(0);   // the options still read
    await expect(canvasElement.textContent).toMatch(/Read-only/);
  },
};
export const Phone = { name: 'Phone · 390', ...PHONE, args: { mode: 'zen' },
  play: async () => { await expect(document.documentElement.scrollWidth).toBeLessThanOrEqual(document.documentElement.clientWidth); } };
