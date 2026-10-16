// track.js#VT.ui.kpiCards({ kpis, view, sparkWidth }): a track's soft KPIs side by side (cards) or as a table (rows,
// the K key), north star first.
import { expect } from 'storybook/test';
import { PART, frame, softKpi, fixtureTrack, chip } from '../_shared/parts.js';
import { PHONE } from '../_shared/layers.js';

const SOFT = [
  softKpi('rungs', 'Rungs green or done', [3, 5, 8, 12, 16, 19], { north_star: true, target: { value: 62, kind: 'scope', label: 'of 62 rungs' }, status: { word: '19 of 62', tone: null } }),
  softKpi('feasible', 'BT2 feasible', [30.2, 33, null, 38.9, 41.8], { unit: '%', status: { word: '41.8 % · ruler changed since the previous wave', tone: 'warn' } }),
  softKpi('weighted', 'Weighted capability', [null, null, null], { status: { word: 'not measured' } }),
  softKpi('hours', 'Elapsed hours per wave', [12, 31, 22, 28.4], { unit: 'h elapsed', direction: 'lower', status: { word: '28.4 h wall clock in W4' } }),
];
const notMeasured = SOFT.map((k) => Object.assign({}, k, { series: k.series.map((p) => Object.assign({}, p, { value: null, measured: false })), status: { word: 'not measured' } }));
const stale = SOFT.map((k, i) => (i < 2 ? Object.assign({}, k, { status: Object.assign({}, k.status, { stale: 'stale since W4 · the loop has not written for 3 d' }) }) : k));
const long = [
  softKpi('long', 'Material leaving the line in accepted bales, as a share of everything received at the tipping floor', [61, 64, 70, 71.5], { unit: '%', north_star: true,
    target: { value: 90, label: '≥ 90 % by the March pilot review, measured at the weigh scale' }, status: { word: 'estimate: three of five streams weighed, the other two from the buyer\'s monthly statements', tone: 'warn' } }),
  ...SOFT.slice(1, 3),
];

const cards = (root) => [...root.querySelectorAll('[data-testid="vt-kpi-card"]')];
async function truthful(root) {
  // a card with no measured reading says so in words, never "0"
  for (const c of cards(root)) {
    const v = c.querySelector('.pg-kv');
    if (v.querySelector('.unk-big')) await expect(v.textContent.trim()).toBe('not measured yet');
  }
}
const render = ({ kpis, view, sparkWidth }) => frame(window.VT.ui.kpiCards({ kpis, view, sparkWidth }));

export default {
  title: 'Patterns/KPI cards',
  tags: ['autodocs'],
  parameters: { ...PART, docs: { description: { component: 'Every soft KPI of a track side by side, so a trade-off shows: label, latest reading (or "not measured yet"), target, trend and the loop\'s own status words. '
    + 'The north star leads and is tagged. Rows (K) is the same data as a table. `VT.ui.kpiCards({ kpis, view, sparkWidth })`, kpis from `trackDoc.kpis.soft[]`; the backend derives every word, the part only prints it.' } } },
  argTypes: {
    kpis: { control: 'object', description: '`props.kpis` (trackDoc.kpis.soft[]): { id, label, unit, target: { value, label }, status: { word, tone, stale }, north_star, series: [{ iteration, date, value, measured }] }', table: { type: { summary: 'SoftKpi[]' } } },
    view: { control: 'inline-radio', options: ['cards', 'rows'], description: '`props.view`: cards, or a row each (the viewer\'s K toggle, VT.S.kpiView)' },
    sparkWidth: { control: { type: 'range', min: 80, max: 320, step: 4 }, description: '`props.sparkWidth`: a card\'s sparkline width, px (the page measures the card)' },
  },
  args: { kpis: SOFT, view: 'cards', sparkWidth: 200 },
  render,
};

export const Default = {
  play: async ({ canvasElement, args }) => {
    await expect(cards(canvasElement).length).toBe(SOFT.length);
    // the north star leads
    await expect(cards(canvasElement)[0].dataset.kpiId).toBe('rungs');
    await truthful(canvasElement);
    // the sparkline is drawn at the width the props ask for
    await expect(Number(cards(canvasElement)[0].querySelector('svg.spark').getAttribute('width'))).toBe(args.sparkWidth);
  },
};
export const Rows = {
  args: { view: 'rows' },
  play: async ({ canvasElement }) => {
    await expect(canvasElement.querySelectorAll('[data-testid="vt-kpi-row"]').length).toBe(SOFT.length);
    await expect(cards(canvasElement).length).toBe(0);
  },
};
/** North star given last: the part still leads with it. */
export const NorthStarLast = {
  name: 'North star given last',
  args: { kpis: SOFT.slice(1).concat(SOFT[0]) },
  play: async ({ canvasElement }) => { await expect(cards(canvasElement)[0].dataset.kpiId).toBe('rungs'); },
};
export const NotMeasured = {
  name: 'Not measured',
  args: { kpis: notMeasured },
  play: async ({ canvasElement }) => {
    for (const c of cards(canvasElement)) await expect(c.querySelector('.pg-kv').textContent.trim()).toBe('not measured yet');
  },
};
/** No soft KPI at all: said in words, never an empty grid. */
export const Empty = {
  name: 'Not measured (no KPIs)',
  args: { kpis: [] },
  play: async ({ canvasElement }) => { await expect(canvasElement.querySelector('[data-testid="vt-kpi-none"]').textContent).toMatch(/unknown/); },
};
export const Stale = {
  args: { kpis: stale },
  play: async ({ canvasElement }) => {
    await expect(canvasElement.querySelectorAll('[data-testid="vt-kpi-stale"]').length).toBe(2);
  },
};
export const LongText = { name: 'Long text', args: { kpis: long } };
export const Phone = { name: 'Phone · 390', ...PHONE, args: { sparkWidth: 140 } };

const fromFixture = (view) => (args, ctx) => {
  const x = fixtureTrack(ctx, (d) => ((d.kpis || {}).soft || []).length > 0) || fixtureTrack(ctx);
  return chip(frame(window.VT.ui.kpiCards({ kpis: (x.doc.kpis || {}).soft, view: args.view || view, sparkWidth: args.sparkWidth })), `${x.set.label} · ${x.track.title}`);
};
/** The fixture's own track (the toolbar's Data set): the richest track that reports soft KPIs. */
export const FromFixture = {
  name: 'From the fixture',
  argTypes: { kpis: { table: { disable: true } } },
  render: fromFixture('cards'),
  play: async ({ canvasElement }) => {
    await expect(cards(canvasElement).length).toBeGreaterThan(0);
    await truthful(canvasElement);
  },
};
/** The fixture's own track as rows (K). */
export const FromFixtureRows = { name: 'From the fixture · rows', args: { view: 'rows' }, argTypes: { kpis: { table: { disable: true } } }, render: fromFixture('rows') };
