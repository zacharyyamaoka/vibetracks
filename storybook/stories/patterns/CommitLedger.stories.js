// commit-ledger.js#VT.ui.commitLedger(props): a parent track's Commits tab (docs/peps/0012 §4, V4). vt state's ledger
// block, drawn as it is: per repo, the commits newest on top against each sub-track suite, and a "first bad commit"
// chip where first_bad points (broken now), a quiet "broke here" / "fixed here" pair where broke_at and fixed_at point
// (broken once, fixed since). No bisect button in v1. The data is the golden fixture's t-history-parent (synthetic).
import { expect } from 'storybook/test';
import '@home/spec-history.css';
import '@home/commit-ledger.js';
import parent from '../../../fixtures/expected/bundle/tracks/t-history-parent.json';
import { PART, frame } from '../_shared/parts.js';
import { PHONE } from '../_shared/layers.js';

const rows = (root) => [...root.querySelectorAll('[data-testid="vt-ledger-row"]')];
const TITLES = { 't-history': 'History fixture' };

export default {
  title: 'Patterns/Commit ledger',
  tags: ['autodocs'],
  parameters: { ...PART, docs: { description: { component: 'The Commits tab on a track whose sub-tracks declare a spec repo: "if we already '
    + 'tracking the commits then that is just a view over that data". One section per repo, a row per commit on the release branch (newest on top), '
    + 'a column per sub-track suite, each cell that suite\'s state at the commit, and the first bad commit marked. `VT.ui.commitLedger(props)`.' } } },
  argTypes: {
    ledger: { control: 'object', description: '`props.ledger`: the track file\'s ledger (vt state\'s, PEP 0012 §3)', table: { type: { summary: 'Ledger[]' } } },
    titles: { control: 'object', description: '`props.titles`: track id → title, for the column heads' },
  },
  args: { ledger: parent.ledger, titles: TITLES },
  render: (args) => frame(window.VT.ui.commitLedger(args)),
};

export const Default = {
  play: async ({ canvasElement }) => {
    const list = rows(canvasElement);
    await expect(list.map((r) => r.dataset.sha.slice(0, 2))).toEqual(['12', '11', '10', '09', '08', '07', '06', '05', '04', '03', '02', '01']);
    // the chip sits inside the 9th commit's row, and on no other
    const chips = [...canvasElement.querySelectorAll('[data-testid="vt-first-bad"]')];
    await expect(chips.length).toBe(1);
    const row = list.find((r) => r.dataset.sha.startsWith('09')).getBoundingClientRect();
    const chip = chips[0].getBoundingClientRect();
    await expect(chip.y >= row.y - 1 && chip.bottom <= row.bottom + 1).toBe(true);
    await expect(list.find((r) => r.dataset.sha.startsWith('08')).querySelector('.vcl-g').classList.contains('none')).toBe(true);
    await expect(canvasElement.querySelector('[data-testid="vt-ledger-col"]').getAttribute('href')).toBe('#/track/t-history?tab=spec');
    await expect(canvasElement.querySelector('[data-testid="vt-ledger-col"]').textContent).toMatch(/History fixture/);
    // no bisect in v1: the tab holds no button at all
    await expect(canvasElement.querySelectorAll('button').length).toBe(0);
  },
};
/** Two sub-tracks in one repo: a column each, and a chip that names its suite. */
export const TwoSuites = {
  name: 'Two sub-track suites',
  args: {
    ledger: [{ ...parent.ledger[0],
      columns: [...parent.ledger[0].columns, { track: 't-e2e', suite: 'e2e', title: 'Browser' }],
      cells: Object.fromEntries(Object.entries(parent.ledger[0].cells).map(([sha, c]) => [sha, { ...c, 't-e2e/e2e': sha.startsWith('11') || sha.startsWith('12') ? 'broken' : 'green' }])),
      first_bad: { ...parent.ledger[0].first_bad, 't-e2e/e2e': '11aaaaaaaaaa' } }],
    titles: { ...TITLES, 't-e2e': 'Browser checks' },
  },
  play: async ({ canvasElement }) => {
    const chips = [...canvasElement.querySelectorAll('[data-testid="vt-first-bad"]')].map((c) => c.textContent);
    await expect(chips).toEqual(['first bad commit · Browser', 'first bad commit · Tests']);
  },
};
/** Broke at the 9th, fixed at the 11th: no red chip (nothing is broken now), the run's two ends marked quietly. The
 *  marks are what vt state's rule gives these cells (tests/test_history_views_state.py pins it). */
export const BrokeThenFixed = {
  name: 'Broke then fixed',
  args: {
    ledger: [{ ...parent.ledger[0],
      cells: { ...parent.ledger[0].cells, '11aaaaaaaaaa': { 't-history/tests': 'green' }, '12aaaaaaaaaa': { 't-history/tests': 'green' } },
      first_bad: {}, broke_at: { 't-history/tests': '09aaaaaaaaaa' }, broke_at_bounded: { 't-history/tests': true }, fixed_at: { 't-history/tests': '11aaaaaaaaaa' } }],
  },
  play: async ({ canvasElement }) => {
    await expect(canvasElement.querySelectorAll('[data-testid="vt-first-bad"]').length).toBe(0);
    const row = (n) => rows(canvasElement).find((r) => r.dataset.sha.startsWith(n));
    const broke = row('09').querySelector('[data-testid="vt-broke-at"]');
    const fixed = row('11').querySelector('[data-testid="vt-fixed-at"]');
    await expect(broke.textContent).toBe('broke here');
    await expect(fixed.textContent).toBe('fixed here');
    // quiet: neither mark wears the danger fill the first-bad chip has
    for (const mark of [broke, fixed]) await expect(getComputedStyle(mark).backgroundColor).toBe('rgba(0, 0, 0, 0)');
    await expect(canvasElement.querySelectorAll('[data-testid="vt-broke-at"], [data-testid="vt-fixed-at"]').length).toBe(2);
  },
};
/** Red at the window's oldest decided commit, nothing decided before it (bam_ruckig's replay, round 3): where it broke is
 *  unknown, so the chip says "red since at least here", outlined, never the solid "first bad commit". */
export const RedSinceAtLeast = {
  name: 'Red since at least here',
  args: {
    ledger: [{ ...parent.ledger[0],
      cells: Object.fromEntries(Object.entries(parent.ledger[0].cells).map(([sha, c]) => [sha, +sha.slice(0, 2) < 9 ? { 't-history/tests': 'undecided' } : c])),
      first_bad: { 't-history/tests': '09aaaaaaaaaa' }, first_bad_bounded: { 't-history/tests': false } }],
  },
  play: async ({ canvasElement }) => {
    const chip = canvasElement.querySelector('[data-testid="vt-first-bad"]');
    await expect(chip.textContent).toBe('red since at least here');
    await expect(chip.title).toBe('no earlier green in this window');
    await expect(chip.dataset.bounded).toBe('false');
    await expect(getComputedStyle(chip).backgroundColor).toBe('rgba(0, 0, 0, 0)');
    await expect(rows(canvasElement).find((r) => r.dataset.sha.startsWith('09')).contains(chip)).toBe(true);
  },
};
/** Fixed since, but already red at the window's oldest decided commit (round 4): its start is unknown, so the quiet chip
 *  reads "red since at least here", never "broke here"; the 8 older commits had no run and are empty, not "?". */
export const FixedButUnbounded = {
  name: 'Fixed, start unknown',
  args: {
    ledger: [{ ...parent.ledger[0],
      cells: { ...Object.fromEntries(Object.entries(parent.ledger[0].cells).filter(([sha]) => +sha.slice(0, 2) >= 9)),
        '11aaaaaaaaaa': { 't-history/tests': 'green' }, '12aaaaaaaaaa': { 't-history/tests': 'green' } },
      first_bad: {}, first_bad_bounded: {}, broke_at: { 't-history/tests': '09aaaaaaaaaa' }, broke_at_bounded: { 't-history/tests': false },
      fixed_at: { 't-history/tests': '11aaaaaaaaaa' } }],
  },
  play: async ({ canvasElement }) => {
    const broke = canvasElement.querySelector('[data-testid="vt-broke-at"]');
    await expect(broke.textContent).toBe('red since at least here');
    await expect(broke.title).toBe('no earlier green in this window');
    await expect(getComputedStyle(broke).backgroundColor).toBe('rgba(0, 0, 0, 0)');
    const old = rows(canvasElement).filter((r) => +r.dataset.sha.slice(0, 2) < 9);
    await expect(old.every((r) => r.querySelector('.vcl-g').classList.contains('none'))).toBe(true);
    await expect(old.some((r) => r.textContent.includes('?'))).toBe(false);
  },
};
export const Empty = { args: { ledger: [] } };
/** 390 px: the table scrolls inside its own box. */
export const Phone = {
  ...PHONE,
  play: async ({ canvasElement }) => {
    await expect(document.documentElement.scrollWidth).toBeLessThanOrEqual(document.documentElement.clientWidth + 1);
    await expect(rows(canvasElement).length).toBe(12);
  },
};
