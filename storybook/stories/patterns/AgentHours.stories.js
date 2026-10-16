// track.js#VT.ui.agentHours({ days }): agent hours per day over the last 7 days (not a KPI).
import { expect } from 'storybook/test';
import { PART, frame, fixtureTrack, chip } from '../_shared/parts.js';
import { PHONE } from '../_shared/layers.js';

const DAYS = ['2026-10-03', '2026-10-04', '2026-10-05', '2026-10-06', '2026-10-07', '2026-10-08', '2026-10-09'];
const days = (hours) => DAYS.map((date, i) => ({ date, s: Math.round((hours[i] || 0) * 3600) }));

export default {
  title: 'Patterns/Agent hours',
  tags: ['autodocs'],
  parameters: { ...PART, docs: { description: { component: 'Hours of agent work per day, last 7 days, as bars on a 24 h scale: gaps up to 15 min between agent entries count, overlap counts once. '
    + 'It is effort, not progress, so it is never a KPI. A day with nothing prints a dash. `VT.ui.agentHours({ days })`, days from `trackDoc.worked_daily[]`.' } } },
  argTypes: {
    hours: { control: 'object', description: 'Hours per day, oldest first: the story writes `props.days = [{ date, s }]` (trackDoc.worked_daily, seconds)', table: { type: { summary: 'number[]' } } },
  },
  args: { hours: [0, 1.5, 6.2, 11.8, 3.4, 0, 9.1] },
  render: ({ hours }) => frame(window.VT.ui.agentHours({ days: days(hours) })),
};

export const Default = {
  play: async ({ canvasElement, args }) => {
    const bars = [...canvasElement.querySelectorAll('.pg-day')];
    await expect(bars.length).toBe(7);
    // each bar's height is its hours on a 24 h scale, measured
    const tallest = args.hours.indexOf(Math.max(...args.hours));
    const h = (i) => bars[i].querySelector('.pg-dbar b').getBoundingClientRect().height;
    const scale = bars[tallest].querySelector('.pg-dbar').getBoundingClientRect().height;
    await expect(Math.abs(h(tallest) / scale - args.hours[tallest] / 24)).toBeLessThan(0.03);
  },
};
/** No agent work in the window: every day a dash, never "0.0 h". */
export const NotMeasured = {
  name: 'Not measured (no work)',
  args: { hours: [0, 0, 0, 0, 0, 0, 0] },
  play: async ({ canvasElement }) => {
    for (const n of canvasElement.querySelectorAll('.pg-day .num')) await expect(n.textContent).toBe('—');
  },
};
/** Work stopped four days ago. */
export const Stale = { args: { hours: [8, 7.5, 9, 0, 0, 0, 0] } };
/** Every day near the 24 h ceiling (parallel lanes count once): the bars never overflow. */
export const LongText = { name: 'Long text (full days)', args: { hours: [23.9, 24, 23.5, 24, 22, 24, 23.9] } };
export const Phone = { name: 'Phone · 390', ...PHONE };
export const FromFixture = {
  name: 'From the fixture',
  argTypes: { hours: { table: { disable: true } } },
  render: (args, ctx) => {
    const x = fixtureTrack(ctx, (d) => (d.worked_daily || []).some((day) => day.s > 0)) || fixtureTrack(ctx);
    return chip(frame(window.VT.ui.agentHours({ days: x.doc.worked_daily })), `${x.set.label} · ${x.track.title}`);
  },
};
