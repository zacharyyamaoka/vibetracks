// views.js: the Home ledger in its four views (Rows, Table, Board, Cards) and the Display popover, with the
// sidebar beside it, exactly as app.js renders the page.
import { expect } from 'storybook/test';
import { debugShot } from '../../lib/spec-debug.js';
import { page, HOME } from '../_shared/page.js';
import { PAGE, PHONE } from '../_shared/layers.js';

const tracksIn = () => window.VT.doc.tracks.length;   // state.json's tracks (a project is a top-level track)
/** The args are the viewer's Display settings (VT.S), the same object the home keeps in localStorage. */
const render = ({ view, group, order, tabset, subs, ended, display }, ctx) =>
  page(ctx, { route: { name: 'home' }, prefs: { view, group, order, tabset, subs, ended }, pop: display ? 'display' : null });

export default {
  title: 'Pages/Home',
  tags: ['autodocs'],
  parameters: { ...PAGE.parameters, ...HOME, docs: { ...HOME.docs, description: { component: 'The home: every track of every project in one ledger, ranked by what needs attention, with the sidebar beside it. '
    + 'Four views over the same document (Rows, Table, Board, Cards); Display chooses the view, grouping, order and which tracks show. '
    + 'Every word is derived by the backend from observed activity; a field it could not observe reads "unknown".' } } },
  argTypes: {
    view: { control: 'inline-radio', options: ['rows', 'table', 'board', 'cards'], description: 'VT.S.view' },
    group: { control: 'inline-radio', options: ['project', 'health', 'state', 'none'], description: 'VT.S.group: Grouping' },
    order: { control: 'inline-radio', options: ['attention', 'recent', 'name'], description: 'VT.S.order: attention ranks needs-you, error and stale first' },
    tabset: { control: 'inline-radio', options: ['active', 'done', 'all'], description: 'VT.S.tabset: active tracks, finished ones, or all' },
    subs: { control: 'boolean', description: 'VT.S.subs: list each track\'s sessions under it' },
    ended: { control: 'boolean', description: 'VT.S.ended: include ended sessions' },
    display: { control: 'boolean', description: 'The Display popover open' },
  },
  args: { view: 'rows', group: 'project', order: 'attention', tabset: 'all', subs: false, ended: false, display: false },
  render,
};

export const Rows = {
  tags: ['proves:VT-017', 'proves:VT-018'],
  parameters: { proves: { 'VT-017': 'Rows draws one row per track on one grid: every row\'s State cell starts at the same x', 'VT-018': 'The Rows view lists every track of the fixture' } },
  // debugShot: in a spec run's debug mode the story's screenshot goes to its test peek (storybook/lib/spec-debug.js)
  play: debugShot(async ({ canvasElement }) => {
    const rows = canvasElement.querySelectorAll('[data-testid="vt-home-track"]');
    await expect(rows.length).toBe(tracksIn());
    // one grid: every row's State cell starts on the same pixel column
    const lefts = new Set([...canvasElement.querySelectorAll('[data-testid="vt-home-track"] .c-state')].map((c) => Math.round(c.getBoundingClientRect().left)));
    await expect(lefts.size).toBe(1);
  }),
};
export const Table = { args: { view: 'table' } };
export const Board = {
  tags: ['proves:VT-018'],
  parameters: { proves: { 'VT-018': 'The Board view draws the board with its project lanes' } },
  args: { view: 'board' },
  play: async ({ canvasElement }) => {
    await expect(canvasElement.querySelector('[data-testid="vt-home-board"]')).not.toBeNull();
    await expect(canvasElement.querySelectorAll('[data-testid="vt-home-lane"]').length).toBeGreaterThan(0);
  },
};
export const Cards = { args: { view: 'cards' } };
/** The Display popover open over Rows (views.js#displayPop). */
export const DisplayPopover = {
  tags: ['proves:VT-018'],
  parameters: { proves: { 'VT-018': 'The Display button opens its popover over the page' } },
  name: 'Display popover',
  args: { display: true },
  play: async ({ canvasElement }) => {
    await expect(canvasElement.querySelector('[data-testid="vt-home-display"]')).not.toBeNull();
  },
};
/** Sessions listed under their tracks. */
export const WithSessions = { name: 'Rows with sessions', args: { subs: true } };
/** At 390 px the sidebar becomes a drawer behind the menu button. */
export const Phone = { name: 'Phone · 390', ...PHONE };
