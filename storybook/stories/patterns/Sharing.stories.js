// sidebar.js#VT.ui.sharePanel and the Share dialog (docs/VIEWS.md, "Sharing (new)", view-only in v1): which shares
// cover a track, each with its audience and include levels, and "View as" (the command that renders that export
// locally, `vt serve --as <share>`). The share list is vt serve's /shares.json (vibetracks/views/shares.py), which works
// out `covers`; the page only shows it. The story set carries the same answer (storybook/fixtures/bundle/shares.json).
import { expect } from 'storybook/test';
import { PART, frame } from '../_shared/parts.js';
import { page, derive, clone, until, HOME } from '../_shared/page.js';
import { PHONE } from '../_shared/layers.js';
import SHARES from '../../fixtures/bundle/shares.json';
// the page's other files, as index.html loads them (the page stories below render whole track pages)
import { cleanup } from './_tabs.js';

const covering = (id) => SHARES.shares.filter((s) => s.covers.includes(id));
const visible = (el) => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; };

export default {
  title: 'Patterns/Sharing',
  tags: ['autodocs'],
  parameters: { ...PART, docs: { description: { component: 'View-only sharing (PEP 0011 §4): a share is one file, shares/<id>.yaml in its space, showing an export of the tracks it lists to you, named people, a company domain or the public. '
    + 'This part lists the shares that cover one track, what each carries, and View as: the command that renders exactly that export on this machine. Nothing here changes a share. `VT.ui.sharePanel({ track, shares, problems, error })`.' } } },
  argTypes: {
    track: { control: 'select', options: ['t-claim', 'fixture-robotics', 'side-project'], description: 'The track (its covering shares come from the story bundle\'s shares.json)' },
    reading: { control: 'boolean', description: 'Story only: the share list still being read' },
  },
  args: { track: 't-claim', reading: false },
  beforeEach: cleanup,
  render: ({ track, reading }) => frame(window.VT.ui.sharePanel({ track: { id: track, title: track }, shares: reading ? null : covering(track), problems: SHARES.problems }), { area: 'track', width: 560 }),
};

/** t-claim is covered twice: by the owner's own share (under a named track) and by a public one (by name). */
export const Panel = {
  play: async ({ canvasElement }) => {
    const rows = [...canvasElement.querySelectorAll('[data-testid="vt-share-row"]')].filter(visible);
    await expect(rows.map((r) => r.dataset.shareId)).toEqual(covering('t-claim').map((s) => s.id));
    const pub = rows.find((r) => r.dataset.shareId === 'public');
    await expect(pub.querySelector('[data-testid="vt-share-audience"]').textContent).toBe('Public');
    await expect(pub.textContent).toMatch(/Covers this track by name/);
    await expect(rows.find((r) => r.dataset.shareId === 'me').textContent).toMatch(/under a named track \(subtree\)/);
    // View as is a command to copy, never a control that changes the share
    await expect(pub.querySelector('[data-testid="vt-share-viewas"]').dataset.text).toBe('vt serve --as public');
    await expect(pub.textContent).toMatch(/sessions none/);
  },
};
/** No share covers the track: said in words. */
export const NotShared = {
  name: 'Not shared',
  render: () => frame(window.VT.ui.sharePanel({ track: { id: 'x', title: 'x' }, shares: [] }), { area: 'track', width: 560 }),
  play: async ({ canvasElement }) => { await expect(visible(canvasElement.querySelector('[data-testid="vt-share-none"]'))).toBe(true); },
};
export const Reading = { args: { reading: true } };

// ------------------------------------------------------------------ on the page
const asShare = (set) => {
  const bundle = clone(set.bundle);
  bundle.audience = { kind: 'share', share: 'public', public: true };
  bundle.capabilities = {};
  return derive(set, { 'bundle.json': bundle }, 'as a share sees it');
};
/** The track page's Share button opens the dialog; it lists exactly the shares vt serve says cover the track. */
export const OnTheTrackPage = {
  name: 'On the track page',
  parameters: { ...HOME, layout: 'fullscreen' },
  render: (args, ctx) => page(ctx, { route: { name: 'track', id: 't-claim', query: {} } }),
  play: async ({ canvasElement }) => {
    const btn = await until(() => { const b = canvasElement.querySelector('[data-testid="vt-track-share"]'); return b && /Shared · 2/.test(b.textContent) ? b : null; }, 'the share list');
    btn.click();
    const dialog = await until(() => document.querySelector('[data-testid="vt-share"]'), 'the Share dialog');
    await expect(visible(dialog)).toBe(true);
    await expect([...dialog.querySelectorAll('[data-testid="vt-share-row"]')].map((r) => r.dataset.shareId)).toEqual(['me', 'public']);
  },
};
/** In a share's export there is no Share button, no ··· Share item, no Sharing in Settings (absent, not greyed). */
export const AbsentInAShare = {
  name: 'Absent in a share',
  parameters: { ...HOME, layout: 'fullscreen' },
  render: (args, ctx) => page(ctx, (set) => ({ set: asShare(set), route: { name: 'track', id: 't-claim', query: {} } })),
  play: async ({ canvasElement }) => {
    await until(() => canvasElement.querySelector('[data-testid="vt-track-page"]'), 'the page');
    await expect(canvasElement.querySelector('[data-testid="vt-track-share"]')).toBeNull();
  },
};
export const Phone = { name: 'Phone · 390', ...PHONE };
