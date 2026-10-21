// review.js#VT.ui.reviewItem({ need, track, trackTitle, project, position, answer, openLinks, refUrl }): one decision as
// Zen shows it (docs/VIEWS.md, "Review": the one-line ask leads, the full question opens below it; Oct 6: media first,
// "(Recommended)" first). `need` is a track file's need (vt-state-track/1 needs[]), in the group vt state gave it.
import { expect } from 'storybook/test';
import { PART, frame, until } from '../_shared/parts.js';
import { PHONE } from '../_shared/layers.js';

const GROUPS = ['blocking', 'no_default', 'waiting', 'defaulted'];
const NEED = {
  target: 'need:t-needs/n-ruler', source: 'producer', ask: 'Which ruler decides the wave: the held-out set or the replay?',
  question_md: 'The last three audits flagged the held-out set as easier than the replay stream.', group: 'blocking',
  created: '2026-10-09T06:00:00-07:00', recommendation_md: 'The replay: harder, and closer to the pilot.',
  options: [{ id: 'held', label: 'Held-out set' }, { id: 'replay', label: 'Replay', recommended: true }],
  default: { text: 'Keeps the held-out set and runs the next wave tonight', applies_when: 'after wave 4' }, media: [], answer: null,
};

export default {
  title: 'Patterns/Review item',
  tags: ['autodocs'],
  parameters: { ...PART, docs: { description: { component: 'One decision a loop or a session waits on, as Zen shows it: the group (blocking now, no default, waiting, defaulting), which track asks and how long ago, the one-line ask leading, media first, the full question, the recommendation, '
    + 'the numbered options with the recommended one first, and what happens if you stay silent. Answer controls only where the bundle grants `answer` (`props.answer`); "Copy as Markdown" always works. `VT.ui.reviewItem(props)`.' } } },
  argTypes: {
    need: { control: 'object', description: '`props.need`: a track file need {target, source, ask, question_md, group, created, recommendation_md, options[{id, label, recommended}], default{text, applies_when, applies_at}|null, media[] (bundle refs), answer, session_ended}', table: { type: { summary: `{ group: ${GROUPS.join(' | ')} }` } } },
    canAnswer: { control: 'boolean', description: 'Story only: `props.answer` given (the bundle grants answer) or null (a share)' },
    position: { control: 'object', description: '`props.position`: {i, n} in the Zen run' },
  },
  args: { need: NEED, canAnswer: true, position: { i: 2, n: 5 } },
  render: ({ need, canAnswer, position }) => frame(window.VT.ui.reviewItem({ need, track: 't-needs', trackTitle: 'Needs fixture', project: { id: 'fixture-robotics', title: 'Fixture Robotics' },
    position, answer: canAnswer && need.source === 'producer' ? { kind: 'need', need: String(need.target).split('/').pop() } : null, refUrl: (ref) => ref }), { area: 'review', width: 760 }),
};

const card = (root) => root.querySelector('[data-testid="vt-review-item"]');
export const Default = {
  play: async ({ canvasElement }) => {
    const it = card(canvasElement);
    await expect(it.dataset.group).toBe('blocking');
    // the ask leads; the question opens below it
    const ask = it.querySelector('[data-testid="vt-review-ask"]').getBoundingClientRect(), q = it.querySelector('[data-testid="vt-review-question"]').getBoundingClientRect();
    await expect(ask.bottom).toBeLessThanOrEqual(q.top);
    // the recommended option first, numbered 1, though the loop wrote it second
    const opts = [...it.querySelectorAll('.zopt')];
    await expect(opts[0].textContent).toMatch(/^1Replay \(Recommended\)/);
    await expect(opts[0].dataset.choice).toBe('recommended');
    await expect(it.textContent).toMatch(/If you stay silent: Keeps the held-out set .* \(after wave 4\)/);
    // the progress bar is the run position: 2 of 5 fills 40 %
    const bar = it.querySelector('[data-testid="vt-review-progress"]');
    await expect(bar.firstElementChild.getBoundingClientRect().width / bar.getBoundingClientRect().width).toBeCloseTo(0.4, 1);
    // the copied Markdown names the track and the recommended answer
    await expect(it.querySelector('[data-act="copy"]').dataset.text).toMatch(/^\*\*Needs fixture · Which ruler/);
    await expect(it.querySelector('[data-act="copy"]').dataset.text).toMatch(/My answer: Replay/);
  },
};
/** Asked with no recorded time and no default: both said in words, never "0 min" or a silent default. */
export const NotMeasured = {
  name: 'Not measured (no age, no default)',
  args: { need: Object.assign({}, NEED, { group: 'no_default', created: null, default: null, options: [] }) },
  play: async ({ canvasElement }) => {
    await expect(canvasElement.textContent).toMatch(/age unknown/);
    await expect(canvasElement.textContent).toMatch(/no default: nothing moves until someone answers/);
  },
};
/** Media first: an image the need names sits above the full question. */
export const WithMedia = {
  name: 'With media',
  args: { need: Object.assign({}, NEED, { media: ['data:image/svg+xml;utf8,<svg xmlns=%22http://www.w3.org/2000/svg%22 width=%22320%22 height=%22120%22><rect width=%22320%22 height=%22120%22 fill=%22%23888%22/></svg>#.svg'] }) },
  play: async ({ canvasElement }) => {
    await until(() => { const i = canvasElement.querySelector('[data-testid="vt-review-media"] img'); return i && i.complete && i.naturalWidth > 0; }, 'the image');
    const media = canvasElement.querySelector('[data-testid="vt-review-media"]').getBoundingClientRect(), q = canvasElement.querySelector('[data-testid="vt-review-question"]').getBoundingClientRect();
    await expect(media.height).toBeGreaterThan(50);
    await expect(media.bottom).toBeLessThanOrEqual(q.top);
  },
};
/** Read-only (a share, an export): the options read, no answer control has a box. */
export const ReadOnly = {
  name: 'Read-only',
  args: { canAnswer: false },
  play: async ({ canvasElement }) => {
    await expect(canvasElement.querySelectorAll('[data-testid="vt-review-answer"], [data-testid="vt-review-answer-other"]').length).toBe(0);
    await expect(canvasElement.querySelectorAll('.zopt').length).toBe(2);
  },
};
/** A question a session asked and then ended: nobody can answer it there; Dismiss closes it (act/ack). */
export const SessionEnded = {
  name: 'A session ended',
  args: { need: Object.assign({}, NEED, { target: 'ask:claude-code:11111111-0000-4000-8000-000000000005#toolu_1', source: 'session', session_ended: true, group: 'waiting', options: [], default: null }) },
  render: ({ need, position }) => frame(window.VT.ui.reviewItem({ need, track: 't-openask', trackTitle: 'Open question fixture', position,
    answer: { kind: 'ask', sid: 'claude-code:11111111-0000-4000-8000-000000000005', ask: 'toolu_1' } }), { area: 'review', width: 760 }),
  play: async ({ canvasElement }) => {
    const b = canvasElement.querySelector('[data-testid="vt-review-dismiss"]').getBoundingClientRect();
    await expect(b.width).toBeGreaterThan(0);
    await expect(canvasElement.textContent).toMatch(/asked by a session that has ended/);
  },
};
export const Defaulting = { args: { need: Object.assign({}, NEED, { group: 'defaulted' }) } };
export const LongText = {
  name: 'Long text',
  args: { need: Object.assign({}, NEED, { ask: 'The grasp loop asks which of two rulers decides the wave: the 200-object held-out set it was tuned on, or the day replay that the pilot will actually see, which is harder by about four points', default: { text: 'If nobody answers by tonight the loop keeps the held-out set as the ruler, runs the next wave on the night budget, and files an audit request against the result in the morning so that the choice is reviewed after the fact rather than never.' } }) },
  play: async () => { await expect(document.documentElement.scrollWidth).toBeLessThanOrEqual(document.documentElement.clientWidth); },
};
export const Phone = { name: 'Phone · 390', ...PHONE };
