// track.js#VT.ui.timeline({ events }): the read-only timeline, newest first, grouped by day.
import { expect } from 'storybook/test';
import { PART, frame, fixtureTrack, chip } from '../_shared/parts.js';
import { PHONE } from '../_shared/layers.js';

const KINDS = ['action', 'session', 'error', 'iteration', 'loop', 'need', 'audit'];
const EVENTS = [
  { ts: '2026-10-09T10:30:00-07:00', kind: 'audit', title: 'Audit · 2026-10-08-claim-r2.md', detail: 'Sound With Fixes', source: 'audits/2026-10-08-claim-r2.md' },
  { ts: '2026-10-09T09:12:00-07:00', kind: 'iteration', title: 'Wave W2 closed', detail: '8 rungs green', source: 'loop/waves.json' },
  { ts: '2026-10-09T08:40:00-07:00', kind: 'error', title: 'Rate limit', detail: 'resets 5:20pm', source: 'transcripts/abc.jsonl' },
  { ts: '2026-10-08T17:02:00-07:00', kind: 'need', title: 'Pick a ruler for the grasp score', detail: 'default: keep the old one', source: 'needs/grasp.json' },
  { ts: '2026-10-08T15:20:00-07:00', kind: 'session', title: 'Session started', detail: 'claude-opus-5-5 · main', source: 'transcripts/abc.jsonl' },
  { ts: '2026-10-08', date_only: true, kind: 'loop', title: 'Roadmap rewritten', detail: null, source: 'loop/roadmap.json' },
];

export default {
  title: 'Patterns/Timeline',
  tags: ['autodocs'],
  parameters: { ...PART, docs: { description: { component: 'Everything that happened on a track, newest first, under a day heading: time, kind and what happened. '
    + 'Read-only, derived from transcripts, the loop\'s files, needs documents and audits; hover an event for its source file. A source that records only a date says "day" instead of inventing a time. '
    + '`VT.ui.timeline({ events })`, events from `trackDoc.timeline[]` in any order.' } } },
  argTypes: {
    events: { control: 'object', description: '`props.events` (trackDoc.timeline[]): { ts, kind, title, detail?, source?, date_only? }', table: { type: { summary: `{ kind: ${KINDS.join(' | ')} }[]` } } },
  },
  args: { events: EVENTS },
  render: ({ events }) => frame(window.VT.ui.timeline({ events })),
};

export const Default = {
  play: async ({ canvasElement }) => {
    const evs = [...canvasElement.querySelectorAll('[data-testid="vt-timeline-event"]')];
    await expect(evs.length).toBe(EVENTS.length);
    // newest first, whatever order the props came in
    await expect(evs[0].dataset.kind).toBe('audit');
    // a source with a date only says "day", never an invented time
    await expect(evs[evs.length - 1].querySelector('.pg-et').textContent).toBe('day');
  },
};
/** No events: the empty state says so (it is not a zero). */
export const NotMeasured = {
  name: 'Not measured (no events)',
  args: { events: [] },
  play: async ({ canvasElement }) => {
    await expect(canvasElement.textContent).toMatch(/No events recorded for this track/);
  },
};
/** Only old events: the last thing on this track was two days before the fixture's clock. */
export const Stale = { args: { events: EVENTS.slice(3) } };
export const LongText = {
  name: 'Long text',
  args: { events: [{ ts: '2026-10-09T10:30:00-07:00', kind: 'need', title: 'The grasp loop asks which of two rulers decides the wave: the 200-object held-out set or the hospital day replay', detail: 'If you say nothing it keeps the held-out set, which the last three audits flagged as easier than the hospital stream by about four points', source: 'needs/grasp.json' }].concat(EVENTS) },
};
export const Phone = { name: 'Phone · 390', ...PHONE };
/** Given oldest first: the part sorts. */
export const AnyOrder = {
  name: 'Given oldest first',
  args: { events: EVENTS.slice().reverse() },
  play: async ({ canvasElement }) => { await expect(canvasElement.querySelector('[data-testid="vt-timeline-event"]').dataset.kind).toBe('audit'); },
};
/** The fixture's own timeline: the richest track's. The committed golden bundle carries none (fixtures/README.md: the
 *  timeline is not pinned), so on it the part says so; a real bundle shows its events. */
export const FromFixture = {
  name: 'From the fixture',
  argTypes: { events: { table: { disable: true } } },
  render: (args, ctx) => {
    const x = fixtureTrack(ctx, (d) => (d.timeline || []).length > 0) || fixtureTrack(ctx);
    return chip(frame(window.VT.ui.timeline({ events: x.doc.timeline })), `${x.set.label} · ${x.track.title}`);
  },
  play: async ({ canvasElement }) => {
    const events = canvasElement.querySelectorAll('[data-testid="vt-timeline-event"]').length;
    // either the bundle's events, or the empty state in words: never an empty box
    if (!events) await expect(canvasElement.textContent).toMatch(/No events recorded for this track/);
    else await expect(events).toBeGreaterThan(0);
  },
};
