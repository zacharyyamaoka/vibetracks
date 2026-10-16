// core.js#VT.ui.health({ color }): a track's health word with its icon, in the ledger's Health column.
import { expect } from 'storybook/test';
import { COMPONENT, PHONE, figure } from '../_shared/layers.js';

const VT = () => window.VT;
const COLORS = ['green', 'yellow', 'red', 'none'];

export default {
  title: 'Components/Health',
  tags: ['autodocs'],
  ...COMPONENT,
  parameters: {
    ...COMPONENT.parameters,
    docs: { description: { component: 'Health is the backend\'s rule over a track\'s KPIs and state (`track.health.color`), printed as a word with an icon: '
      + 'On track, At risk, Off track, or a dash when no rule applies; a colour the page does not know reads "unknown". Colour is muted and always paired with the word. '
      + '`VT.ui.health({ color })`.' } },
  },
  argTypes: {
    color: { control: 'inline-radio', options: COLORS.concat('purple'), description: '`props.color` (track.health.color, derived by the backend)', table: { type: { summary: COLORS.join(' | ') } } },
  },
  args: { color: 'green' },
  render: ({ color }) => figure('Health, as the ledger prints it', VT().ui.health({ color })),
};

export const Default = { play: async ({ canvasElement }) => { await expect(canvasElement.querySelector('.hl').textContent).toBe('On track'); } };
export const AtRisk = { name: 'At risk', args: { color: 'yellow' } };
export const OffTrack = { name: 'Off track', args: { color: 'red' } };
/** No rule applies (no KPI, nothing derived): a dash, never "fine". */
export const NotMeasured = { name: 'Not measured', args: { color: 'none' }, play: async ({ canvasElement }) => { await expect(canvasElement.querySelector('.hl').textContent).toBe('—'); } };
/** A colour the backend sent that this page does not know: "unknown", with the colour in the hover. */
export const Stale = {
  name: 'Stale (unknown colour)',
  args: { color: 'purple' },
  play: async ({ canvasElement }) => {
    const hl = canvasElement.querySelector('.hl');
    await expect(hl.textContent).toBe('unknown');
    await expect(hl.getAttribute('title')).toMatch(/"purple"/);
  },
};
/** Every word side by side: each colour has its own word, so the column reads without colour. `colors` drives it. */
export const EveryState = {
  name: 'Every state',
  args: { colors: COLORS },
  argTypes: { colors: { control: 'check', options: COLORS, description: 'Story only: the colours to lay out' }, color: { table: { disable: true } } },
  render: ({ colors }) => figure(`${colors.length} of four`, colors.map((c) => `<span data-testid="sb-health" data-color="${c}">${VT().ui.health({ color: c })}</span>`).join('')),
  play: async ({ canvasElement, args }) => {
    const words = [...canvasElement.querySelectorAll('[data-testid="sb-health"]')].map((n) => n.textContent.trim());
    await expect(new Set(words).size).toBe(args.colors.length);
  },
};
export const LongText = { name: 'Long text', args: { color: 'yellow' }, parameters: { stageWidth: '120px' } };
export const Phone = { name: 'Phone · 390', ...PHONE, args: { colors: COLORS }, render: EveryState.render };
