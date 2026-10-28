// The sidebar's account button on a machine (vt serve), read from /sync.json. Zach, 2026-10-28: "Before vibe tracks is
// singed in. it shouldn't show an account name. it should just be like generic: You need to sign in to get like more
// features". What must hold, measured on the page:
// - signed out: a generic person and "Sign in", no name (not the repo owner's, not a stale user left in sync.json);
//   the menu says what signing in gives you, above its Sign in button;
// - signed in: the button names the signed-in account (sync.json's user).
import { expect } from 'storybook/test';
import { page, until, HOME } from '../_shared/page.js';
import { PAGE } from '../_shared/layers.js';

const text = (el) => (el ? el.textContent.replace(/\s+/g, ' ').trim() : '');
const SYNC = {
  signed_out: { schema: 'vt-sync-status/1', state: 'signed_out', text: 'Sign in to sync', user: 'stale@example.com', spaces: {}, login: null },
  signed_in: { schema: 'vt-sync-status/1', state: 'synced', text: 'Synced', user: 'sam.owner@example.com', last_synced: '2026-10-28T15:00:00Z', spaces: {}, login: null },
};
let current = null;
const before = window.fetch.bind(window);
window.fetch = (input, init) => {
  const url = typeof input === 'string' ? input : input && input.url;
  if (!current || !/(^|\/)sync\.json$/.test(url || '')) return before(input, init);
  return Promise.resolve(new Response(JSON.stringify(current), { status: 200, headers: { 'Content-Type': 'application/json' } }));
};
const at = (state, pop) => (args, ctx) => {
  current = SYNC[state];
  if (window.VT && window.VT.ui.syncForget) window.VT.ui.syncForget();   // the last story's sync.json must not answer
  return page(ctx, { route: { name: 'home' }, pop: pop || null });
};

export default {
  title: 'Pages/Account button',
  parameters: { ...PAGE.parameters, ...HOME, data: 'synthetic' },
  beforeEach: () => () => { current = null; },
};

export const SignedOut = {
  name: 'Signed out · generic, never a name',
  render: at('signed_out', 'acct'),
  play: async ({ canvasElement }) => {
    const pitch = await until(() => canvasElement.querySelector('[data-testid="vt-sync-pitch"]'), 'the sign-in pitch');
    const button = canvasElement.querySelector('[data-testid="vt-home-account"]');
    await expect(text(button)).toBe('Sign in');
    await expect(button.querySelector('.av.anon svg')).not.toBeNull();
    await expect(text(button)).not.toMatch(/Zach|stale/);
    await expect(text(pitch)).toMatch(/vibetracks\.dev/);
    await expect(canvasElement.querySelector('[data-testid="vt-sync-signin"]')).not.toBeNull();
  },
};

export const SignedIn = {
  name: 'Signed in · names the account',
  render: at('signed_in'),
  play: async ({ canvasElement }) => {
    const who = await until(() => {
      const el = canvasElement.querySelector('[data-testid="vt-home-account"] .who');
      return el && text(el) === 'sam.owner' ? el : null;
    }, 'the signed-in name');
    await expect(text(who)).toBe('sam.owner');
    await expect(canvasElement.querySelector('[data-testid="vt-home-account"] .av.anon')).toBeNull();
  },
};
