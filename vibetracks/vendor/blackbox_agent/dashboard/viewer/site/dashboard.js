/* The box's dashboard on its own site (viewer/CONTRACT.md §18): <bb-site-nav> on top, then one tab of the viewer at a time,
   the viewer's own templates (pages/site/<page>.json, unedited, their .base presets beside them) over the box's state.json.
   A box's site gets this file, the viewer it imports and the page that loads it (site/dashboard/index.html) from
   blackbox_agent's tools/vendor_viewer.py; never edit the copy, re-vendor it.

   Routes are the hash: #<tab id> (a built-in tab or the box's own, CONTRACT §17.3), #solution=<id> (shown under
   Iterations), #objective (the objective's page) or #node=<spec:id|feedback:id|source:key> (a note's or source's page,
   under the Spec or Feedback tab; the linking round, <bb-links>). A tab may carry a query, #ideas?goal=G2 (CONTRACT §20:
   each key set on the page's sections that declare that setting, src/core/route.js). A tab is one link click, Back walks the tabs, a URL names a tab and survives a reload.

   The page's <body> names the state, relative to the page (the default is a box's site/ layout), and the bar its nav.json:
     <body data-state="../data/state.json"> <bb-site-nav src="../nav.json" current="blackbox" href="#{page}">
   The template's own bb-nav section is left out: the site bar draws the tabs (with the same counts) for every page.
   window.__dash = {ready, page, errors} is what a headless check waits on. */
import { schemas } from '../src/components/index.js';
import { splitRoute, routeOf, withQuery } from '../src/core/route.js';
import { tabTemplate } from '../src/core/tabs.js';
import { PAGES, pageId } from '../src/core/slices.js';

const SITE = new URL('../pages/site/', import.meta.url).href;
const body = document.body;
const STATE = new URL(body.dataset.state || '../data/state.json', location.href).href;
window.__dash = { ready: false, page: null, errors: [] };

async function json(url) {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`${url}: HTTP ${r.status}`);
  return r.json();
}

const cache = new Map();
const builtIn = (page) => {
  const url = new URL(`${page}.json`, SITE).href;
  if (!cache.has(url)) cache.set(url, json(url).then((t) => ({ t, url })));
  return cache.get(url);
};

function route() {
  if (/^#(?:files|skills)(?:\?|$)/.test(location.hash)) {
    // A Git filename can contain a query separator or percent sign. Decode its query only once.
    const { page, query } = splitRoute(location.hash);
    return { page, id: '', tab: page, query };
  }
  const h = decodeURIComponent(location.hash.slice(1));
  if (h.startsWith('solution=')) return { page: 'solution', id: h.slice(9), tab: 'iterations' };
  // the linking round: the objective's page (Margin) and one page per spec, feedback note or source (Wiki)
  if (h === 'objective') return { page: 'objective', id: '', tab: 'spec' };
  if (h.startsWith('node=')) return { page: 'node', id: h.slice(5), tab: h.startsWith('node=feedback:') ? 'feedback' : 'spec' };
  const { page: p, query } = splitRoute(h);
  const page = /^[a-z0-9-]+$/.test(p) ? pageId(p) : 'overview';
  return { page, id: '', tab: page, query };
}

/** The template a route shows: a built-in tab or the solution page (the viewer's file), the box's own tab (the state's
    tabs slice), else the viewer's "no tab by that name" page. A copy, without its bb-nav section. */
async function templateFor(state, r) {
  let got = null;
  if (PAGES.includes(r.page) || ['solution', 'objective', 'node'].includes(r.page)) got = await builtIn(r.page);
  else {
    const own = tabTemplate(state, r.page);
    got = own ? { t: own, url: SITE } : await builtIn('tab');
  }
  const t = withQuery(JSON.parse(JSON.stringify(got.t)), r.query, schemas);
  for (const [id, s] of Object.entries(t.sections || {})) {
    if (s.type === 'bb-nav') { delete t.sections[id]; t.order = (t.order || []).filter((x) => x !== id); }
  }
  if (r.page === 'solution' && t.sections?.detail) t.sections.detail.settings = { ...(t.sections.detail.settings || {}), id: r.id };
  if (r.page === 'node' && t.sections?.page) t.sections.page.settings = { ...(t.sections.page.settings || {}), id: r.id };
  t.links = { ...(t.links || {}), page: '#{page}', solution: '#solution={id}', objective: '#objective', node: '#node={id}' };
  return { t, url: got.url };
}

function waitForPage(page, signal) {
  return new Promise((resolve) => {
    if (signal.aborted) { resolve(false); return; }
    const finish = (mounted) => {
      observer.disconnect();
      clearTimeout(timeout);
      signal.removeEventListener('abort', canceled);
      resolve(mounted);
    };
    const canceled = () => finish(false);
    const check = () => {
      if (page.querySelector(':scope > :is(.bbp, .bb-empty[data-empty="bb-page"], .bb-error)')) finish(true);
    };
    // WHY observe the page that owns this route: a native fallback can be hidden until it reports ready, and an
    // invisible iframe may receive no animation frames. BBPage publishes this DOM after its template imports finish.
    const observer = new MutationObserver(check);
    observer.observe(page, { childList: true });
    const timeout = setTimeout(canceled, Math.ceil(400_000 / 60)); // the previous 400-frame wait at 60 Hz
    signal.addEventListener('abort', canceled, { once: true });
    check();
  });
}

async function main() {
  const bar = document.querySelector('bb-site-nav');
  const view = document.querySelector('[data-view]') || document.body.appendChild(document.createElement('main'));
  const state = await json(STATE);
  if (bar) bar.state = state;
  let shown = null;
  let pending = null;
  let wantNeeds = false;

  const scrollNeeds = () => {
    wantNeeds = false;
    const s = view.querySelector('section[data-section="needs"]');
    if (s) window.scrollTo({ top: s.getBoundingClientRect().top + scrollY - 8 });
  };

  const show = async () => {
    const r = route();
    if (bar) bar.setAttribute('page', r.tab);
    const key = `${r.page}|${r.id}|${routeOf('', r.query)}`;
    if (key === shown) { if (wantNeeds) scrollNeeds(); return; }
    const first = shown === null;
    shown = key;
    pending?.abort();
    pending = new AbortController();
    const { signal } = pending;
    window.__dash.ready = false;
    window.__dash.page = r.page;
    if (r.page === 'files' || r.page === 'skills') {
      // The native host can bundle this router independently of the repo-specific dashboard URL.
      const module = new URL('../dashboard/viewer/src/components/bb-workspace-files.js', STATE).href;
      const { mountWorkspaceFiles } = await import(/* @vite-ignore */ module);
      if (signal.aborted) return;
      document.title = `${r.page === 'files' ? 'Files' : 'Skills'} · ${state.box || 'Dashboard'}`;
      if (!first) window.scrollTo(0, 0);
      await mountWorkspaceFiles(view, { page: r.page, stateUrl: STATE, ref: state.source?.ref || state.ref,
        repository: state.about?.url, path: r.query?.path, signal });
      if (!signal.aborted) window.__dash.ready = true;
      return;
    }
    const loaded = await templateFor(state, r).catch((error) => { if (!signal.aborted) throw error; });
    if (signal.aborted) return;
    const { t, url } = loaded;
    document.title = `${r.page === 'solution' ? `${r.id} · ` : ''}${t.name} · ${state.box || 'Dashboard'}`;
    const el = document.createElement('bb-page');
    el.setAttribute('nofollow', '');
    el.pageUrl = url; // the .base presets resolve beside the template, as in the viewer's own site
    el.stateUrl = STATE; // bb-run/1 records resolve beside state.json (CONTRACT §4, §15)
    el.template = t;
    el.state = state;
    view.replaceChildren(el);
    if (!first) window.scrollTo(0, 0);
    const mounted = await waitForPage(el, signal);
    if (signal.aborted) return;
    if (!mounted) throw new Error('The dashboard page did not mount its sections.');
    // Keep BBPage's own error card. Report it as an error if no real section could render alongside it.
    const firstError = el.querySelector('.bb-error');
    if (firstError && !el.querySelector(':scope > .bbp > section.bb-section > :not(.bb-error, :has(> .bb-error))')) {
      window.__dash.errors.push(firstError.textContent.trim());
      return;
    }
    // a Markdown tab (site/tabs/*.md, the Notes reader) opens its note after the section exists: ready waits for it, so
    // a headless check never reads "Opening the note…" (lane ES, robot_sdk_agent's Scoreboard tab); ≤ 10 s, then ready
    for (let i = 0; i < 100 && !signal.aborted && el.querySelector('.dv-note-loading'); i++) await new Promise((ok) => setTimeout(ok, 100));
    if (signal.aborted) return;
    el.querySelectorAll('section.bb-section[data-section]').forEach((s) => { if (!s.id) s.id = s.dataset.section; });
    if (wantNeeds) {
      await new Promise((ok) => setTimeout(ok, 150));
      if (signal.aborted) return;
      scrollNeeds();
    }
    window.__dash.ready = true;
  };

  document.addEventListener('bb-open', (e) => {
    const d = e.detail || {};
    e.preventDefault(); // every open is a route here: a hash change, so Back walks it
    if (d.kind === 'page' && d.id) location.hash = routeOf(pageId(d.id), d.query);
    else if (d.kind === 'need') { wantNeeds = true; if (location.hash === '#overview' || !location.hash) show().catch(fail); else location.hash = 'overview'; }
    else if (d.kind === 'solution' && d.id) location.hash = `solution=${encodeURIComponent(d.id)}`;
  });
  window.addEventListener('hashchange', () => { show().catch(fail); });
  await show();
}

function fail(e) {
  window.__dash.errors.push(String(e && e.message || e));
  console.error(e);
  const view = document.querySelector('[data-view]');
  if (view) view.innerHTML = `<div class="bb-error" role="alert"><b>The dashboard could not load.</b><pre>${String(e && e.message || e).replace(/[&<>]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]))}</pre></div>`;
}

main().catch(fail);
