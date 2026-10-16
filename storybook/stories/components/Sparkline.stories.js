// core.js#VT.ui.sparkline({ values, target, width, height, label, better, stale }): the trend line inside KPI cards,
// KPI rows, the project KPI tiles and the KPI head's drivers.
import { expect } from 'storybook/test';
import { COMPONENT, PHONE, figure, key } from '../_shared/layers.js';

const VT = () => window.VT;
const esc = (s) => VT().esc(s);
const num = (v) => (v == null || v === '' ? null : Number(v));

/** The story's args are the props, as they are. The caption and legend are the story's own words around the part. */
function render({ label, values, target, width, height, better, stale }) {
  const vals = (values || []).map(num);
  const tgt = num(target);
  const taken = vals.filter((v) => v != null).length;
  const svg = VT().ui.sparkline({ values: vals, target: tgt, width, height, label, better: better === 'none' ? undefined : better, stale });
  const said = taken ? `${taken} of ${vals.length} readings taken${tgt != null ? ` · target ${tgt}` : ''}` : 'no reading taken';
  // the swatches are drawn with the sparkline's own classes, so the legend is the component's real ink
  const line = '<svg class="spark" width="18" height="10" aria-hidden="true"><path d="M1 8L9 3L17 5"/></svg>';
  const tline = '<svg class="spark" width="18" height="10" aria-hidden="true"><line class="spark-target" x1="0" x2="18" y1="5" y2="5"/></svg>';
  const last = `<svg class="spark" width="10" height="10" aria-hidden="true"><circle${stale ? ' class="spark-stale"' : ''} cx="5" cy="5" r="2"/></svg>`;
  const band = '<svg class="spark" width="18" height="10" aria-hidden="true"><rect class="spark-better" x="0" y="0" width="18" height="10"/></svg>';
  const none = '<svg class="spark" width="18" height="10" aria-hidden="true"><line class="spark-none" x1="0" x2="18" y1="5" y2="5"/></svg>';
  const legend = taken
    ? key(line, 'readings') + key(last, stale ? 'last reading, stale' : 'last reading') + (tgt != null ? key(tline, 'target') : '')
      + (tgt != null && better !== 'none' ? key(band, `${better} is better`) : '') + (taken < vals.length ? '<span class="sb-key">a gap is a reading not taken, never 0</span>' : '')
    : key(none, 'nothing measured: a dashed rule, never a line at 0');
  return figure(`${esc(label)} <span class="faint">· ${esc(said)}</span>`, `<div data-testid="sb-spark">${svg}</div>`, legend);
}

export default {
  title: 'Components/Sparkline',
  tags: ['autodocs'],
  ...COMPONENT,
  parameters: {
    ...COMPONENT.parameters,
    docs: { description: { component: 'A trend without axes: readings in order, a hairline for the target and a dot on the last reading. '
      + 'A `null` reading lifts the pen (a gap), and a series with no reading at all draws a dashed rule: unmeasured is never drawn as zero. '
      + '`better` shades the side of the target that is better; `stale` draws the last reading hollow; `label` names it (role="img"), else it is decoration its host labels. '
      + '`VT.ui.sparkline(props)` returns an inline SVG string.' } },
  },
  argTypes: {
    label: { control: 'text', description: '`props.label`: the accessible name (the SVG becomes role="img"); empty: aria-hidden, the host labels it' },
    values: { control: 'object', description: '`props.values`: the readings in order; `null` is a reading not taken', table: { type: { summary: '(number | null)[]' } } },
    target: { control: { type: 'number', step: 0.05 }, description: '`props.target`: a dashed hairline at this value; empty for none', table: { type: { summary: 'number | null' }, defaultValue: { summary: 'null' } } },
    better: { control: 'inline-radio', options: ['higher', 'lower', 'none'], description: '`props.better`: which way is better (a faint band on that side of the target; needs a target)' },
    stale: { control: 'boolean', description: '`props.stale`: the last reading is old (its dot drawn hollow)' },
    width: { control: { type: 'range', min: 40, max: 480, step: 4 }, description: '`props.width`, px', table: { defaultValue: { summary: '120' } } },
    height: { control: { type: 'range', min: 16, max: 120, step: 2 }, description: '`props.height`, px', table: { defaultValue: { summary: '28' } } },
  },
  args: { label: 'Weighted capability', values: [0.4, 0.55, null, 0.72, 0.81, 0.86], target: 0.9, better: 'higher', stale: false, width: 240, height: 48 },
  render,
};

/** Six readings, the third not taken, against a 0.9 target, higher better. */
export const Default = {
  play: async ({ canvasElement, args }) => {
    const svg = canvasElement.querySelector('[data-testid="sb-spark"] svg');
    const moves = (svg.querySelector('path').getAttribute('d').match(/M/g) || []).length;
    // a null point is a gap (the pen lifts), never a zero
    await expect(moves).toBe(args.values.includes(null) ? 2 : 1);
    await expect(svg.querySelector('.spark-target')).not.toBeNull();
    // named: role=img with the label and the direction
    await expect(svg.getAttribute('role')).toBe('img');
    await expect(svg.getAttribute('aria-label')).toBe('Weighted capability · higher is better');
    // the better band lies above the target line (higher is better), measured
    const band = svg.querySelector('.spark-better').getBoundingClientRect(), line = svg.querySelector('.spark-target').getBoundingClientRect();
    await expect(Math.abs(band.bottom - line.top)).toBeLessThan(1.5);
    await expect(band.top).toBeLessThan(line.top);
  },
};

/** Lower is better: the band sits under the target. */
export const LowerIsBetter = {
  name: 'Lower is better',
  args: { label: 'Seconds per pick', values: [4.1, 3.6, 3.2, 2.9, 2.6], target: 3, better: 'lower' },
  play: async ({ canvasElement }) => {
    const svg = canvasElement.querySelector('[data-testid="sb-spark"] svg');
    const band = svg.querySelector('.spark-better').getBoundingClientRect(), line = svg.querySelector('.spark-target').getBoundingClientRect();
    await expect(band.top).toBeGreaterThanOrEqual(line.top - 1.5);
  },
};

/** Nothing measured: the dashed "none" rule, not a line at zero. */
export const NotMeasured = {
  name: 'Not measured',
  args: { label: 'Rungs turned green per wave', values: [null, null, null], target: null },
  play: async ({ canvasElement }) => {
    const svg = canvasElement.querySelector('[data-testid="sb-spark"] svg');
    await expect(svg.querySelector('path')).toBeNull();
    await expect(svg.querySelector('.spark-none')).not.toBeNull();
  },
};

/** Stale: the last reading is days old; its dot is hollow and the name says so. */
export const Stale = {
  args: { stale: true },
  play: async ({ canvasElement }) => {
    const svg = canvasElement.querySelector('[data-testid="sb-spark"] svg');
    await expect(svg.querySelector('circle.spark-stale')).not.toBeNull();
    await expect(getComputedStyle(svg.querySelector('circle.spark-stale')).fill).toBe('none');
    await expect(svg.getAttribute('aria-label')).toMatch(/the last reading is stale/);
  },
};

/** One reading: a dot and no line yet (a range of one value is widened, so it sits mid-height). */
export const OneReading = { name: 'One reading', args: { values: [null, null, 0.41], target: null } };

/** No label: decoration its host names (the KPI card's label); aria-hidden. */
export const Unlabelled = {
  args: { label: '' },
  play: async ({ canvasElement }) => {
    await expect(canvasElement.querySelector('[data-testid="sb-spark"] svg').getAttribute('aria-hidden')).toBe('true');
  },
};

/** A label that does not fit the card it sits in: the caption wraps, the line keeps its size. */
export const LongText = {
  name: 'Long text',
  args: { label: 'Disk used on / · peak df in the wave, measured by the loop\'s own watchdog, every five minutes, across every lane', values: [61, 64, 79, 59], target: null },
  parameters: { stageWidth: '320px' },
};

export const Phone = { name: 'Phone · 390', ...PHONE, args: { width: 300 } };
