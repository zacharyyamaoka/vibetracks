// review.js#VT.ui.reviewItem({ item, track, trackTitle, channel, project }): one decision a loop is waiting on, as Review
// lists it. item: one needs.tracks[].items[] (GET ../needs).
import { expect } from 'storybook/test';
import { PART, frame } from '../_shared/parts.js';
import { PHONE } from '../_shared/layers.js';

const GROUPS = ['blocking', 'no_default', 'waiting', 'defaulting'];
const ITEM = {
  id: 'grasp-q7', local_id: 'Q7', group: 'blocking', title: 'Which ruler decides the wave: the held-out set or the hospital replay?',
  ask: 'The last three audits flagged the held-out set as easier than the hospital stream.',
  options: [{ label: 'Hospital replay', recommended: true, detail_md: 'harder, closer to the pilot' }, { label: 'Held-out set' }],
  default: { text_md: 'Keeps the held-out set and runs the next wave tonight.' },
  blocks: [{ id: 'W5', label: 'wave W5' }],
  created: { ts: '2026-10-09T06:00:00-07:00' },
};

export default {
  title: 'Patterns/Review item',
  tags: ['autodocs'],
  parameters: { ...PART, docs: { description: { component: 'A decision a loop is waiting on: how urgent (blocking now, waiting with no default, waiting, defaulting without you), which track asks, '
    + 'how long ago, the recommendation and what happens if you stay silent. Nothing is sent from the page: "Copy as Markdown" puts the answer on the clipboard for the loop\'s own channel. '
    + '`VT.ui.reviewItem({ item, track, trackTitle, channel, project })`.' } } },
  argTypes: {
    item: { control: 'object', description: '`props.item`: one `needs.tracks[].items[]`: { id, local_id, group, title, ask, options[{ label, recommended, detail_md }], default{ text_md }, blocks[], created{ ts } }', table: { type: { summary: `{ group: ${GROUPS.join(' | ')} }` } } },
    channel: { control: 'inline-radio', options: ['chat_paste', 'note_paste', 'none'], description: '`props.channel` (answer_channel.kind): where the copied answer goes' },
    track: { control: 'text', description: '`props.track`: the asking track\'s id (its page is one click away)' },
    trackTitle: { control: 'text', description: '`props.trackTitle`: its title (the id when empty)' },
  },
  args: { item: ITEM, channel: 'chat_paste', track: 't-claim', trackTitle: 'Claim fixture' },
  render: ({ item, channel, track, trackTitle }) => frame(window.VT.ui.reviewItem({ item, track, trackTitle, channel, project: { id: 'fixture-robotics' } }), { area: 'review' }),
};

export const Default = {
  play: async ({ canvasElement }) => {
    const it = canvasElement.querySelector('[data-testid="vt-review-item"]');
    await expect(it.dataset.group).toBe('blocking');
    await expect(it.textContent).toMatch(/Recommended:/);
    await expect(it.textContent).toMatch(/If you stay silent:/);
    // the copied Markdown names the track and the recommended answer
    await expect(it.querySelector('[data-act="copy"]').dataset.text).toMatch(/^\*\*Claim fixture · Q7: /);
    await expect(it.querySelector('[data-act="copy"]').dataset.text).toMatch(/My answer: Hospital replay/);
    await expect(it.querySelector('a.rtrack').getAttribute('href')).toBe('#/track/t-claim');
  },
};
/** Asked with no recorded time and no default: both said in words. */
export const NotMeasured = {
  name: 'Not measured (no age, no default)',
  args: { item: Object.assign({}, ITEM, { group: 'no_default', created: null, default: null, options: [] }) },
  play: async ({ canvasElement }) => {
    await expect(canvasElement.textContent).toMatch(/age unknown/);
    await expect(canvasElement.textContent).toMatch(/no default recorded/);
  },
};
/** Asked eight days ago and still open. */
export const Stale = { args: { item: Object.assign({}, ITEM, { group: 'waiting', created: { ts: '2026-10-01T09:00:00-07:00' } }) } };
export const Defaulting = { args: { item: Object.assign({}, ITEM, { group: 'defaulting' }) } };
export const LongText = {
  name: 'Long text',
  args: { item: Object.assign({}, ITEM, { title: 'The grasp loop asks which of two rulers decides the wave: the 200-object held-out set it was tuned on, or the hospital day replay that the pilot will actually see, which is harder by about four points', default: { text_md: 'If nobody answers by tonight the loop keeps the held-out set as the ruler, runs wave W5 on the night GPU budget, and files an audit request against the result in the morning so that the choice is reviewed after the fact rather than never.' } }) },
};
export const Phone = { name: 'Phone · 390', ...PHONE };
