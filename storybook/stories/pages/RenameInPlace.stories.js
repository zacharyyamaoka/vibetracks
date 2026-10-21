// rename.js: double-click a name to rename it, like Claude's sidebar. Esc cancels and sends nothing.
import { expect, userEvent } from 'storybook/test';
import { page, trackRoute, derive, clone, until, HOME } from '../_shared/page.js';
import { fetchLog } from '../../lib/home.js';
import { PAGE } from '../_shared/layers.js';

/** `renameAllowed` is the bundle's capabilities.rename (an export, or any bundle that does not grant it, turns it off:
 *  the affordance is absent, never greyed). */
function render({ renameAllowed, tab }, ctx) {
  return page(ctx, (set) => {
    const bundle = clone(set.bundle);
    bundle.capabilities = Object.assign({}, bundle.capabilities, { rename: renameAllowed });
    return { set: derive(set, { 'bundle.json': bundle }, renameAllowed ? 'rename on' : 'capabilities.rename = false'), route: trackRoute(set, { tab }), prefs: { trackTab: tab } };
  });
}
const titleOf = (root) => until(() => root.querySelector('h1[data-rename^="track:"]') || root.querySelector('[data-testid="vt-track-page"] h1'), 'the track title');

export default {
  title: 'Pages/Rename in place',
  tags: ['autodocs'],
  parameters: { ...PAGE.parameters, ...HOME, data: 'synthetic', docs: { ...HOME.docs, description: { component: 'Any track or project name renames in place: double-click it, the whole name is selected, Enter sends one '
    + 'act/set record (with the sha256 of the note it was read against, so the writer host refuses a stale edit), Esc cancels and sends nothing. A bundle that does not grant `rename` (an export) has no rename affordance at all. '
    + 'Pinned to the synthetic golden bundle.' } } },
  argTypes: {
    renameAllowed: { control: 'boolean', description: '`bundle.capabilities.rename`: false in an export' },
    tab: { control: 'inline-radio', options: ['overview', 'activity', 'agents', 'auditor'], description: 'The track page tab behind the title' },
  },
  args: { renameAllowed: true, tab: 'overview' },
  render,
};

export const DoubleClickThenEscape = {
  name: 'Double-click, then Esc',
  play: async ({ canvasElement }) => {
    const h1 = await until(() => canvasElement.querySelector('h1[data-rename^="track:"]'), 'the track title');
    const name = h1.textContent;
    h1.dispatchEvent(new MouseEvent('dblclick', { bubbles: true }));
    const input = await until(() => canvasElement.querySelector('[data-testid="vt-rename"]'), 'the rename input');
    // the whole name, exactly, all of it selected
    await expect(input.value).toBe(name);
    await expect([input.selectionStart, input.selectionEnd]).toEqual([0, name.length]);
    const before = fetchLog.filter((c) => c.method !== 'GET').length;
    await userEvent.keyboard('{Escape}');
    await until(() => !canvasElement.querySelector('[data-testid="vt-rename"]'), 'the input to close');
    await expect(fetchLog.filter((c) => c.method !== 'GET').length).toBe(before);
  },
};
/** A read-only host: double-click does nothing, nothing is sent. */
export const RenameOff = {
  name: 'Rename off (read-only host)',
  args: { renameAllowed: false },
  play: async ({ canvasElement }) => {
    const h1 = await titleOf(canvasElement);
    h1.dispatchEvent(new MouseEvent('dblclick', { bubbles: true }));
    await new Promise((r) => setTimeout(r, 120));
    await expect(canvasElement.querySelector('[data-testid="vt-rename"]')).toBeNull();
    await expect(fetchLog.filter((c) => c.method !== 'GET').length).toBe(0);
  },
};
