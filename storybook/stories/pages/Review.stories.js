// review.js: the Review page over the needs in the bundle's track files (vt-state-track/1 needs[], each in the group
// vt state gave it). One decision alone is Patterns › Review item.
import { expect } from 'storybook/test';
import { page, derive, until, HOME } from '../_shared/page.js';
import { PAGE, PHONE } from '../_shared/layers.js';

/** Every track file of the set with its needs replaced: two decisions on the first track for 'synthetic', none at all
 *  for 'none'. The needs are in the track file's own shape (target, source, ask, group, options, default …). */
function withNeeds(set, which) {
  const first = set.doc.tracks[0].id;
  const need = (id, group, ask, def) => ({ target: `need:${first}/${id}`, source: 'producer', ask, question_md: null, group, created: set.bundle.generated_at,
    recommendation_md: null, options: [{ id: 'yes', label: 'Yes', recommended: true }, { id: 'no', label: 'No' }], default: { text: def }, media: [], answer: null });
  const files = {};
  for (const t of set.doc.tracks) {
    const file = set.get(`tracks/${t.id}.json`);
    if (!file) continue;
    files[`tracks/${t.id}.json`] = Object.assign({}, file, { needs: which === 'synthetic' && t.id === first ? [
      need('q1', 'blocking', 'Run the next wave on the night GPU budget?', 'Waits; nothing runs tonight.'),
      need('q2', 'defaulted', 'Keep the held-out set as the ruler?', 'Keeps it and notes the choice in the audit request.'),
    ] : [] });
  }
  return derive(set, files, `needs: ${which}`);
}
const render = ({ needs }, ctx) => page(ctx, (set) => ({ route: { name: 'review' }, set: needs === 'fixture' ? set : withNeeds(set, needs) }));

export default {
  title: 'Pages/Review',
  tags: ['autodocs'],
  parameters: { ...PAGE.parameters, ...HOME, docs: { ...HOME.docs, description: { component: 'Every open decision the loops hold, grouped by project, in triage order: blocking now, waiting with no default, waiting, defaulting without you. '
    + 'A placeholder pending the review proposals; nothing is sent from it, each decision copies as Markdown for the loop\'s own answer channel.' } } },
  argTypes: {
    needs: { control: 'inline-radio', options: ['fixture', 'synthetic', 'none'], description: 'The track files\' needs: the fixture bundle\'s own, two synthetic decisions, or none (nothing waits on you)' },
  },
  args: { needs: 'fixture' },
  render,
};

export const Review = {
  play: async ({ canvasElement }) => {
    await until(() => canvasElement.querySelector('[data-testid="vt-review"]') && !/Reading the tracks/.test(canvasElement.textContent), 'the track files');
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
