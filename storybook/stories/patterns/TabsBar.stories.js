// track.js#VT.ui.tabsBar({ tabs, selected, label }): the track page's tab list, a WAI-ARIA tablist with one Tab stop
// (a roving tabindex). The page owns the keys (arrows, Home, End), the URL and the panel: Pages › Track tabs.
import { expect } from 'storybook/test';
import '@home/tabs.css';
import { PART, frame } from '../_shared/parts.js';
import { PHONE } from '../_shared/layers.js';

const STANDARD = [
  { id: 'overview', label: 'Overview' }, { id: 'results', label: 'Results' }, { id: 'activity', label: 'Activity' },
  { id: 'agents', label: 'Agents', note: '2 live' }, { id: 'auditor', label: 'Auditor', note: '9 rounds' },
];
const CUSTOM = [{ id: 'custom-0', label: 'Wave notes', title: '/home/fix/files/wave-notes.html', custom: true }];
const tabs = (root) => [...root.querySelectorAll('[role="tab"]')];

export default {
  title: 'Patterns/Tabs bar',
  tags: ['autodocs'],
  parameters: { ...PART, docs: { description: { component: 'The standard tabs, the same on every track, then the track\'s own (marked, their file path on hover). '
    + 'A muted note after a label counts what is behind it ("2 live", "9 rounds"). One Tab stop for the whole list: only the selected tab is in the tab order. '
    + '`VT.ui.tabsBar({ tabs, selected, label })`; labels and notes are text (the part escapes them).' } } },
  argTypes: {
    tabs: { control: 'object', description: '`props.tabs`: [{ id, label, note?, title?, custom? }] in order', table: { type: { summary: 'Tab[]' } } },
    selected: { control: 'select', options: ['overview', 'results', 'activity', 'agents', 'auditor', 'custom-0'], description: '`props.selected`: the open tab\'s id' },
    label: { control: 'text', description: '`props.label`: the tablist\'s accessible name' },
  },
  args: { tabs: STANDARD.concat(CUSTOM), selected: 'overview', label: 'Track sections' },
  // the panel the tabs control sits under them, as on the page (aria-controls must name a real element)
  render: (args) => frame(`${window.VT.ui.tabsBar(args)}<div role="tabpanel" id="vt-tabpanel" aria-labelledby="vt-tab-${args.selected}" class="pg-p faint">The ${args.selected} panel.</div>`),
};

export const Default = {
  play: async ({ canvasElement, args }) => {
    const list = canvasElement.querySelector('[role="tablist"]');
    await expect(list.getAttribute('aria-label')).toBe(args.label);
    await expect(tabs(canvasElement).map((b) => b.dataset.id)).toEqual(args.tabs.map((t) => t.id));
    // one Tab stop: the selected tab only
    await expect(tabs(canvasElement).filter((b) => b.tabIndex === 0).map((b) => b.dataset.id)).toEqual([args.selected]);
    await expect(canvasElement.querySelector('[aria-selected="true"]').classList.contains('on')).toBe(true);
    await expect(canvasElement.querySelector('[data-id="agents"] .faint').textContent).toBe('2 live');
    await expect(canvasElement.querySelector('.pg-tab-custom').title).toBe(CUSTOM[0].title);
  },
};
export const CustomSelected = { name: 'Custom tab selected', args: { selected: 'custom-0' } };
/** No count known yet (the track document has not arrived): the note is empty, never a guessed 0. */
export const NotMeasured = {
  name: 'Not measured (no counts yet)',
  args: { tabs: STANDARD.map((t) => (t.note ? Object.assign({}, t, { note: '' }) : t)) },
  play: async ({ canvasElement }) => { await expect(canvasElement.querySelector('[data-id="auditor"]').textContent).toBe('Auditor '); },
};
/** The closest honest input to "stale": a track with no vibe-kpi has no Results tab at all. */
export const Stale = { name: 'Stale (no Results)', args: { tabs: STANDARD.filter((t) => t.id !== 'results') } };
/** Six custom tabs with 40-character titles, the most a note may declare: a custom title past 22 characters ends in an
    explicit ellipsis (tabs.css), its file on hover; the standard tabs are never cut. */
export const LongText = {
  name: 'Long text',
  args: { tabs: STANDARD.concat(Array.from({ length: 6 }, (_, i) => ({ id: `custom-${i}`, label: `Tab ${i + 1} with a title forty chars long`.slice(0, 40), title: `/home/fix/tabs/t${i}.html`, custom: true }))) },
  play: async ({ canvasElement }) => {
    for (const b of tabs(canvasElement)) {
      if (b.classList.contains('pg-tab-custom')) await expect(getComputedStyle(b).textOverflow).toBe('ellipsis');
      else await expect(b.scrollWidth).toBeLessThanOrEqual(b.clientWidth + 1);
    }
  },
};
export const Phone = { name: 'Phone · 390', ...PHONE };

/** PEP 0019 §6: Overview · Spec · Feedback · Iterations lead and the rest go under "More ▾", a tab that opens a menu
 *  (aria-haspopup); the open one of them also shows in the list, so the reader sees where they are. Axe runs at 'error'
 *  on the list and the open menu. */
const FOUR = [{ id: 'overview', label: 'Overview' }, { id: 'spec', label: 'Spec', note: '4/7' }, { id: 'feedback', label: 'Feedback', note: '3' },
  { id: 'iterations', label: 'Iterations', note: '9' }];
const REST = STANDARD.filter((t) => t.id !== 'overview').concat(CUSTOM).map((t) => Object.assign({}, t, { more: true }));
export const WithMore = {
  name: 'With More ▾ (menu open)',
  args: { tabs: FOUR.concat(REST), selected: 'agents', menuOpen: true },
  play: async ({ canvasElement }) => {
    await expect(tabs(canvasElement).map((b) => b.dataset.id)).toEqual(['overview', 'spec', 'feedback', 'iterations', 'agents', 'pgmore']);
    const more = canvasElement.querySelector('[data-testid="vt-track-more"]');
    await expect([more.getAttribute('aria-haspopup'), more.getAttribute('aria-expanded'), more.getAttribute('aria-selected')]).toEqual(['menu', 'true', 'false']);
    const items = [...canvasElement.querySelectorAll('[role="menu"] [role="menuitem"]')];
    await expect(items.map((b) => b.dataset.id)).toEqual(['results', 'activity', 'agents', 'auditor', 'custom-0']);
    await expect(items.find((b) => b.dataset.id === 'agents').getAttribute('aria-current')).toBe('page');
    // one Tab stop still: the selected tab
    await expect(tabs(canvasElement).filter((b) => b.tabIndex === 0).map((b) => b.dataset.id)).toEqual(['agents']);
  },
};
