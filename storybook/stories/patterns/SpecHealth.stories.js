// spec.js#VT.ui.specHealth(props): the Spec tab head's four health chips (docs/peps/0012 §2.2, V2). Each is the track
// file's "Tests" group row as vt state counted it: its latest value and n, "not measured" when null. The page computes
// nothing; data-value is the bundle's value as written. Data: the golden fixture's t-history (synthetic).
import { expect } from 'storybook/test';
import '@home/spec.css';
import '@home/spec.js';
import track from '../../../fixtures/expected/bundle/tracks/t-history.json';
import { PART, frame } from '../_shared/parts.js';

const chip = (root, id) => root.querySelector(`[data-testid="vt-spec-health-chip"][data-kpi="${id}"]`);

export default {
  title: 'Patterns/Spec health',
  tags: ['autodocs'],
  parameters: { ...PART, docs: { description: { component: 'The Spec tab head\'s health chips: Zach\'s V2, "working towards like 100% green at all '
    + 'times". Main green, broken, flaky only and time to signal, each vt state\'s counted latest value with its n. `VT.ui.specHealth(props)`.' } } },
  argTypes: { kpis: { control: 'object', description: '`props.kpis`: the track file\'s kpis[]; the rows with group "Tests" are read' } },
  args: { kpis: track.kpis },
  render: (args) => frame(window.VT.ui.specHealth(args)),
};

export const Default = {
  play: async ({ canvasElement }) => {
    await expect([...canvasElement.querySelectorAll('[data-testid="vt-spec-health-chip"]')].map((c) => c.dataset.kpi))
      .toEqual(['main_green', 'red_broken', 'red_flaky_only', 'time_to_signal_min']);
    await expect([chip(canvasElement, 'main_green').dataset.value, chip(canvasElement, 'main_green').dataset.n]).toEqual(['0.5', '10']);
    await expect(chip(canvasElement, 'main_green').textContent).toMatch(/50\.0 %\s*n=10/);
    await expect(chip(canvasElement, 'time_to_signal_min').textContent).toMatch(/19 min\s*n=8/);
  },
};
/** No Tests group yet (no counted point): every chip says so, never 0. */
export const NotMeasured = {
  name: 'Not measured',
  args: { kpis: [] },
  play: async ({ canvasElement }) => {
    const chips = [...canvasElement.querySelectorAll('[data-testid="vt-spec-health-chip"]')];
    await expect(chips.length).toBe(4);
    await expect(chips.every((c) => c.dataset.value === '' && /not measured/.test(c.textContent))).toBe(true);
  },
};
