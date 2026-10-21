// views.js#VT.ui.spinStrip and #VT.ui.decisionsStrip: the Home's two parts that answer "is it moving" and "what waits
// on me" (docs/VIEWS.md, "Home": Oct 9 V2's 7-day spin strip and V1's decisions strip). Each renders from its props
// alone; the plays measure the drawn boxes, never just their presence.
import { expect } from 'storybook/test';
import { PART, frame } from '../_shared/parts.js';
import { PHONE } from '../_shared/layers.js';

const H = 22, TOP = 5;   // the strip's drawn height and the room over the bars for the producer's mark (views.js)
const day = (i) => `2026-10-0${3 + i}`;
const DAYS = [0, 300, 1800, 7200, 28800, 0, 3600].map((s, i) => ({ date: day(i), s }));
const ROWS = [
  { id: 't-needs', title: 'Needs fixture', project: 'Fixture Robotics', count: 3, blocking: 1, oldest: '2026-10-08T15:00:00Z', why: '3 needs (1 blocking)', ask: { ask: 'Which gripper for the first real pick?', group: 'blocking' } },
  { id: 't-openask', title: 'Open question fixture', project: 'Fixture Robotics', count: 1, blocking: 0, oldest: '2026-10-09T18:10:00Z', why: '1 unanswered question (session ended)', ask: { ask: 'Which gripper should the bench use?', group: 'waiting' } },
  { id: 't-waiting', title: 'Waiting fixture', project: 'Fixture Robotics', count: 1, blocking: 0, oldest: null, why: '1 live session waiting (input needed)', ask: null },
];

export default {
  title: 'Patterns/Home answers',
  tags: ['autodocs'],
  parameters: { ...PART, docs: { description: { component: 'Moving, at a glance: `VT.ui.spinStrip({ days, lastWrite, observed })` draws one bar per day of agent time for 7 days (full at 8 h, on a square-root scale so 20 minutes still reads) and a mark on the day a producer last wrote. '
    + 'What waits on you: `VT.ui.decisionsStrip({ rows, max })`, one line per waiting track with its own count and first ask, blocking first, never a total.' } } },
  argTypes: {
    part: { control: 'inline-radio', options: ['spin', 'decisions'], description: 'Which part' },
    days: { control: 'object', description: '`spinStrip` props.days: the track file\'s worked_daily, or null while it is read' },
    lastWrite: { control: 'text', description: '`spinStrip` props.lastWrite: state.json\'s last_producer_write' },
    observed: { control: 'boolean', description: '`spinStrip` props.observed: false when vt state could observe nothing' },
    rows: { control: 'object', description: '`decisionsStrip` props.rows' },
    max: { control: { type: 'number', min: 1, max: 6 }, description: '`decisionsStrip` props.max' },
  },
  args: { part: 'spin', days: DAYS, lastWrite: '2026-10-07T10:00:00Z', observed: true, rows: ROWS, max: 4 },
  render: ({ part, days, lastWrite, observed, rows, max }) => frame(part === 'spin'
    ? `<div style="display:flex;gap:16px;align-items:center">${window.VT.ui.spinStrip({ days, lastWrite, observed })}<span class="faint">the last 7 days</span></div>`
    : window.VT.ui.decisionsStrip({ rows, max }), { area: 'home', width: part === 'spin' ? 320 : 900 }),
};

const bars = (root) => [...root.querySelectorAll('[data-day]')].map((g) => ({ day: g.dataset.day, s: +g.dataset.s, h: g.querySelector('.spin-bar').getBoundingClientRect().height }));

/** Heights follow the seconds: a full 8 h day fills the 17 px under the mark, an empty one is a 1 px tick, and 2 h
 *  is half (the square root of a quarter). */
export const SpinStrip = {
  name: 'Spin strip',
  play: async ({ canvasElement }) => {
    const b = bars(canvasElement);
    await expect(b.length).toBe(7);
    const full = H - TOP;
    await expect(b.find((x) => x.s === 28800).h).toBeCloseTo(full, 0);
    await expect(b.find((x) => x.s === 7200).h).toBeCloseTo(full / 2, 0);
    for (const x of b.filter((y) => y.s === 0)) await expect(x.h).toBeCloseTo(1, 1);
    // more seconds, never a shorter bar
    const sorted = b.slice().sort((x, y) => x.s - y.s);
    for (let i = 1; i < sorted.length; i++) await expect(sorted[i].h).toBeGreaterThanOrEqual(sorted[i - 1].h);
    // the producer's mark over its day only
    const mark = canvasElement.querySelector('[data-testid="vt-spin-write"]');
    await expect(mark.closest('[data-day]').dataset.day).toBe('2026-10-07');
  },
};
/** The track file is still being read: seven empty days, never seven zeros. */
export const Reading = {
  args: { days: null },
  play: async ({ canvasElement }) => {
    const svg = canvasElement.querySelector('[data-testid="vt-spin"]');
    await expect(svg.dataset.state).toBe('reading');
    await expect(svg.querySelectorAll('.spin-bar').length).toBe(0);
  },
};
/** Nothing could be observed (no join rules, no producer): a dashed rule. */
export const Unobserved = {
  args: { observed: false },
  play: async ({ canvasElement }) => {
    const svg = canvasElement.querySelector('[data-testid="vt-spin"]');
    await expect(svg.dataset.state).toBe('unobserved');
    await expect(svg.querySelector('line').getBoundingClientRect().width).toBeGreaterThan(60);
  },
};
/** Fewer than 7 days in the file: the strip still has 7 slots, the known days on the right. */
export const ShortWindow = { name: 'Short window', args: { days: DAYS.slice(4) },
  play: async ({ canvasElement }) => { await expect(bars(canvasElement).map((x) => x.day)).toEqual(DAYS.slice(4).map((d) => d.date)); } };

export const DecisionsStrip = {
  name: 'Decisions strip',
  args: { part: 'decisions' },
  play: async ({ canvasElement }) => {
    const lines = [...canvasElement.querySelectorAll('[data-testid="vt-decision"]')];
    await expect(lines.map((l) => l.dataset.trackId)).toEqual(ROWS.map((r) => r.id));
    // the ask leads: its cell is the widest of the line
    const ask = lines[0].querySelector('.dsask').getBoundingClientRect(), track = lines[0].querySelector('.dstrack').getBoundingClientRect();
    await expect(ask.width).toBeGreaterThan(track.width);
    await expect(ask.left).toBeLessThan(track.left);
    // a track whose file is still read says its why instead of an ask
    await expect(lines[2].textContent).toContain('1 live session waiting');
    await expect(lines[2].textContent).toContain('age unknown');
  },
};
/** More waiting tracks than the strip shows: the rest named, one click to Review. */
export const DecisionsMore = {
  name: 'Decisions strip · more than it shows',
  args: { part: 'decisions', max: 2 },
  play: async ({ canvasElement }) => {
    await expect(canvasElement.querySelectorAll('[data-testid="vt-decision"]').length).toBe(2);
    await expect(canvasElement.querySelector('[data-testid="vt-decisions-more"]').textContent).toMatch(/^1 more track waiting/);
  },
};
/** Nothing waits on you: the strip is absent, not an empty box. */
export const DecisionsNone = {
  name: 'Decisions strip · nothing waiting',
  args: { part: 'decisions', rows: [] },
  play: async ({ canvasElement }) => { await expect(canvasElement.querySelector('[data-testid="vt-decisions"]')).toBeNull(); },
};
export const Phone = { name: 'Phone · 390', ...PHONE, args: { part: 'decisions' },
  play: async ({ canvasElement }) => {
    await expect(document.documentElement.scrollWidth).toBeLessThanOrEqual(document.documentElement.clientWidth);
    const l = canvasElement.querySelector('[data-testid="vt-decision"]');
    await expect(l.querySelector('.dsask').getBoundingClientRect().width).toBeGreaterThan(120);
  } };
