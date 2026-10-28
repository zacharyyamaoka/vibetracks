// The owner's view online (PEP 0011b, "The owner's view online", 2026-10-27; Zach: "I should be able to like login to
// vibetracks.dev into my account and see what I see locally"): the owner bundle its machine put online, drawn by the
// same page, with the two changes the copy carries in bundle.json (vibetracks/core/online.py): capabilities {} and
// online {host, name}. vibetracks.dev's account.js also hands the page the other machines' copies (VT.B.also) and the
// signed-in person (VT.B.person). What must hold, each measured on the page:
// - display only: no control without a capability (New track, Rename, Share), and none of a machine's own parts (the
//   settings menu's Sync section);
// - the freshness line says where the view came from: "as of …, from ws", the other machines it heard from, and any
//   other machine's copy online;
// - a host-local file is "on ws only" (the machine that holds it), never "on this machine only";
// - the sidebar's account button names the signed-in person.
import { expect } from 'storybook/test';
import { page, derive, clone, until, HOME } from '../_shared/page.js';
import { PAGE } from '../_shared/layers.js';
// the track page's parts as the live page has them (the README, the KPI chart, the tabs): TrackPolishViews' way
import { cleanup } from '../patterns/_tabs.js';

const WS = 'b55e9683-7854-4121-a56a-9bae7c3ab1da';
const TRACK = 't-claim';
const KEY = { readme: 'f/local/0123456789abcdef', report: 'f/local/fedcba9876543210' };
const text = (el) => (el ? el.textContent.replace(/\s+/g, ' ').trim() : '');
const seams = (also, person) => { const B = window.VT.B; B.also = also; B.person = person; };

/** The synthetic set as its online copy: bundle.json told where it is shown (and, for the track, its README and a
 *  report declared {local}). */
function online(set, localRefs) {
  const bundle = clone(set.get('bundle.json'));
  bundle.capabilities = {};
  bundle.online = { host: WS, name: 'ws' };
  const files = { 'bundle.json': bundle };
  const extra = {};
  if (localRefs) {
    const f = clone(set.get(`tracks/${TRACK}.json`));
    f.refs = Object.assign({}, f.refs, { readme: KEY.readme, reports: [KEY.report] });
    f.refs.names = { [KEY.readme]: 'README.md', [KEY.report]: 'roadmap-2026-10-04.html' };
    files[`tracks/${TRACK}.json`] = f;
    extra[KEY.readme] = '# A local README\n\nOn its machine only.\n';
    extra[KEY.report] = '<!doctype html><title>r</title><p>a report</p>';
  }
  return derive(set, files, 'the online copy: capabilities {}, online {host, name: ws}', extra);
}
const at = (route, opts = {}) => (args, ctx) => {
  // a fresh route each render (TrackPolishViews' rule): the iframe's hash from another story must not pick the page
  try { history.replaceState(null, '', location.pathname + location.search); } catch (e) { /* ok */ }
  seams([{ name: 'mac', at: '2026-10-09T18:30:00Z' }], { name: 'Sam Owner', email: 'owner@example.com' });
  return page(ctx, (set) => Object.assign({ set: online(set, opts.localRefs), route: clone(route) }, opts.pop ? { pop: opts.pop } : {}));
};

export default {
  title: 'Pages/Owner view online',
  tags: ['autodocs'],
  parameters: { ...PAGE.parameters, ...HOME, data: 'synthetic', docs: { ...HOME.docs, description: { component: 'vibetracks.dev, signed in: the owner bundle the machine that writes your home space put online, drawn by the same page. '
    + 'The copy carries no capability (display only) and names its machine; the page then draws no control and none of a machine\'s own parts, says "as of …, from ws", and "on ws only" for a host-local file.' } } },
  // WHY reset: the seams are the host's (account.js); no other story may inherit them
  beforeEach: () => { const undo = cleanup(); return () => { seams([], null); undo(); }; },
};

export const Home = {
  name: 'Home · as of …, from its machine, display only',
  render: at({ name: 'home' }),
  play: async ({ canvasElement }) => {
    const line = await until(() => canvasElement.querySelector('[data-testid="vt-home-freshness"]'), 'the freshness line');
    await expect(text(line)).toMatch(/^as of .+, from ws · laptop as of .+ · also from mac, sent .+$/);
    await expect(text(line)).not.toMatch(/computed on/);
    await expect(canvasElement.querySelectorAll('[data-testid="vt-home-track"]').length).toBeGreaterThan(5);
    await expect(canvasElement.querySelector('[data-testid="vt-side-newtrack"]')).toBeNull();
    await expect(text(canvasElement.querySelector('[data-testid="vt-home-account"] .who'))).toBe('Sam');
  },
};

export const SettingsMenu = {
  name: 'Settings menu · no machine\'s Sync section',
  render: at({ name: 'home' }, { pop: 'acct' }),
  play: async ({ canvasElement }) => {
    await until(() => canvasElement.querySelector('[data-testid="vt-home-freshness"]'), 'the page');
    await until(() => document.querySelector('[data-testid="vt-home-settings"]'), 'the settings menu');
    await expect(document.querySelector('[data-testid="vt-sync-line"]')).toBeNull();
    await expect(document.querySelector('[data-testid="vt-sync-signin"]')).toBeNull();
    await expect(document.querySelector('[data-testid="vt-settings-share"]')).toBeNull();
  },
};

export const Track = {
  name: 'Track · display only, a host-local file "on ws only"',
  render: at({ name: 'track', id: TRACK, query: {} }, { localRefs: true }),
  play: async ({ canvasElement }) => {
    const VT = window.VT;
    const src = await until(() => canvasElement.querySelector('[data-testid="vt-readme"] .vt-rd-src'), 'the README head');
    await expect(text(src)).toBe('README.md · on ws only');
    await expect(canvasElement.querySelector('[data-testid="vt-track-share"]')).toBeNull();
    await expect(VT.B.can('rename')).toBe(false);
    VT.actions.pgtab({ dataset: { id: 'reports' } }); VT.render();
    const row = await until(() => canvasElement.querySelector('[data-testid="vt-report"]'), 'the report row');
    await expect(text(row)).toContain('on ws only');
    await expect(text(row)).not.toContain('this machine');
  },
};
