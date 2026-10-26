// commit-ledger.js#VT.ui.commitLedger(props): a parent track's Commits tab (docs/peps/0012 §4, V4). vt state's ledger
// block, drawn as it is: per repo, the commits newest on top against each sub-track suite, and a "first bad commit"
// chip where first_bad points. No bisect button in v1. The data is the golden fixture's t-history-parent (synthetic).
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
export const Empty = { args: { ledger: [] } };
/** 390 px: the table scrolls inside its own box. */
export const Phone = {
  ...PHONE,
  play: async ({ canvasElement }) => {
    await expect(document.documentElement.scrollWidth).toBeLessThanOrEqual(document.documentElement.clientWidth + 1);
    await expect(rows(canvasElement).length).toBe(12);
  },
};
