// sync.js#VT.ui.syncLine(status): the settings menu's one line about sync, a dot and a few words.
import { expect } from 'storybook/test';
import { COMPONENT, PHONE, figure } from '../_shared/layers.js';

const VT = () => window.VT;
const STATES = ['synced', 'syncing', 'offline', 'signed_out'];
const minutesAgo = (n) => new Date(Date.now() - n * 60000).toISOString();
/** What vt serve's /sync.json says in each state (core/sync.py), trimmed to what the line reads. */
const STATUS = {
  synced: { state: 'synced', text: 'Synced · 12:04', last_synced: minutesAgo(2) },
  syncing: { state: 'syncing', text: 'Syncing…', last_synced: minutesAgo(30) },
  offline: { state: 'offline', text: 'Offline · last synced 11:50 · could not reach vibetracks.dev', last_synced: minutesAgo(14) },
  signed_out: { state: 'signed_out', text: 'Sign in to sync', last_synced: null },
};
/** The line sits in the settings menu's rows; `.menu` is fixed on the page, so the story lays it out in flow. */
const inMenu = (status) => `<div class="menu" style="position:static;box-shadow:none;min-width:0;width:100%;max-width:268px">${VT().ui.syncLine(status)}</div>`;

export default {
  title: 'Components/Sync line',
  tags: ['autodocs'],
  ...COMPONENT,
  parameters: {
    ...COMPONENT.parameters,
    docs: { description: { component: 'One line of the settings menu\'s Sync section: a status dot and the words for the four states of `/sync.json`: '
      + '"Synced · 2 min ago", "Syncing…", "Offline · last synced 14 min ago" and "Sign in to sync". Offline is the warning glyph and carries the first error in its hover; '
      + 'signed out waits on you (amber). Nothing renders for a missing status. `VT.ui.syncLine(status)` returns an HTML string.' } },
  },
  argTypes: {
    state: { control: 'select', options: STATES, description: '`status.state` of sync.json', table: { type: { summary: STATES.join(' | ') } } },
  },
  args: { state: 'synced' },
  render: ({ state }) => figure('The Sync line, as the settings menu prints it', inMenu(STATUS[state])),
};

export const Default = {
  play: async ({ canvasElement }) => {
    const line = canvasElement.querySelector('[data-testid="vt-sync-line"]');
    await expect(line.dataset.state).toBe('synced');
    await expect(line.textContent.trim()).toMatch(/^Synced · 2 min ago$/);
  },
};

/** Working now: the blinking grey dot, no time. */
export const Syncing = {
  args: { state: 'syncing' },
  play: async ({ canvasElement }) => {
    await expect(canvasElement.querySelector('[data-testid="vt-sync-line"]').textContent.trim()).toBe('Syncing…');
    await expect(canvasElement.querySelector('[data-dot="running"]')).not.toBeNull();
  },
};

/** The last pass failed: a warning glyph, when it last worked, and the first error in the hover. */
export const Offline = {
  args: { state: 'offline' },
  play: async ({ canvasElement }) => {
    const line = canvasElement.querySelector('[data-testid="vt-sync-line"]');
    await expect(line.textContent.trim()).toBe('Offline · last synced 14 min ago');
    await expect(line.querySelector('.ell').getAttribute('title')).toMatch(/could not reach vibetracks\.dev/);
    await expect(line.querySelector('[data-dot="error"] svg')).not.toBeNull();
  },
};

/** Not signed in (or revoked): amber, because it waits on the person. */
export const SignedOut = {
  name: 'Signed out',
  args: { state: 'signed_out' },
  play: async ({ canvasElement }) => {
    await expect(canvasElement.querySelector('[data-testid="vt-sync-line"]').textContent.trim()).toBe('Sign in to sync');
    await expect(canvasElement.querySelector('[data-dot="awaiting"]')).not.toBeNull();
  },
};

/** No status read yet (or a share's page): nothing at all, never a guessed "Synced". */
export const NotMeasured = {
  name: 'Not measured',
  render: () => figure('No status', `${VT().ui.syncLine(null) || '<span class="grey" data-testid="sb-none">nothing rendered (no status)</span>'}`),
  play: async ({ canvasElement }) => {
    await expect(canvasElement.querySelector('[data-testid="vt-sync-line"]')).toBeNull();
    await expect(canvasElement.querySelector('[data-testid="sb-none"]')).not.toBeNull();
  },
};

/** Every state in the order a day goes: a long error stays on one line with an ellipsis. */
export const EveryState = {
  name: 'Every state',
  args: { states: STATES },
  argTypes: { states: { control: 'check', options: STATES, description: 'Story only: the states to lay out' }, state: { table: { disable: true } } },
  render: ({ states }) => figure(`${states.length} states`, states.map((s) => inMenu(STATUS[s])).join('')),
  play: async ({ canvasElement, args }) => {
    const lines = [...canvasElement.querySelectorAll('[data-testid="vt-sync-line"]')];
    await expect(lines.map((l) => l.dataset.state)).toEqual(args.states);
  },
};

export const LongText = {
  name: 'Long text',
  args: { state: 'offline' },
  parameters: { stageWidth: '200px' },
};

export const Phone = { name: 'Phone · 390', ...PHONE, args: { states: STATES }, render: EveryState.render };
