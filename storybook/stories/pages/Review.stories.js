// review.js: the Review page over GET ../needs. One decision alone is Patterns › Review item.
import { expect } from 'storybook/test';
import { page, derive, until, HOME } from '../_shared/page.js';
import { PAGE, PHONE } from '../_shared/layers.js';

/** A needs document in its real shape, for a set that has none (the synthetic set): two decisions on the first track. */
function syntheticNeeds(set) {
  const t = set.doc.projects[0].tracks[0];
  const item = (id, group, title, def) => ({ id, local_id: id.toUpperCase(), group, title, options: [{ label: 'Yes', recommended: true }, { label: 'No' }], default: { text_md: def }, created: { ts: set.doc.generated_at } });
  return { tracks: [{ track: t.id, track_title: t.title, answer_channel: { kind: 'chat_paste' }, items: [
    item('q1', 'blocking', 'Run the next wave on the night GPU budget?', 'Waits; nothing runs tonight.'),
    item('q2', 'defaulting', 'Keep the held-out set as the ruler?', 'Keeps it and notes the choice in the audit request.'),
  ] }] };
}
const render = ({ needs }, ctx) => page(ctx, (set) => ({ route: { name: 'review' }, set: needs === 'fixture' ? set : derive(set, { 'needs.json': needs === 'none' ? null : syntheticNeeds(set) }, `needs: ${needs}`) }));

export default {
  title: 'Pages/Review',
  tags: ['autodocs'],
  parameters: { ...PAGE.parameters, ...HOME, docs: { ...HOME.docs, description: { component: 'Every open decision the loops hold, grouped by project, in triage order: blocking now, waiting with no default, waiting, defaulting without you. '
    + 'A placeholder pending the review proposals; nothing is sent from it, each decision copies as Markdown for the loop\'s own answer channel.' } } },
  argTypes: {
    needs: { control: 'inline-radio', options: ['fixture', 'synthetic', 'none'], description: 'GET ../needs: the fixture set\'s own document, two synthetic decisions, or none (the error banner)' },
  },
  args: { needs: 'fixture' },
  render,
};

export const Review = {
  play: async ({ canvasElement }) => {
    await until(() => canvasElement.querySelector('[data-testid="vt-review"]') && !/Reading the loops/.test(canvasElement.textContent), 'the needs document');
  },
};
export const WithDecisions = {
  name: 'With decisions (synthetic)',
  args: { needs: 'synthetic' },
  play: async ({ canvasElement }) => {
    await until(() => canvasElement.querySelectorAll('[data-testid="vt-review-item"]').length === 2, 'two decisions');
    // triage order: blocking before defaulting
    await expect([...canvasElement.querySelectorAll('[data-testid="vt-review-item"]')].map((i) => i.dataset.group)).toEqual(['blocking', 'defaulting']);
  },
};
export const Phone = { name: 'Phone · 390', ...PHONE, args: { needs: 'synthetic' } };
