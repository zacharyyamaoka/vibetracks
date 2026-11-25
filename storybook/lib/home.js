// The story harness for the Vibe Tracks page's REAL parts (vibetracks/home/static, loaded unchanged by preview.js).
//
// The page reads a BUNDLE (PEP 0011 §6; vibetracks/home/static/bundle.js): bundle.json -> state.json ->
// tracks/<id>.json -> refs. A story picks a fixture set (the committed synthetic bundle, storybook/fixtures/bundle: vt
// state over fixtures/spaces at the fixture clock, i.e. the golden fixtures/expected/bundle plus the timeline and KPI
// slices the golden leaves unpinned, and vt serve's shares.json (scripts/make_bundle.py); with the spaces its refs point
// into, fixtures/spaces; or a real owner bundle copied into the gitignored fixtures/real/), hands it to the page's own data layer (VT.B.use, VT.B.provideTrack, VT.B.source for refs) and
// renders the page the way app.js does. Nothing is re-implemented: every byte of markup comes from the page's own render
// functions, and every write (POST act/<verb>) is answered here with a refusal and logged, never sent.
//
// WHY render() and wire() mirror app.js instead of loading it: app.js boots once per page load (it grabs #vt-home,
// starts a 10 s poll of bundle.json and installs document listeners), and a story must mount many times in one iframe.
// The two functions below copy app.js's VT.render body and its click delegation, nothing else; if app.js changes
// either, change them here too (tests/browser/views_capabilities.mjs stays the ruler for the live page).
import MockDate from 'mockdate';

// ------------------------------------------------------------------ the fixture sets
const rel = (key, marker) => key.slice(key.indexOf(marker) + marker.length);
/** {bundle path: document} for a bundle folder's JSON files. */
const bundleFiles = (mods, marker) => Object.fromEntries(Object.entries(mods).map(([k, v]) => [rel(k, marker), v]));
/** {f/<space>/<self|host>/<path>: value} for a spaces folder's files (a peer's copy under hosts/<host>/ too). */
function spaceFiles(mods, marker) {
  const out = {};
  for (const [k, v] of Object.entries(mods)) {
    const [space, ...rest] = rel(k, marker).split('/');
    out[`f/${space}/self/${rest.join('/')}`] = v;
    if (rest[0] === 'hosts' && rest.length > 2) out[`f/${space}/${rest[1]}/${rest.slice(2).join('/')}`] = v;
  }
  return out;
}
// WHY every glob below is spelled out: Vite reads import.meta.glob patterns as literals at build time (no template).
function makeSet(name, bundleMods, textMods, urlMods, bundleMarker, spaceMarker) {
  const files = bundleFiles(bundleMods, bundleMarker);
  if (!files['bundle.json'] || !files['state.json']) return null;
  return { name, files, text: spaceFiles(textMods, spaceMarker), urls: spaceFiles(urlMods, spaceMarker) };
}
const SETS = {
  synthetic: makeSet('synthetic',
    import.meta.glob('../fixtures/bundle/**/*.json', { eager: true, import: 'default' }),
    import.meta.glob('../../fixtures/spaces/**/*.{md,json,jsonl,html,yaml,yml,txt,csv}', { eager: true, query: '?raw', import: 'default' }),
    import.meta.glob('../../fixtures/spaces/**/*.{png,jpg,jpeg,webp,gif,svg,mp4,webm}', { eager: true, query: '?url', import: 'default' }),
    '/fixtures/bundle/', '/fixtures/spaces/'),
  // VT-076: vt state over fixtures/lines (one track whose KPIs draw several lines in one chart), committed like the
  // synthetic set; a story pins it with parameters.data 'lines'
  lines: makeSet('lines',
    import.meta.glob('../fixtures/bundle-lines/**/*.json', { eager: true, import: 'default' }),
    import.meta.glob('../../fixtures/lines/spaces/**/*.{md,json,jsonl,html,yaml,yml,txt,csv}', { eager: true, query: '?raw', import: 'default' }),
    import.meta.glob('../../fixtures/lines/spaces/**/*.{png,jpg,jpeg,webp,gif,svg,mp4,webm}', { eager: true, query: '?url', import: 'default' }),
    '/fixtures/bundle-lines/', '/fixtures/lines/spaces/'),
  // PEP 0016: vt state over fixtures/issues (one track with an issue of every kind and state, two agents' leases),
  // committed like the synthetic set; a story pins it with parameters.data 'issues'
  issues: makeSet('issues',
    import.meta.glob('../fixtures/bundle-issues/**/*.json', { eager: true, import: 'default' }),
    import.meta.glob('../../fixtures/issues/spaces/**/*.{md,json,jsonl,html,yaml,yml,txt,csv}', { eager: true, query: '?raw', import: 'default' }),
    import.meta.glob('../../fixtures/issues/spaces/**/*.{png,jpg,jpeg,webp,gif,svg,mp4,webm}', { eager: true, query: '?url', import: 'default' }),
    '/fixtures/bundle-issues/', '/fixtures/issues/spaces/'),
  // PEP 0018: vt state over fixtures/feedback (the issues space with a person's and an agent's feedback rows); a story
  // pins it with parameters.data 'feedback'
  feedback: makeSet('feedback',
    import.meta.glob('../fixtures/bundle-feedback/**/*.json', { eager: true, import: 'default' }),
    import.meta.glob('../../fixtures/feedback/spaces/**/*.{md,json,jsonl,html,yaml,yml,txt,csv}', { eager: true, query: '?raw', import: 'default' }),
    import.meta.glob('../../fixtures/feedback/spaces/**/*.{png,jpg,jpeg,webp,gif,svg,mp4,webm}', { eager: true, query: '?url', import: 'default' }),
    '/fixtures/bundle-feedback/', '/fixtures/feedback/spaces/'),
  // PEP 0019: vt state over fixtures/iterations (a spec item of every verb and method, feedback that became items,
  // iterations of every source and verdict); a story pins it with parameters.data 'iterations'
  iterations: makeSet('iterations',
    import.meta.glob('../fixtures/bundle-iterations/**/*.json', { eager: true, import: 'default' }),
    import.meta.glob('../../fixtures/iterations/spaces/**/*.{md,json,jsonl,html,yaml,yml,txt,csv}', { eager: true, query: '?raw', import: 'default' }),
    import.meta.glob('../../fixtures/iterations/spaces/**/*.{png,jpg,jpeg,webp,gif,svg,mp4,webm}', { eager: true, query: '?url', import: 'default' }),
    '/fixtures/bundle-iterations/', '/fixtures/iterations/spaces/'),
  // vt state over fixtures/hist (a bench and the app's own live timings: a KPI's distribution, a producer's group, a
  // write that is no activity); a story pins it with parameters.data 'hist'
  hist: makeSet('hist',
    import.meta.glob('../fixtures/bundle-hist/**/*.json', { eager: true, import: 'default' }),
    import.meta.glob('../../fixtures/hist/spaces/**/*.{md,json,jsonl,html,yaml,yml,txt,csv}', { eager: true, query: '?raw', import: 'default' }),
    import.meta.glob('../../fixtures/hist/spaces/**/*.{png,jpg,jpeg,webp,gif,svg,mp4,webm}', { eager: true, query: '?url', import: 'default' }),
    '/fixtures/bundle-hist/', '/fixtures/hist/spaces/'),
  // a real owner bundle (~/.vibetracks/bundle) and its spaces, copied by hand into the gitignored fixtures/real/
  real: makeSet('real',
    import.meta.glob('../fixtures/real/bundle/**/*.json', { eager: true, import: 'default' }),
    import.meta.glob('../fixtures/real/spaces/**/*.{md,json,jsonl,html,yaml,yml,txt,csv}', { eager: true, query: '?raw', import: 'default' }),
    import.meta.glob('../fixtures/real/spaces/**/*.{png,jpg,jpeg,webp,gif,svg,mp4,webm}', { eager: true, query: '?url', import: 'default' }),
    '/real/bundle/', '/real/spaces/'),
};

/** The fixture set a story uses: the toolbar's choice, falling back to synthetic when no real bundle exists. */
export function fixtureSet(globals) {
  // VITE_VT_SB_DATA=synthetic runs everything on the committed set, as a fresh clone would (no real capture).
  const forced = import.meta.env && import.meta.env.VITE_VT_SB_DATA;
  // WHY 'lines' and 'issues' win over the forced set: each is committed synthetic data too, and a story that pins it
  // has no other
  const pinned = globals && ['lines', 'issues', 'feedback', 'iterations', 'hist'].includes(globals.data) ? globals.data : null;
  const want = pinned || forced || (globals && globals.data) || 'real';
  const base = pinned && SETS[pinned] ? SETS[pinned] : want === 'real' && SETS.real ? SETS.real : SETS.synthetic;
  return withGet(Object.assign({}, base, {
    wanted: want,
    label: base.name === 'real'
      ? `real owner bundle · ${base.files['bundle.json'].generated_at}`
      : base.name === 'lines' ? 'synthetic lines bundle (vt state over fixtures/lines: storybook/fixtures/bundle-lines)'
        : base.name === 'issues' ? 'synthetic issues bundle (vt state over fixtures/issues: storybook/fixtures/bundle-issues)'
        : base.name === 'feedback' ? 'synthetic feedback bundle (vt state over fixtures/feedback: storybook/fixtures/bundle-feedback)'
        : base.name === 'iterations' ? 'synthetic iterations bundle (vt state over fixtures/iterations: storybook/fixtures/bundle-iterations)'
        : base.name === 'hist' ? 'synthetic histogram bundle (vt state over fixtures/hist: storybook/fixtures/bundle-hist)'
        : `synthetic bundle (vt state over fixtures/spaces: storybook/fixtures/bundle)${want === 'real' ? ' · no real bundle in fixtures/real' : ''}`,
  }));
}
export const hasReal = () => !!SETS.real;
/** A set's accessors: its state.json (`doc`), its bundle.json, and any bundle or space file by its path. */
function withGet(set) {
  set.doc = set.files['state.json'];
  set.bundle = set.files['bundle.json'];
  set.get = (path) => (Object.prototype.hasOwnProperty.call(set.files, path) ? set.files[path] : Object.prototype.hasOwnProperty.call(set.text, path) ? set.text[path] : null);
  return set;
}

// ------------------------------------------------------------------ the page's data layer, answered from the set
let current = null;                 // the fixture set the mounted story reads
export const fetchLog = [];         // every write the page tried (act/<verb>): a write is never sent from a story
const TYPES = { md: 'text/markdown', json: 'application/json', jsonl: 'application/x-ndjson', html: 'text/html', yaml: 'text/plain',
  yml: 'text/plain', txt: 'text/plain', csv: 'text/csv' };
const typeOf = (path) => TYPES[(path.split('.').pop() || '').toLowerCase()] || 'text/plain';
const blobs = new Map();
/** A blob: URL for a ref's body: an <iframe> (a custom tab) or an <img> cannot be answered by a fetch shim. */
function urlFor(path) {
  if (!current) return null;
  if (Object.prototype.hasOwnProperty.call(current.urls, path)) return current.urls[path];
  const body = Object.prototype.hasOwnProperty.call(current.text, path) ? current.text[path]
    : Object.prototype.hasOwnProperty.call(current.files, path) ? JSON.stringify(current.files[path]) : null;
  if (body == null) return null;
  const key = `${current.name}\u0000${path}`;
  if (!blobs.has(key)) blobs.set(key, URL.createObjectURL(new Blob([body], { type: typeOf(path) })));
  return blobs.get(key);
}
function respond(status, body, type) {
  return Promise.resolve(new Response(typeof body === 'string' ? body : JSON.stringify(body), { status, headers: { 'Content-Type': type || 'application/json' } }));
}
function source({ path }) {
  const set = current;
  if (!set) return respond(404, { error: 'no fixture mounted' });
  if (Object.prototype.hasOwnProperty.call(set.files, path)) {
    const body = set.files[path];
    return body == null ? respond(404, { error: `no ${path} in the ${set.name} set` }) : respond(200, body);
  }
  if (Object.prototype.hasOwnProperty.call(set.text, path)) return respond(200, set.text[path], typeOf(path));
  if (Object.prototype.hasOwnProperty.call(set.urls, path)) return fetch(set.urls[path]);
  return respond(404, { error: `no ${path} in the ${set.name} set` });
}
/** Hands the set to the page's data layer: the bundle, its state, every track file, and refs through `source`. */
function useSet(set) {
  const VT = window.VT;
  current = set;
  VT.B.source = source;
  VT.B.urlFor = urlFor;
  VT.B.actHook = (verb, body) => {
    fetchLog.push({ url: `act/${verb}`, method: 'POST', body });
    return Promise.resolve({ ok: false, status: 501, body: { error: 'storybook: writes are never sent from a story' } });
  };
  VT.B.use(set.bundle, set.doc);
  for (const [path, doc] of Object.entries(set.files)) {
    const m = /^tracks\/(.+)\.json$/.exec(path);
    if (m && doc) VT.B.provideTrack(m[1], doc);
  }
  VT.doc = set.doc;
  window.__vtHomeDoc = set.doc;
  VT.error = null;
  VT.fetchedAt = Date.parse(set.bundle.generated_at);
}

// ------------------------------------------------------------------ mount
let mounted = null;   // { root, opts }

function freshUI(prefs, theme) {
  const VT = window.VT;
  const d = JSON.parse(JSON.stringify(VT.DEFAULTS));
  for (const k of Object.keys(VT.S)) delete VT.S[k];
  // WHY in place: views.js and track.js captured `const S = VT.S` when they loaded.
  Object.assign(VT.S, d, prefs || {}, { theme: theme || 'dark' });
}

/** app.js's VT.render, into a story root (see the WHY at the top). */
function render() {
  if (!mounted) return;
  const VT = window.VT;
  const { root, opts } = mounted;
  const focused = document.activeElement;
  if (VT.editing && focused && focused.dataset && focused.dataset.testid === 'vt-rename') return;
  const r = VT.route;
  const area = VT.pages[r.name] || VT.pages.home;
  const title = area.title && VT.doc ? area.title(r) : 'Tracks';
  const sidebar = opts.sidebar === false ? '' : VT.pages.sidebar.render(r);
  root.className = 'vlm' + (VT.drawer ? ' drawer' : '');
  root.dataset.route = r.name;
  root.dataset.audience = VT.B.bundle && VT.B.bundle.audience ? VT.B.bundle.audience.kind : '';
  const kept = VT.keptOpen ? VT.keptOpen(root) : null, held = VT.keptFocus ? VT.keptFocus(root) : null;
  const place = VT.readerPlace ? VT.readerPlace(root.querySelector('main')) : [];
  root.innerHTML =`${sidebar}<div class="scrim" data-act="drawer"></div><main class="main" data-area="${VT.esc(r.name)}">`
    + `<div class="topbar"><button class="btn icon" data-testid="vt-home-menu" data-act="drawer" aria-label="Open the sidebar">${VT.ui.icon({ name: 'menu' })}</button><b class="ell">${VT.esc(title)}</b></div>`
    + `${area.render(r)}${VT.doc && VT.pop && area.popover ? area.popover(VT.pop, r) : ''}</main>`
    + `${VT.doc && VT.pages.sidebar && VT.pages.sidebar.overlay ? VT.pages.sidebar.overlay(VT.pop) : ''}`
    + `${VT.toastMsg ? `<div class="toast" role="status">${VT.esc(VT.toastMsg)}</div>` : ''}`;
  if (VT.reopen) VT.reopen(root, kept);
  if (VT.refocus) VT.refocus(root, held);
  root.dataset.ready = '1';
  if (area.after) area.after(root.querySelector('main'), r);
  if (VT.keepPlace) VT.keepPlace(root.querySelector('main'), place);
}

/** app.js's click delegation (see the WHY at the top). */
function wire(root) {
  root.addEventListener('click', (ev) => {
    const VT = window.VT;
    const el = ev.target.closest('[data-act]');
    if (el && root.contains(el)) {
      if (el.tagName === 'A' && el.getAttribute('href') && !el.dataset.force) { VT.drawer = false; return; }
      const link = ev.target.closest('a[href]');
      if (link && link !== el && el.contains(link)) { VT.drawer = false; VT.pop = null; return; }
      const fn = VT.actions[el.dataset.act];
      const keepPop = el.closest('[data-pop]') || el.dataset.act === 'pop';
      if (!keepPop) VT.pop = null;
      if (fn) {
        const again = fn(el, ev);
        ev.stopPropagation();
        if (el.tagName === 'A' || el.tagName === 'BUTTON') ev.preventDefault();
        if (again !== false) VT.render();
      }
      return;
    }
    const a = ev.target.closest('a[href^="#"]');
    if (a) { ev.preventDefault(); VT.drawer = false; VT.pop = null; go(a.getAttribute('href')); return; }
    if (VT.pop && !ev.target.closest('[data-pop]')) { VT.pop = null; VT.render(); }
  });
}
/** A link inside a story navigates the story's page (the iframe's own hash is Storybook's). */
function go(hash) {
  const VT = window.VT;
  const to = VT.canonicalHash(hash) || hash;   // an old link becomes the page's own, as app.js's hashchange does
  VT.route = VT.routeOf(to);
  // WHY the frame's hash too when a side peek is involved: the peek's stack lives in location.hash (vt-peek.js), so a
  // link that opens one (a headline read in a sub-track) or leaves one must move it, as the page's own navigation does
  const peeked = !!VT.route.query.peek || /[?&]peek=/.test(location.hash);
  if (peeked) {
    try { history.replaceState(null, '', `${location.pathname}${location.search}${to}`); } catch (e) { /* ok */ }
  }
  const area = VT.pages[VT.route.name];
  if (area && area.enter) area.enter(VT.route);
  VT.render();
  if (peeked && VT.peek) VT.peek.sync();   // vt-peek.js's own hashchange listener, which replaceState does not fire
}
document.addEventListener('keydown', (ev) => {
  const VT = window.VT;
  if (!mounted || !VT.doc) return;
  if (ev.target.closest && ev.target.closest('input, textarea, select, [contenteditable]')) return;
  if (ev.metaKey || ev.ctrlKey || ev.altKey) return;
  if (ev.key === 'Escape' && (VT.pop || VT.drawer)) { VT.pop = null; VT.drawer = false; ev.preventDefault(); VT.render(); return; }
  const area = VT.pages[VT.route.name];
  if (area && area.key && area.key(ev, VT.route) === true) { ev.preventDefault(); VT.render(); }
});

/**
 * Mounts a page over a fixture set (Pages/* stories; a part's story renders the part itself, _shared/parts.js).
 *   route: { name: 'home'|'track'|'review', id, query }   prefs: VT.S overrides (view, kpiView, …)
 *   pop:   an open popover ('display' | 'acct' | 'newtrack')
 */
export function mountPage(set, opts) {
  const VT = window.VT;
  fetchLog.length = 0;
  MockDate.set(Date.parse(set.bundle.generated_at) + 1000);   // "26 h ago" never drifts: the clock is the fixture's
  freshUI(opts.prefs, opts.theme);
  VT.applyTheme();
  useSet(set);
  VT.route = Object.assign({ id: null, query: {} }, opts.route || { name: 'home' });
  VT.pop = opts.pop || null;
  VT.drawer = false;
  VT.toastMsg = null;
  VT.editing = null;
  const root = document.createElement('div');
  root.id = 'vt-home';
  root.className = 'vlm';
  root.dataset.testid = 'vt-home';
  root.dataset.fixture = set.name;
  mounted = { root, opts };
  VT.render = render;
  const area = VT.pages[VT.route.name];
  if (area && area.enter) area.enter(VT.route);
  wire(root);
  render();
  return root;
}

/** For a story that calls the page's helpers directly: the fixture's bundle and clock, no page. */
export function useFixture(set) {
  MockDate.set(Date.parse(set.bundle.generated_at) + 1000);
  useSet(set);
}

/** A story's fixed clock (parameters.clock): the parts' ages ("3 h ago") read the fixture's time, not today's. */
export function fixClock(iso) {
  MockDate.set(Date.parse(iso));
  mounted = null;
}

/** Leaves the clock alone for stories that are not pages (the map animates on real time). */
export function releaseClock() {
  MockDate.reset();
  mounted = null;
}

/** Resolves once fn() is truthy (polling a frame at a time), or rejects with what it last saw. */
export async function until(fn, what, ms = 8000) {
  const t0 = performance.now();
  for (;;) {
    let v;
    try { v = fn(); } catch (e) { v = null; }
    if (v) return v;
    if (performance.now() - t0 > ms) throw new Error(`timed out waiting for ${what}`);
    await new Promise((r) => setTimeout(r, 30));
  }
}

/** The track a page story shows: the one with the most to look at in this set (KPIs, gates, claims, sessions, needs,
 *  tabs), among those whose track file `want(file, set)` accepts. */
export function richestTrack(set, want) {
  let best = null, score = -1;
  for (const t of set.doc.tracks || []) {
    const f = set.get(`tracks/${t.id}.json`);
    if (!f || (want && !want(f, set))) continue;
    const refs = f.refs || {};
    const s = (f.kpis || []).length * 2 + (f.gates || []).length * 2 + Math.min(4, (f.claims || []).length) + Math.min(4, (f.sessions || []).length)
      + Math.min(4, (f.needs || []).length) + (refs.tabs || []).length * 2 + (refs.readme ? 2 : 0);
    if (s > score) { score = s; best = t.id; }
  }
  return best;
}
/** The parent a page story shows: the top-level track with the most tracks under it. */
export function biggestParent(set) {
  const tracks = set.doc.tracks || [];
  const ids = new Set(tracks.map((t) => t.id));
  const under = (id) => tracks.filter((t) => t.parent === id).reduce((n, t) => n + 1 + under(t.id), 0);
  return tracks.filter((t) => !t.parent || !ids.has(t.parent)).sort((a, b) => under(b.id) - under(a.id))[0].id;
}
