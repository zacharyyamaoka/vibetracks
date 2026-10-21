// evidence.js#VT.ui.evidenceBlocks: the Oct 10 Evidence Card merged into the side peek's run level (docs/VIEWS.md,
// "Side peek"): the distribution of one numeric field, the failure Pareto, the worst cases and the run's raw row, each
// a pivot of the run's own item rows, labelled "from rows". The rows are the synthetic bench's (storybook/fixtures/
// synthetic, the items the read API wrote for each run). The plays hold the drawn bars to the rows themselves.
import { expect } from 'storybook/test';
import { partWithout, frame } from '../_shared/parts.js';
import { PHONE } from '../_shared/layers.js';
import { DOCS, until } from './_kpi.js';

const RUNS = Object.keys(DOCS.syn.items);
const failMode = (r) => (r.failure_mode == null || r.failure_mode === '' ? 'no mode recorded' : r.failure_mode);

export default {
  title: 'Patterns/Evidence blocks',
  tags: ['autodocs'],
  // WHY heading-order off: the blocks' h4 headings follow the peek's own h2 (the run) and h3 (Evidence), which a part
  // rendered alone does not carry
  parameters: { ...partWithout('heading-order'), docs: { description: { component: 'A run\'s evidence, read from its item rows: Distribution (a histogram of compute_s), Failure Pareto (failures by mode, most first, with the running share), Worst cases (failures first, then the slowest; each opens its item), and the run\'s raw row. '
    + 'Every block says how many rows it read; a field no row has reads "not measured". `VT.ui.evidenceBlocks({ items, run, field, unit, thumb })`.' } } },
  argTypes: {
    run: { control: 'select', options: RUNS, description: 'The synthetic run whose item rows the blocks read' },
    reading: { control: 'boolean', description: 'Story only: the items file still being read (props.items null)' },
    field: { control: 'inline-radio', options: ['compute_s', 'grasp_width'], description: '`props.field`: the numeric field the distribution reads (grasp_width: none of these rows has it)' },
  },
  args: { run: 'r39-clutter6d-hard', reading: false, field: 'compute_s' },
  render: ({ run, reading, field }) => frame(window.VT.ui.evidenceBlocks({ items: reading ? null : DOCS.syn.items[run], run: DOCS.syn.runs.find((r) => r.run_id === run), field,
    thumb: (i) => { const m = (i.media || [])[0]; return m && m.url ? `<img class="ev-thumb" src="${m.url}" alt="" loading="lazy">` : ''; } }), { area: 'track', width: 760 }),
};

export const Blocks = {
  play: async ({ canvasElement }) => {
    const items = DOCS.syn.items['r39-clutter6d-hard'];
    // distribution: every bin is a bar whose count sums to the rows that carry the field, the tallest bin the tallest bar
    const bins = [...canvasElement.querySelectorAll('[data-testid="ev-hist"] [data-bin]')];
    await expect(bins.length).toBe(8);
    await expect(bins.reduce((n, b) => n + +b.dataset.count, 0)).toBe(items.filter((i) => typeof i.compute_s === 'number').length);
    const tallest = bins.slice().sort((a, b) => +b.dataset.count - +a.dataset.count)[0];
    const h = (b) => b.querySelector('.ev-bar').getBoundingClientRect().height;
    for (const b of bins) await expect(h(tallest)).toBeGreaterThanOrEqual(h(b));
    // Pareto: one row per failure mode with its count, most first, the bars as long as their share
    const rows = [...canvasElement.querySelectorAll('[data-testid="ev-pareto-row"]')];
    const want = {};
    for (const i of items.filter((x) => x.success === false || x.failure_mode)) want[failMode(i)] = (want[failMode(i)] || 0) + 1;
    await expect(Object.fromEntries(rows.map((r) => [r.dataset.mode, +r.dataset.count]))).toEqual(want);
    const widths = rows.map((r) => r.querySelector('.ev-pbar b').getBoundingClientRect().width);
    await expect(widths).toEqual(widths.slice().sort((a, b) => b - a));
    // worst cases: the failures first
    const cases = [...canvasElement.querySelectorAll('[data-testid="ev-case"]')].map((c) => items.find((i) => String(i.item_id) === c.dataset.itemId));
    const firstOk = cases.findIndex((c) => c.success !== false);
    if (firstOk >= 0) await expect(cases.slice(firstOk).every((c) => c.success !== false)).toBe(true);
    await expect(canvasElement.querySelector('[data-testid="ev-pareto"] h4').textContent).toMatch(/from rows/);
  },
};
/** A field no row carries: "not measured", never an empty histogram drawn at zero. */
export const NotMeasured = {
  name: 'Not measured',
  args: { field: 'grasp_width' },
  play: async ({ canvasElement }) => {
    await expect(canvasElement.querySelector('[data-testid="ev-hist"]')).toBeNull();
    await expect(canvasElement.querySelector('[data-testid="ev-distribution"]').textContent).toMatch(/not measured/);
  },
};
export const Reading = { args: { reading: true },
  play: async ({ canvasElement }) => { await expect(canvasElement.querySelector('[data-testid="ev-blocks"]').dataset.state).toBe('reading'); } };
export const Phone = { name: 'Phone · 390', ...PHONE,
  play: async () => { await until(() => true); await expect(document.documentElement.scrollWidth).toBeLessThanOrEqual(document.documentElement.clientWidth); } };
