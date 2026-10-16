// track.js#VT.ui.hardGates({ gates }): a track's hard gates, pass / fail / unknown, never averaged into the soft KPIs.
import { expect } from 'storybook/test';
import { PART, frame, part, gate, fixtureTrack, chip } from '../_shared/parts.js';
import { PHONE } from '../_shared/layers.js';

const GATES = [
  gate('gap', 'Sim-to-real gap', [2.0, 1.1, 0.7], { value: 0.8, kind: 'gate', label: '≤ 0.8' }, { pass: true, why: '0.7 ≤ 0.8' }),
  gate('faults', 'Controller faults per wave', [0, 1, 2], { value: 0, kind: 'gate', label: 'zero faults' }, { pass: false, why: '2 > 0' }),
  gate('regress', 'Regression suite', [null, null, null], { value: 1, kind: 'gate', label: 'all green' }, { pass: null, why: 'not measured yet' }),
];
const notMeasured = GATES.map((g) => gate(g.id, g.label, [null, null, null], g.target, { pass: null, why: 'not measured yet' }));
const stale = [GATES[0], gate('faults', 'Controller faults per wave', [0, 1, null, null, null], { value: 0, kind: 'gate', label: 'zero faults' }, { pass: null, why: 'last reading W1, three waves ago: treated as unknown' })];
const long = [gate('long', 'Every pick in the 200-object held-out set lands in the right bin, with the gripper never exceeding its rated current for more than one control cycle',
  [0.91, 0.94, 0.97], { value: 1, kind: 'gate', label: '100 % of 200 held-out objects, no over-current cycles' }, { pass: false, why: '194 of 200 picks landed; six went to the residue bin because the camera lost the object under the arm' })];

const rows = (root) => [...root.querySelectorAll('[data-testid="vt-gate"]')];

export default {
  title: 'Patterns/Hard gates',
  tags: ['autodocs'],
  parameters: { ...PART, docs: { description: { component: 'Each hard gate as a verdict the backend derived from the last reading: ✓ pass, ✗ fail, or ○ unknown (never a guess). '
    + 'The left column is the verdict, the middle the gate and its threshold, the right the reason and the reading it came from; the north star leads. '
    + 'One root element in every state (`data-testid="vt-gates"`). `VT.ui.hardGates({ gates })`, gates from `trackDoc.kpis.gates[]`.' } } },
  argTypes: {
    gates: { control: 'object', description: '`props.gates` (trackDoc.kpis.gates[]): a soft KPI plus `gate: { pass: true | false | null, why, value, of, iteration }`', table: { type: { summary: 'Gate[]' } } },
  },
  args: { gates: GATES },
  render: ({ gates }) => frame(window.VT.ui.hardGates({ gates })),
};

export const Default = {
  tags: ['proves:VT-041'],
  parameters: { proves: { 'VT-041': 'Hard gates read pass, fail and unknown, one row per gate' } },
  play: async ({ canvasElement, args }) => {
    await expect(rows(canvasElement).map((g) => g.dataset.pass)).toEqual(['true', 'false', 'unknown']);
    await expect(rows(canvasElement).length).toBe(args.gates.length);
    await expect(part(canvasElement).dataset.testid).toBe('vt-gates');
  },
};
export const NotMeasured = {
  name: 'Not measured',
  args: { gates: notMeasured },
  play: async ({ canvasElement }) => {
    for (const g of rows(canvasElement)) {
      await expect(g.dataset.pass).toBe('unknown');
      await expect(g.textContent).toMatch(/no measured value/);
    }
  },
};
/** No gate reported at all: one root, saying so. */
export const Empty = {
  name: 'Not measured (no gates)',
  args: { gates: [] },
  play: async ({ canvasElement }) => {
    await expect(part(canvasElement).dataset.testid).toBe('vt-gates');
    await expect(part(canvasElement).textContent).toBe('No hard gates reported.');
  },
};
/** The closest honest input to "stale": a gate whose last reading is three waves old, which the backend calls unknown. */
export const Stale = { args: { gates: stale } };
export const LongText = { name: 'Long text', args: { gates: long } };
export const Phone = { name: 'Phone · 390', ...PHONE };
/** The fixture's own gates (the toolbar's Data set): the richest track that reports any. */
export const FromFixture = {
  name: 'From the fixture',
  args: { gates: null },
  argTypes: { gates: { table: { disable: true } } },
  render: (args, ctx) => {
    const x = fixtureTrack(ctx, (d) => ((d.kpis || {}).gates || []).length > 0) || fixtureTrack(ctx);
    return chip(frame(window.VT.ui.hardGates({ gates: (x.doc.kpis || {}).gates })), `${x.set.label} · ${x.track.title}`);
  },
  play: async ({ canvasElement }) => {
    for (const g of rows(canvasElement)) await expect(['true', 'false', 'unknown']).toContain(g.dataset.pass);
  },
};
