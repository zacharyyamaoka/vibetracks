// kpi-panel.js#VT.ui.kpiTile(kpi): one KPI as the KPI panel shows it: its number, what kind of number it is, its trend and
// its target. The story's args are the kpi object (of the panel's KPI document); the panel draws a grid of these.
import { expect } from 'storybook/test';
import { COMPONENT, PHONE } from '../_shared/layers.js';

const BASES = ['measured', 'modelled', 'known', 'none'];

/** The story's args, as the kpi object the panel reads (its KPI document's). */
function kpi(a) {
  const k = { id: 'story', label: a.label, unit: a.unit, better: a.better, basis: a.basis, value: a.value == null || a.value === '' ? null : Number(a.value), north_star: a.northStar };
  if (a.low != null && a.low !== '') k.low = Number(a.low);
  if (a.high != null && a.high !== '') k.high = Number(a.high);
  if (a.targetLabel || (a.target != null && a.target !== '')) k.target = { value: a.target == null || a.target === '' ? undefined : Number(a.target), label: a.targetLabel || undefined };
  if (Array.isArray(a.series) && a.series.length) k.series = a.series.map((value, i) => ({ date: `2027-${String(i + 1).padStart(2, '0')}-01`, value }));
  if (a.flags && a.flags.length) k.flags = a.flags;
  if (a.measuredInputs) k.inputs_measured = a.measuredInputs;
  if (a.record) k.record = a.record;
  if (a.note) k.note = a.note;
  return k;
}
function render(args) {
  const box = document.createElement('div');
  box.style.width = `${args.width}px`;
  box.style.maxWidth = '100%';
  box.innerHTML = window.VT.ui.kpiTile(kpi(args));
  return box;
}

export default {
  title: 'Components/KPI tile',
  tags: ['autodocs'],
  ...COMPONENT,
  parameters: {
    ...COMPONENT.parameters,
    stage: 'plain',
    docs: { description: { component: 'A KPI as the KPI panel shows it: the number, the kind of number it is (measured, modelled, known, or not measured yet), '
      + 'a trend when there are two readings or more, and the target. Truthful by construction: no value reads "not measured yet" plus what to record, never 0; '
      + 'a modelled number says so with its range, measured inputs and flags. `VT.ui.kpiTile(kpi)`.' } },
  },
  argTypes: {
    label: { control: 'text', description: '`kpi.label`' },
    unit: { control: 'select', options: ['%', 'USD', 'USD/month', 'USD/t', 't/week', 't/day', 'count', 'kg/person'], description: '`kpi.unit`: decides how the number is written ($18.5k, 96.2 %)' },
    better: { control: 'inline-radio', options: ['higher', 'lower'], description: '`kpi.better`: the direction printed under the target' },
    basis: { control: 'inline-radio', options: BASES, description: '`kpi.basis`: only "measured" is a measurement', table: { type: { summary: BASES.join(' | ') } } },
    value: { control: 'number', description: '`kpi.value`; empty (null) is "not measured yet"', table: { type: { summary: 'number | null' } } },
    low: { control: 'number', description: '`kpi.low` (modelled range)' },
    high: { control: 'number', description: '`kpi.high` (modelled range)' },
    target: { control: 'number', description: '`kpi.target.value`' },
    targetLabel: { control: 'text', description: '`kpi.target.label` (wins over the number)' },
    series: { control: 'object', description: '`kpi.series` values in date order; `null` is a reading not taken. Two or more readings draw a sparkline', table: { type: { summary: '(number | null)[]' } } },
    flags: { control: 'object', description: '`kpi.flags`: why a modelled number is not yet trusted', table: { type: { summary: 'string[]' } } },
    measuredInputs: { control: 'object', description: '`kpi.inputs_measured`: { n, of } inputs measured, for a modelled number' },
    record: { control: 'text', description: '`kpi.record`: what must be recorded to measure it (shown when unmeasured or modelled)' },
    note: { control: 'text', description: '`kpi.note`' },
    northStar: { control: 'boolean', description: '`kpi.north_star`: tags the tile and leads its group' },
    width: { control: { type: 'range', min: 180, max: 420, step: 4 }, description: 'Story only: the grid cell\'s width, px (the panel\'s cells are ≥ 208)' },
  },
  args: { label: 'Measured, with a trend', unit: '%', better: 'higher', basis: 'measured', value: 96.2, target: 95, targetLabel: '≥ 95%', series: [91.5, 93, null, 95.4, 95.9, 96.2], flags: [], record: '', note: '', northStar: false, width: 240 },
  render,
};

export const Default = {
  play: async ({ canvasElement }) => {
    const t = canvasElement.querySelector('[data-testid="vt-kpi-tile"]');
    await expect(t.dataset.basis).toBe('measured');
    await expect(t.querySelector('.kp-basis .measured')).not.toBeNull();
    // a reading not taken is a gap: the pen lifts once
    await expect((t.querySelector('svg.spark path').getAttribute('d').match(/M/g) || []).length).toBe(2);
  },
};
export const Modelled = {
  args: { label: 'Cost per tonne sorted', unit: 'USD/t', better: 'lower', basis: 'modelled', value: 41.2, low: 33, high: 58.5, target: null, targetLabel: '', series: [],
    measuredInputs: { n: 7, of: 12 }, flags: ['labour rate from one pilot week'], record: 'the cost ledger ÷ weigh-scale tonnes' },
  play: async ({ canvasElement }) => {
    const t = canvasElement.querySelector('[data-testid="vt-kpi-tile"]');
    await expect(t.querySelector('.range').textContent).toBe('range $33.00 / t to $58.50 / t');
    await expect(t.querySelector('.modelled').textContent).toMatch(/inputs measured 7\/12/);
  },
};
/** Known without an instrument: 0 t a week because no site is deployed, said so. */
export const Known = { args: { label: 'Tonnes diverted', unit: 't/week', basis: 'known', value: 0, target: null, targetLabel: '', series: [], note: 'No site is deployed, so this is a known 0.' } };
export const NotMeasured = {
  name: 'Not measured',
  args: { label: 'Bale grade accepted', unit: 'count', basis: 'none', value: null, target: null, targetLabel: '', series: [], record: 'bale grades per stream from the buyers' },
  play: async ({ canvasElement }) => {
    const t = canvasElement.querySelector('[data-testid="vt-kpi-tile"]');
    // not measured is said in words, with what to record; never a number, never 0
    await expect(t.querySelector('.kp-v').textContent.trim()).toBe('not measured yet');
    await expect(t.querySelector('.kp-v b')).toBeNull();
    await expect(t.querySelector('.kp-rec')).not.toBeNull();
    await expect(t.querySelector('.kp-spark')).toBeNull();
  },
};
/** A modelled number whose inputs are mostly guesses: the flag rides on the number. */
export const Stale = {
  name: 'Stale (flagged)',
  args: { label: 'Profit per tonne', unit: 'USD/t', basis: 'modelled', value: 12.4, low: -8, high: 30, target: null, targetLabel: '', series: [], northStar: true,
    measuredInputs: { n: 2, of: 12 }, flags: ['inputs last refreshed 41 d ago', 'labour rate from one pilot week'], record: 'the cost ledger ÷ weigh-scale tonnes' },
};
export const LongText = {
  name: 'Long text',
  args: { label: 'Material leaving the line in accepted bales, as a share of everything received at the tipping floor across every stream', note: 'Measured at the weigh scale on the way out; bales the buyer later rejects are subtracted the month they come back.', northStar: true },
};
export const Phone = { name: 'Phone · 390', ...PHONE, args: { width: 340 } };
