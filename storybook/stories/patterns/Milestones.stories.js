// track.js#VT.ui.milestones({ milestones }): the loop's own milestone ladder, as its adapter read the loop's file
// (grasping: roadmap_v4.json, grasp-roadmap/1): each milestone's rungs, its current rung, today's value against its bar,
// the decisions the loop holds and what is next in its queues. Rendered as written: no verdict is computed here.
import { expect } from 'storybook/test';
import { PART, frame } from '../_shared/parts.js';
import { PHONE } from '../_shared/layers.js';

const rung = (id, title, status) => ({ id, title, status });
function milestone(id, title, status, rungs, extra) {
  const current = rungs.find((r) => r.status !== 'green' && r.status !== 'done') || null;
  return Object.assign({ id, title, status, rungs, rung: current, today: { display: null, label: '' }, bar: null, blocked_by: [] }, extra || {});
}
const MILESTONES = {
  items: [
    milestone('PICK-T1', 'Pick from a bin of 5 to 20 objects', 'claimed', [rung('T1.a', 'Single-object baseline', 'green'), rung('T1.b', 'Clutter, seen objects', 'claimed'), rung('T1.c', 'Clutter, novel objects', 'missing')],
      { today: { display: '0.62 success (sealed hold-out)', label: 'recorded Oct 8, not yet re-proved', comparable_to_published: true },
        bar: { rung: 'T1.c', title: 'Clutter, novel objects', metric: 'success ≥ 0.7, Wilson lower bound', done_when: ['success ≥ 0.7 on the sealed novel set', 'two seeds agree within 3 points'], comparison: 'published' } }),
    milestone('PICK-T2', 'Deformables: cloth, bags, cable', 'missing', [rung('T2.a', 'Cloth on a table', 'partial'), rung('T2.b', 'Bags', 'missing')],
      { blocked_by: ['needs_you:Q3 dataset licence'], bar: { rung: 'T2.b', title: 'Bags', metric: 'success ≥ 0.5' } }),
    milestone('PICK-T0', 'Single objects on a table', 'green', [rung('T0.a', 'Boxes', 'green'), rung('T0.b', 'Cylinders', 'green')], { today: { display: '0.97 success', label: 'measured Oct 9' } }),
  ],
  needs_you: [{ id: 'Q3', q: 'Licence the deformables set for training, or record our own?', default: 'record our own, 2 weeks slower' }],
  needs_you_total: 3, needs_you_source: '/home/fix/loop/needs/triage.json',
  model_queue: [{ id: 'Q1', title: 'A diffusion sampler on T2', status: 'queued', unlocks: ['T2.a'] }],
  env_queue: [{ id: 'E1', title: 'Bags env with 12 bag types', status: 'needs_download', unlocks: ['T2.b'] }],
  source: '/home/fix/loop/roadmap_v4.json', as_of: { note: 'values as the loop recorded them' },
};
const NOT_MEASURED = { ...MILESTONES, items: MILESTONES.items.map((m) => Object.assign({}, m, { today: { display: null, label: '' }, bar: null })) };
const STALE = { ...MILESTONES, items: [Object.assign({}, MILESTONES.items[0], { today: { display: '0.48 success', label: 'recorded Sep 21, not re-proved since the ruler changed' } })], as_of: { note: 'the file was last written 23 days ago' } };
const LONG = { ...MILESTONES, items: [Object.assign({}, MILESTONES.items[0], { title: 'Pick every object class the hospital waste stream holds, including soft plastics, sharps containers and the trays that come back from the cafeteria at lunch', blocked_by: ['rig:T17 arm mechanical support', 'rig:T15 homing datum', 'rig:T2 controller flash', 'rig:T14 hard stops'] })] };

export default {
  title: 'Patterns/Milestones',
  tags: ['autodocs'],
  parameters: { ...PART, docs: { description: { component: 'The loop\'s own milestone ladder: each milestone\'s rungs (the current one ringed), today\'s value with the label it came with, the bar it must clear, '
    + 'what blocks it; then the decisions the loop holds (with what happens if you say nothing) and what is next in its model and environment queues. '
    + 'Nothing is drawn when the loop has no milestone file. `VT.ui.milestones({ milestones })`, from `trackDoc.milestones`.' } } },
  argTypes: {
    milestones: { control: 'object', description: '`props.milestones` (trackDoc.milestones): { items[{ id, title, status, rung, rungs[], today{ display, label }, bar{ rung, title, metric, done_when[], comparison }, blocked_by[] }], needs_you[], needs_you_total, model_queue[], env_queue[], source, as_of }; null: nothing drawn', table: { type: { summary: 'Milestones | null' } } },
  },
  args: { milestones: MILESTONES },
  render: ({ milestones }) => frame(window.VT.ui.milestones({ milestones }) || '<p class="faint" data-testid="sb-none">nothing rendered (no milestone file)</p>'),
};

export const Default = {
  play: async ({ canvasElement }) => {
    const rows = [...canvasElement.querySelectorAll('[data-testid="vt-milestone"]')];
    await expect(rows.map((r) => r.dataset.milestoneId)).toEqual(['PICK-T1', 'PICK-T2', 'PICK-T0']);
    // the current rung is ringed; a claimed milestone is never shown as proven
    await expect(rows[0].querySelectorAll('.pg-rung.front').length).toBe(1);
    await expect(rows[0].querySelector('.pg-gp').textContent).toBe('claimed, not proven');
    await expect(canvasElement.textContent).toMatch(/default if you say nothing: record our own/);
    await expect(canvasElement.textContent).toMatch(/2 more in the file/);
  },
};
export const NotMeasured = {
  name: 'Not measured',
  args: { milestones: NOT_MEASURED },
  play: async ({ canvasElement }) => {
    for (const r of canvasElement.querySelectorAll('[data-testid="vt-milestone"]')) await expect(r.querySelector('.pg-gw').textContent).toMatch(/no value yet/);
    await expect(canvasElement.textContent).toMatch(/no done rung named/);
  },
};
/** No milestone file: nothing at all (the page shows no heading for it). */
export const None = { name: 'None declared', args: { milestones: null }, play: async ({ canvasElement }) => { await expect(canvasElement.querySelector('[data-testid="sb-none"]')).not.toBeNull(); } };
export const Stale = { args: { milestones: STALE } };
export const LongText = { name: 'Long text', args: { milestones: LONG } };
export const Phone = { name: 'Phone · 390', ...PHONE };
