// core.js#VT.ui.ageBadge({ seconds, title }): how long something has waited, a clock and a short duration.
import { expect } from 'storybook/test';
import { COMPONENT, PHONE, figure } from '../_shared/layers.js';

const VT = () => window.VT;

export default {
  title: 'Components/Age badge',
  tags: ['autodocs'],
  ...COMPONENT,
  parameters: {
    ...COMPONENT.parameters,
    docs: { description: { component: 'How long a decision has waited on you: a clock and a short duration (5m, 3h, 2d). '
      + 'It steps up in weight after 2 hours and again after a day. An unknown age renders nothing at all, never "0m". `VT.ui.ageBadge({ seconds, title })`.' } },
  },
  argTypes: {
    seconds: { control: { type: 'number', min: 0 }, description: '`props.seconds`: the age; empty (null) for unknown, which renders nothing', table: { type: { summary: 'number | null' } } },
    title: { control: 'text', description: '`props.title`: hover text; "waiting <duration>" when empty' },
  },
  args: { seconds: 10800, title: '' },
  render: ({ seconds, title }) => figure('Waiting', VT().ui.ageBadge({ seconds: seconds == null || seconds === '' ? null : Number(seconds), title: title || null })
    || '<span class="grey" data-testid="sb-none">nothing rendered (age unknown)</span>'),
};

export const Default = {
  play: async ({ canvasElement }) => {
    const age = canvasElement.querySelector('.age');
    await expect(age.textContent).toBe('3h');
    await expect(age.classList.contains('a1')).toBe(true);
    await expect(age.getAttribute('title')).toBe('waiting 3h 00m');
  },
};
export const Minutes = { args: { seconds: 300 } };
/** Over a day: the heaviest step. */
export const Days = { args: { seconds: 172800 }, play: async ({ canvasElement }) => { await expect(canvasElement.querySelector('.age.a2')).not.toBeNull(); } };
/** Unknown age: the badge is left out, never a guessed 0. */
export const NotMeasured = {
  name: 'Not measured',
  args: { seconds: null },
  play: async ({ canvasElement }) => {
    await expect(canvasElement.querySelector('.age')).toBeNull();
    await expect(canvasElement.querySelector('[data-testid="sb-none"]')).not.toBeNull();
  },
};
/** Stale: a decision nobody answered for a month; the badge is at its heaviest and says the duration in days. */
export const Stale = { args: { seconds: 2592000 } };
export const LongText = { name: 'Long text', args: { seconds: 9e6, title: 'the oldest of 14 open questions, asked in the grasp wave\'s needs file on Oct 2 and never answered since' } };
export const Phone = { name: 'Phone · 390', ...PHONE };
