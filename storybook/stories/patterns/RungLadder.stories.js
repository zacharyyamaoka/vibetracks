// track.js#VT.ui.rungLadder({ roadmap, error, status, rung }): the rung ladder from the roadmap projector, one row per
// axis, one square per rung, the frontier ringed. The page reads GET ../roadmap/doc?track= and passes the document in.
import { expect } from 'storybook/test';
import { PART, frame } from '../_shared/parts.js';
import { PHONE } from '../_shared/layers.js';

const rung = (axis, order, status, title, extra) => Object.assign({ id: `${axis[0].toUpperCase()}${order}`, axis, order, title, status, status_reason: `${status} per the projector's evidence` }, extra || {});
function roadmap({ axes, rungs, summary, warnings, title }) {
  const by = {};
  for (const r of rungs) by[r.status] = (by[r.status] || 0) + 1;
  const where = axes.map((a) => {
    const mine = rungs.filter((r) => r.axis === a.id && (r.status === 'green' || r.status === 'done'));
    const claimed = rungs.filter((r) => r.axis === a.id && r.status === 'claimed');
    const next = rungs.find((r) => r.axis === a.id && r.status !== 'green' && r.status !== 'done');
    return { axis: a.id, here: mine.length ? mine[mine.length - 1].id : null, here_claimed: claimed.length ? claimed[claimed.length - 1].id : null, next: next ? next.id : null };
  });
  return { title: title || 'Roadmap (synthetic)', axes, rungs, where, summary, counts: { by_status: by }, warnings: warnings || [],
    as_of: { branch: 'main', head: '0123456789abcdef' }, generated_at: '2026-10-09T09:00:00-07:00' };
}
const AXES = [{ id: 'perception', title: 'Perception', order: 1 }, { id: 'grasp', title: 'Grasp', order: 2 }, { id: 'line', title: 'Line integration', order: 3 }];
const DEFAULT = roadmap({
  axes: AXES,
  rungs: [
    rung('perception', 1, 'green', 'Segment one object class'), rung('perception', 2, 'green', 'Segment the five streams'), rung('perception', 3, 'claimed', 'Hold 95 % under glare'),
    rung('perception', 4, 'missing', 'Night shift lighting', { frontier: true }),
    rung('grasp', 1, 'done', 'Suction on flat cardboard'), rung('grasp', 2, 'partial', 'Bottles in clutter', { frontier: true }), rung('grasp', 3, 'missing', 'Film plastics'),
    rung('line', 1, 'missing', 'Belt at 0.3 m/s'), rung('line', 2, 'missing', 'Two arms on one belt'),
  ],
  summary: { frontier: ['P4', 'G2'], milestone: { title: 'Hospital pilot', due: '2026-12-01', state: 'on plan' }, wave: 4, phase: 'proof', blockers: [] },
});
const STALE = roadmap({
  axes: AXES.slice(0, 2),
  rungs: [rung('perception', 1, 'green', 'Segment one object class'), rung('perception', 2, 'stale', 'Segment the five streams'), rung('perception', 3, 'stale', 'Hold 95 % under glare'),
    rung('grasp', 1, 'stale', 'Suction on flat cardboard'), rung('grasp', 2, 'missing', 'Bottles in clutter', { frontier: true })],
  summary: { frontier: ['G2'], milestone: null, wave: 2, phase: 'proof', blockers: ['camera rig moved: perception evidence predates it'] },
  warnings: ['3 rungs are stale: their evidence predates the last change to the ruler'],
});
const LONG = roadmap({
  title: 'A roadmap whose axes and rungs were named by someone who likes full sentences',
  axes: [{ id: 'long', title: 'Picking every object class the hospital waste stream contains, including soft plastics and sharps containers', order: 1 }],
  rungs: Array.from({ length: 24 }, (_, i) => rung('long', i + 1, i < 9 ? 'green' : i < 12 ? 'claimed' : i === 12 ? 'partial' : 'missing', `Rung ${i + 1} with a long title`, i === 12 ? { frontier: true } : {})),
  summary: { frontier: ['L13'], milestone: { title: 'The first full week on the hospital line without a person standing beside the robot', due: '2027-03-15', state: 'at risk' }, wave: 11, phase: 'scale-up',
    blockers: ['the sharps container supplier changed their lid colour', 'night shift lighting is not yet measured'] },
});

const render = ({ roadmap, error, status, rung }) => frame(window.VT.ui.rungLadder({ roadmap, error: error || null, status, rung }));

export default {
  title: 'Patterns/Rung ladder',
  tags: ['autodocs'],
  parameters: { ...PART, docs: { description: { component: 'Where a track stands on its roadmap: per axis, a square per rung coloured by its proven status, the frontier ringed, '
    + 'and what is proven, claimed and next. Below: the legend with counts, the milestone, phase and blockers. Claimed is never shown as proven. '
    + '`VT.ui.rungLadder({ roadmap, error, status, rung })`: the page reads the projector\'s document (`GET ../roadmap/doc?track=`) and passes it; a track without one says so.' } } },
  argTypes: {
    roadmap: { control: 'object', description: '`props.roadmap`: the projector\'s document { axes[], rungs[{ id, axis, order, title, status, frontier }], where[], summary{ frontier, milestone, wave, phase, blockers }, counts{ by_status }, warnings[] }; null while it is read or when it could not be', table: { type: { summary: 'RoadmapDoc | null' } } },
    error: { control: 'text', description: '`props.error`: why the document could not be read (empty with no roadmap: still reading)' },
    status: { control: 'inline-radio', options: [200, 404, 500], description: '`props.status`: the read\'s HTTP status (404: this track has no projector)' },
    rung: { control: 'object', description: '`props.rung` (trackDoc.kpis.rung): the loop\'s own rung line, shown when the projector cannot be read' },
  },
  args: { roadmap: DEFAULT, error: '', status: 200, rung: null },
  render,
};

export const Default = {
  tags: ['proves:VT-041'],
  parameters: { proves: { 'VT-041': 'The rung ladder draws every rung, rings the frontier, and never draws a claimed rung as proven' } },
  play: async ({ canvasElement }) => {
    await expect(canvasElement.querySelectorAll('[data-testid="vt-rung"]').length).toBe(DEFAULT.rungs.length);
    // the frontier is ringed, and a claimed rung keeps its own colour (never drawn as proven)
    await expect(canvasElement.querySelectorAll('[data-testid="vt-rung"].front').length).toBe(2);
    await expect(canvasElement.querySelector('[data-rung-id="P3"]').dataset.status).toBe('claimed');
    const fill = (id) => getComputedStyle(canvasElement.querySelector(`[data-rung-id="${id}"]`)).backgroundColor;
    await expect(fill('P3')).not.toBe(fill('P1'));
  },
};
/** No projector for this track (a 404): the part says so instead of drawing an empty ladder, and shows the loop's own line. */
export const NotMeasured = {
  name: 'Not measured (no roadmap)',
  args: { roadmap: null, error: 'no roadmap projector for t-claim', status: 404, rung: { current: 'G2', next: 'G3', source: 'loop/rung.txt' } },
  play: async ({ canvasElement }) => {
    await expect(canvasElement.textContent).toMatch(/No roadmap projector for this track/);
    await expect(canvasElement.textContent).toMatch(/The loop's own rung line/);
    await expect(canvasElement.querySelector('[data-testid="vt-rung"]')).toBeNull();
  },
};
/** Still reading: no document and no error yet. */
export const Reading = { args: { roadmap: null, error: '' }, play: async ({ canvasElement }) => { await expect(canvasElement.textContent).toBe('Reading the roadmap…'); } };
/** The read failed for another reason: said, with the reason. */
export const ReadFailed = { name: 'Read failed', args: { roadmap: null, error: 'HTTP 500', status: 500 }, play: async ({ canvasElement }) => { await expect(canvasElement.textContent).toMatch(/could not be read \(HTTP 500\)/); } };
export const Stale = { args: { roadmap: STALE } };
export const LongText = { name: 'Long text', args: { roadmap: LONG } };
export const Phone = { name: 'Phone · 390', ...PHONE };
