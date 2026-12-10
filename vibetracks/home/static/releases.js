/* Vibe Tracks · the release register (docs/peps/0034, 2026-12-10).

   Zach, 2026-12-10: "Add release register to vibe tracks — Do it 1 note per release, so we can view in obsidian base as backdoor." A
   release records a stable sub-assembly as a frozen version: the gate it passed, the evidence, the command that re-runs it, what the next
   version needs. A passed release is never edited: raising the bar is a new version.

   #/releases, Home's third tab: one <data-views> over state.json's `releases` (vt state reads the folder of notes; `latest` is computed
   there), the views of the space's views/releases.base (static/releases.base until the first tick), a drag rewrites that file (act/base).
   A row opens its note, read-only, in the side panel, in Zach's Obsidian-parity viewer, as a feedback row does; "Open in Obsidian" beside it.
   A track's page has a Releases tab when a release names it (the note's `tracks`), the same sheet filtered.

   One write: Add release (data-act reladd) is POST act/release, `vt release add`'s own function and refusal (core/release_notes.py). The
   page decides nothing: every value is the note's, `latest` is vt state's. */
(function (root) {
  'use strict';
  const VT = (root.VT = root.VT || {});
  const R = (VT.releases = VT.releases || {});

  /** vt-dataui-releases/1 from state.json (pure; tests/test_release_notes.py runs it under node). `track` filters by the note's tracks. */
  function dataset(doc, track) {
    const items = ((doc && doc.releases) || {}).items || [];
    const rows = items.filter((x) => !track || (x.tracks || []).includes(track)).map((x) => ({
      id: x.id, title: x.title || `${x.subassembly || ''} ${x.version || ''}`.trim(), subassembly: x.subassembly, version: x.version,
      // WHY a word and not a boolean: a checkbox column reads as something to tick; the newest release of its sub-assembly says so, the rest stay quiet
      latest: x.latest ? 'latest' : null, released: x.released, gate: x.gate, result: x.result, evidence: x.evidence, config: x.config, rerun: x.rerun,
      next: x.next, tracks: x.tracks || [], filed_by: x.filed_by, problems: x.problems || [],
    }));
    return {
      id: 'vt-releases',
      title: 'Releases',
      titleProperty: 'title',
      // WHY in the data too: newest first holds on a view file that names a column that is gone (data-ui §46)
      defaultSort: [{ property: 'released', direction: 'DESC' }],
      properties: {
        title: { type: 'text', displayName: 'Release', readOnly: true },
        subassembly: { type: 'text', displayName: 'Sub-assembly', readOnly: true },
        version: { type: 'text', displayName: 'Version', readOnly: true },
        latest: { type: 'text', displayName: 'Latest', display: 'badge', colors: { latest: 3 }, readOnly: true },
        released: { type: 'date', displayName: 'Released', readOnly: true },
        gate: { type: 'text', displayName: 'Gate passed', readOnly: true },
        result: { type: 'text', displayName: 'Measured', readOnly: true },
        evidence: { type: 'text', displayName: 'Evidence', readOnly: true },
        config: { type: 'text', displayName: 'Config', readOnly: true },
        rerun: { type: 'text', displayName: 'Re-run', readOnly: true },
        next: { type: 'text', displayName: 'Next version needs', readOnly: true },
        tracks: { type: 'list', displayName: 'Tracks', readOnly: true },
        filed_by: { type: 'text', displayName: 'Filed by', readOnly: true },
        problems: { type: 'list', displayName: 'Problems', readOnly: true, hidden: true },
      },
      rows,
    };
  }
  R.dataset = dataset;
  if (typeof module !== 'undefined' && module.exports) module.exports = { dataset };
  if (typeof document === 'undefined') return;

  // ================================================================== the page (a browser only)
  const esc = VT.esc;
  const ALL = '*';
  const FIELDS = [
    ['subassembly', 'Sub-assembly', 'Pendulum CAN 11 (tracking)', true], ['version', 'Version', 'v0.2', true],
    ['gate', 'Gate passed', 'worst stop < 0.5 mm, 0 faults', true], ['evidence', 'Evidence', 'a results file, a commit, a report', true],
    ['rerun', 'Re-run', 'the command that re-runs the gate', true], ['result', 'Measured', 'what was measured against the gate'],
    ['config', 'Config', 'what was frozen with it'], ['next', 'Next version needs', 'what the next version must pass'],
    ['tracks', 'Tracks', 'track ids, comma separated'], ['released', 'Released', 'YYYY-MM-DD (today if empty)'],
  ];
  const form = (R.form = { open: false, busy: false, values: {} });
  const canEdit = () => !!(VT.B && VT.B.can && VT.B.can('edit'));
  const kit = { promise: null, core: null, text: null, failed: null, ready: false };
  const BASE = () => window.VT_RELEASES_BASE || new URL('static/releases.base', document.baseURI).href;
  function load() {
    if (kit.promise) return kit.promise;
    if (!document.querySelector('link[data-dui-css]')) {
      const link = document.createElement('link');
      link.rel = 'stylesheet'; link.href = `${VT.kitBase()}data-ui.css`; link.dataset.duiCss = '';
      document.head.appendChild(link);
    }
    kit.promise = Promise.all([
      import(/* @vite-ignore */ `${VT.kitBase()}data-ui.js`),
      fetch(BASE(), { cache: 'no-cache' }).then((r) => { if (!r.ok) throw new Error(`releases.base: HTTP ${r.status}`); return r.text(); }),
    ]).then(([core, text]) => { kit.core = core; kit.text = text; kit.ready = true; if (VT.render) VT.render(); })
      .catch((err) => { kit.failed = err && err.message ? err.message : String(err); if (VT.render) VT.render(); });
    return kit.promise;
  }
  R.load = load;
  /** The space whose view file the sheet reads: the owner's home space, as the top-level Feedback page has it. */
  const spaceOf = () => (VT.doc && VT.doc.views_home) || Object.keys((VT.doc && VT.doc.views) || {})[0] || null;
  const fileOf = () => (((VT.doc && VT.doc.views) || {})[spaceOf()] || {}).releases || null;
  const itemOf = (id) => ((((VT.doc && VT.doc.releases) || {}).items) || []).find((x) => x.id === id) || null;

  // ------------------------------------------------------------------ the panel: the note itself, read-only, in Zach's viewer
  const viewer = { promise: null };
  function loadViewer() {
    if (viewer.promise) return viewer.promise;
    const base = VT.viewerBase();
    if (!document.querySelector('link[data-note-css]')) {
      const link = document.createElement('link');
      link.rel = 'stylesheet'; link.href = `${base}like-obsidian.css`; link.dataset.noteCss = '';
      document.head.appendChild(link);
    }
    viewer.promise = import(/* @vite-ignore */ `${base}like-obsidian.js`);
    return viewer.promise;
  }
  const themeNow = () => { const t = document.documentElement.dataset.theme; return t === 'light' || t === 'dark' ? t : matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'; };
  /** data-ui's el.pageRenderer. WHY read-only: a passed release is never edited (PEP 0034); a new bar is Add release, a new note. */
  function notePage(host, { row }) {
    const box = document.createElement('div');
    box.className = 'fb-note rel-note';
    box.dataset.testid = 'vt-rel-note';
    host.appendChild(box);
    const state = { view: null, gone: false };
    const x = itemOf(row.id);
    (async () => {
      if (!x || !x.note) { box.textContent = 'This release has no file here.'; return; }
      const r = await fetch(VT.B.ref(x.note.ref), { cache: 'no-cache' });
      if (!r.ok) throw new Error(`${x.note.file}: HTTP ${r.status}`);
      const [text, mod] = await Promise.all([r.text(), loadViewer()]);
      if (state.gone) return;
      state.view = mod.mountNote(box, { doc: text, title: x.title, theme: themeNow(), readOnly: true,
        resolveLink: async () => null, openLink: () => {}, openUrl: (url) => { if (/^https?:\/\//i.test(url)) window.open(url, '_blank', 'noopener'); } });
      box.dataset.theme = themeNow();
    })().catch((err) => { box.textContent = `This note could not be read: ${err && err.message ? err.message : err}`; });
    return {
      update() {},
      destroy() { state.gone = true; if (state.view) state.view.destroy(); },
    };
  }
  /** The foot of a row's panel: what vt state computed, said once. */
  function rowPage(row) {
    const x = itemOf(row.id);
    if (!x) return '';
    const said = x.latest ? 'The latest release of this sub-assembly.' : 'Superseded: a newer version of this sub-assembly is released.';
    const bad = (x.problems || []).length ? `<p class="fb-line warn" data-testid="vt-rel-problems">${esc(x.problems.join('; '))}</p>` : '';
    return `<div class="fb-page" data-testid="vt-rel-page"><p class="fb-line" data-testid="vt-rel-latest">${said} A passed release is never edited: raising the bar is a new version.</p>${bad}</div>`;
  }

  const parts = new Map();
  R.element = (track) => (parts.get(track || ALL) || {}).el || null;
  function make(track, text) {
    const el = document.createElement('data-views');
    el.id = track ? `vt-releases-views-${track}` : 'vt-releases-views';
    el.className = 'vt-feedback-views vt-releases-views';
    el.dataset.testid = track ? 'vt-rel-views-track' : 'vt-rel-views';
    el.setAttribute('no-url', '');
    el.setAttribute('frame', 'flush');
    el.setAttribute('view-counts', '');
    el.setAttribute('status', 'off');
    el.setAttribute('toolbar', 'bar');
    el.setAttribute('views', 'tabs');
    el.setAttribute('labels', 'icons');
    el.setAttribute('search', 'icon');
    el.setAttribute('fill', track ? '60' : '8');
    if (canEdit()) {
      el.setAttribute('editable', '');
      // every change of the sheet goes into the space's file (act/base), as the feedback sheet's does
      el.persistView = async ({ text: next }) => {
        const a = await VT.B.act('base', { space: spaceOf(), name: 'releases', text: next }).catch((err) => ({ ok: false, body: { error: String(err) } }));
        if (!a.ok) VT.toast(`Views not saved: ${(a.body && a.body.error) || `HTTP ${a.status}`}`);
        return a.ok ? { ok: true } : { ok: false, reason: (a.body && a.body.error) || 'not saved' };
      };
    } else el.setAttribute('persist', 'local');
    el.peekExtra = (row) => rowPage(row);
    if (document.querySelector('meta[name="vt-serve"]')) {
      el.pageRenderer = notePage;
      el.openElsewhere = (row) => { const x = itemOf(row.id); return x && x.note && x.note.uri ? { label: 'Obsidian', href: x.note.uri } : null; };
      if (window.requestIdleCallback) requestIdleCallback(loadViewer, { timeout: 2000 }); else setTimeout(loadViewer, 500);
    }
    el.baseText = text;
    el.base = kit.core.parseBase(text);
    return { el, file: text, stamp: null };
  }
  function mount(track, slot, tries = 0) {
    if (!kit.ready || !VT.keep) return;
    if (!document.querySelector(`[data-keep-slot="${CSS.escape(slot)}"]`)) {
      if (tries < 30) requestAnimationFrame(() => mount(track, slot, tries + 1));
      return;
    }
    const key = track || ALL;
    const held = fileOf();
    const text = held ? held.text : kit.text;
    let part = parts.get(key);
    if (!part) { part = make(track, text); parts.set(key, part); } else if (text !== part.file) {
      try { const doc = kit.core.parseBase(text); if (text !== part.el.baseText) { part.el.baseText = text; part.el.base = doc; } } catch (e) { /* a hand edit that does not parse: the sheet stays */ }
    }
    part.file = text;
    const data = dataset(VT.doc, track);
    const stamp = JSON.stringify(data);
    if (stamp !== part.stamp) { part.stamp = stamp; part.el.data = data; part.el.refreshPeek(); }
    const host = VT.keep.mount(slot, part.el, { mode: 'host' });
    part.el.fit();
    host.dataset.testid = track ? 'vt-rel-host-track' : 'vt-rel-host';
  }

  // ------------------------------------------------------------------ Add release: act/release, vt release add's own write and refusal
  function formHtml() {
    if (!canEdit()) return '';
    if (!form.open) return `<p class="rel-add-line"><button type="button" class="btn small" data-act="relopen" data-testid="vt-rel-open">Add release</button> <span class="faint">or <code>vt release add</code>, or a new note in the folder</span></p>`;
    const field = ([key, label, hint, need]) => `<label class="rel-f"><span>${esc(label)}${need ? ' *' : ''}</span>${key === 'next'
      ? `<textarea rows="2" data-rel="${key}" data-testid="vt-rel-${key}" placeholder="${esc(hint)}">${esc(form.values[key] || '')}</textarea>`
      : `<input type="text" data-rel="${key}" data-testid="vt-rel-${key}" placeholder="${esc(hint)}" value="${esc(form.values[key] || '')}">`}</label>`;
    return `<form class="rel-form" data-testid="vt-rel-form" onsubmit="return false"><p class="faint">A new release is a new note. A passed release is never edited: raising the bar is a new version.</p>`
      + `<div class="rel-grid">${FIELDS.map(field).join('')}</div>`
      + `<p class="rel-go"><button type="button" class="btn small" data-act="reladd" data-testid="vt-rel-add"${form.busy ? ' disabled' : ''}>Release</button> <button type="button" class="btn ghost small" data-act="relcancel" data-testid="vt-rel-cancel">Cancel</button></p></form>`;
  }
  document.addEventListener('input', (ev) => {
    const t = ev.target;
    if (t && t.dataset && t.dataset.rel) form.values[t.dataset.rel] = t.value;
  }, true);
  Object.assign(VT.actions, {
    relopen() { form.open = true; },
    relcancel() { form.open = false; form.values = {}; },
    /** POST act/release: one new note, as `vt release add` writes it; refused (409) when that sub-assembly already has that version. */
    reladd() {
      if (form.busy || !canEdit()) return false;
      const body = {};
      for (const [key] of FIELDS) {
        const v = (form.values[key] || '').trim();
        if (v) body[key] = key === 'tracks' ? v.split(',').map((s) => s.trim()).filter(Boolean) : v;
      }
      form.busy = true;
      VT.B.act('release', body).then((a) => {
        form.busy = false;
        if (!a.ok) { VT.toast(`Not released: ${(a.body && a.body.error) || `HTTP ${a.status}`}`); return; }
        form.open = false; form.values = {};
        VT.toast(a.body.said || 'Released');
        if (VT.refresh) VT.refresh();
      }).catch((err) => { form.busy = false; VT.toast(`Not released: ${err && err.message ? err.message : err}`); });
      return true;
    },
  });

  VT.page('releases', {
    title: () => 'Releases',
    render() {
      load();
      const items = ((VT.doc && VT.doc.releases) || {}).items || [];
      const subs = new Set(items.map((x) => x.subassembly || x.title)).size;
      let h = `<div class="page wide iss-page rel-page" data-testid="vt-releases"><div class="crumb"><a href="#/">Home</a></div>${VT.ui.homeTabs('releases')}`;
      h += `<p class="sub" data-testid="vt-rel-sub">${items.length ? `${items.length} release${items.length === 1 ? '' : 's'} of ${subs} sub-assembl${subs === 1 ? 'y' : 'ies'} · one note each in the release register; a passed release is never edited, raising the bar is a new version` : 'No release yet. A stable sub-assembly gets one when it passes its gate: the gate, the evidence, and the command that re-runs it.'}</p>`;
      h += formHtml();
      if (kit.failed) return `${h}<p class="pg-note" data-testid="vt-rel-kit-error">The views could not load (${esc(kit.failed)}).</p></div>`;
      if (items.length) h += VT.keep ? VT.keep.slot('rel:list', { mode: 'host', cls: 'iss-slot', testid: 'vt-rel-slot' }) : '';
      return `${h}</div>`;
    },
    after() { if ((((VT.doc && VT.doc.releases) || {}).items || []).length) mount(null, 'rel:list'); },
  });

  // a track's Releases tab: only on a track a release names, so no track gains an empty tab
  VT.trackTabs = VT.trackTabs || [];
  VT.trackTabs.push({
    id: 'releases',
    label: 'Releases',
    when: (t) => dataset(VT.doc, t.id).rows.length > 0,
    note: (t) => String(dataset(VT.doc, t.id).rows.length),
    render: (t) => { load(); return kit.failed ? `<p class="pg-note">The views could not load (${esc(kit.failed)}).</p>` : `<div class="fb" data-testid="vt-rel-tab">${VT.keep ? VT.keep.slot(`rel:${t.id}`, { mode: 'host', cls: 'fb-slot', testid: 'vt-rel-tab-slot' }) : ''}</div>`; },
    after: (main, t) => { const at = t || (VT.route && VT.route.name === 'track' ? { id: VT.route.id } : null); if (at) mount(at.id, `rel:${at.id}`); },
  });
})(typeof window !== 'undefined' ? window : globalThis);
