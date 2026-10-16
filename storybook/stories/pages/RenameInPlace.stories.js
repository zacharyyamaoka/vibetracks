// rename.js: double-click a name to rename it, like Claude's sidebar. Esc cancels and sends nothing.
import { expect, userEvent } from 'storybook/test';
import { page, trackRoute, derive, clone, until, HOME } from '../_shared/page.js';
import { fetchLog } from '../../lib/home.js';
import { PAGE } from '../_shared/layers.js';

/** `renameAllowed` is the home document's capabilities.rename (a read-only host turns it off). */
function render({ renameAllowed, tab }, ctx) {
  return page(ctx, (set) => {
    const doc = clone(set.doc);
    doc.capabilities = Object.assign({}, doc.capabilities, { rename: renameAllowed });
    return { set: derive(set, { 'home.json': doc }, renameAllowed ? 'rename on' : 'capabilities.rename = false'), route: trackRoute(set, { tab }), prefs: { trackTab: tab } };
  });
}
const titleOf = (root) => until(() => root.querySelector('h1[data-rename^="track:"]') || root.querySelector('[data-testid="vt-track-page"] h1'), 'the track title');

export default {
  title: 'Pages/Rename in place',
  tags: ['autodocs'],
  parameters: { ...PAGE.parameters, ...HOME, data: 'synthetic', docs: { ...HOME.docs, description: { component: 'Any track or project name renames in place: double-click it, the whole name is selected, Enter saves (with the '
    + 'revision it was read at, so a stale write is refused), Esc cancels and sends nothing. A host that cannot write turns it off through `capabilities.rename`. '
    + 'Pinned to the synthetic set: revisions are only written by the r3 code.' } } },
  argTypes: {
    renameAllowed: { control: 'boolean', description: '`homeDoc.capabilities.rename`: false on a read-only host' },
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
