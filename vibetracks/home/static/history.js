/* The History tab (docs/peps/0014): a track's history (decision records, memory lines, reports) as data-ui views over one
   dataset, newest first, as a tree of what builds on what (React Flow) and as a map (Mermaid, once data-ui's graph view
   reads `engine: mermaid`).

   Zach, 2026-10-27: "add a decision tree/analysis/report page to vibe tracks. The 'row' in this case is like a decision
   that we can see as a table (from most recent to oldest) or even as a tree that shows the dependencies (Use data UI of
   course to generate these views please)." The seam is PEP 0013's: the DATASET this module builds and the .BASE beside
   it (static/track-history.base), both Vibe Tracks'; the vendored kit draws them and is never patched.
   Renamed from Decisions the same day (Zach: "just call it History, and then we can put lots of things into that
   history and relate them to each other: decisions, reports, etc."): the tab holds more than decisions.

     VT.history.dataset(docs, opts) -> the vt-dataui-history/1 dataset (pure; also runs under node for the tests)
     VT.history.count(file)           -> how many rows one track file gives (the tab shows when it is ≥ 1)

   The dataset reshapes the track files and computes nothing (P6, docs/peps/0011): one row per entry, its Kind column
   saying what it is:
     - record    vt state's `history` (the note's vibe-history folder, read by core/decisions.py): passed through;
     - memory    a `memory` entry of kind decision, dead_end, gotcha or convention: id <track>:mem:<id>, title its text,
                 date its ts's day, status its status, builds_on and supersedes as the record says them (a memory id
                 mapped to its row id, a decision row id kept), plus why and by;
     - report    a ref of `refs.reports`: its file's name, no date, no edges (a report states none).
   for this track and each sub-track whose file the page has. A memory or report row leaves ref, status_text and the
   relation lists it has no source for empty or null, never made up.
   WHY no edge is inferred (feedback_do_not_invent_undefined_relationships): depends_on is builds_on + amends + supersedes
   exactly as each row's source states them; an id no row has stays as written and draws no edge. */
(function (root) {
  'use strict';
  const VT = (root.VT = root.VT || {});
  const MEMORY_KINDS = ['decision', 'dead_end', 'gotcha', 'convention'];
  const KIND_LABELS = { record: 'Record', decision: 'Decision', dead_end: 'Dead end', gotcha: 'Gotcha', convention: 'Convention', report: 'Report' };
  const day = (ts) => (typeof ts === 'string' && /^\d{4}-\d{2}-\d{2}/.test(ts) ? ts.slice(0, 10) : null);
  const list = (v) => (Array.isArray(v) ? v.filter((x) => typeof x === 'string') : []);
  const uniq = (xs) => [...new Set(xs)];
  const memoryOf = (file) => (Array.isArray(file && file.memory) ? file.memory : []).filter((m) => m && m.id && MEMORY_KINDS.includes(m.kind));
  const lastSegment = (ref) => String(ref).split('/').filter(Boolean).pop() || String(ref);
  const byText = (by) => {
    if (!by || typeof by !== 'object') return null;
    if (by.agent) return by.model ? `${by.agent} · ${by.model}` : by.agent;
    return by.person || null;
  };

  /** How many rows one track file gives: its records, its memory's decisions, dead ends, gotchas and conventions, and
   *  its reports (its history entries). The tab is shown on a track with at least one. */
  function count(file) {
    if (!file) return 0;
    return (Array.isArray(file.history) ? file.history.length : 0) + memoryOf(file).length
      + (Array.isArray((file.refs || {}).reports) ? file.refs.reports.length : 0);
  }

  /** The vt-dataui-history/1 dataset. `docs` is the track files (tracks/<id>.json), the track's own first, then its
   *  sub-tracks'; `opts.track` names the track ({id, title}), `opts.url(ref)` turns a bundle ref into a URL (VT.B.ref;
   *  absent, the ref is kept) and `opts.refName(ref, refs)` names a report (VT.B.refName; absent, refs.names, else its last segment). */
  function dataset(docs, opts = {}) {
    const files = (docs || []).filter((f) => f && f.id);
    const urlOf = opts.url || ((ref) => ref);
    // a report's name: the track file's refs.names (a host-local ref is an opaque key), else its last segment
    const nameOf = opts.refName || ((ref, refs) => (refs && refs.names && refs.names[ref]) || lastSegment(ref));
    // a memory record's id -> its row id: the track it is filed on names the row (an ancestor's memory is in every
    // track file under it, and is one row)
    const memRow = new Map();
    for (const f of files) for (const m of memoryOf(f)) if (!memRow.has(m.id)) memRow.set(m.id, `${m.track || f.id}:mem:${m.id}`);
    // WHY a memory id maps only to a row the page has, and anything else is kept as written: an id no row has draws no edge
    const toRow = (id) => (memRow.has(id) ? memRow.get(id) : id);
    const rows = [], seen = new Set();
    const push = (row) => { if (!seen.has(row.id)) { seen.add(row.id); rows.push(row); } };
    for (const f of files) {
      for (const r of Array.isArray(f.history) ? f.history : []) {
        push({ id: r.id, kind: 'record', ref: r.ref == null ? null : r.ref, title: r.title == null ? null : r.title, date: r.date || null,
          status: r.status || null, status_text: r.status_text == null ? null : r.status_text, track: r.track || f.id,
          builds_on: list(r.builds_on), amends: list(r.amends), supersedes: list(r.supersedes), depends_on: list(r.depends_on),
          superseded_by: list(r.superseded_by), relations_text: r.relations_text == null ? null : r.relations_text,
          source: r.source || null, url: r.url ? urlOf(r.url) : null, why: null, by: null });
      }
    }
    for (const f of files) {
      for (const m of memoryOf(f)) {
        const builds = uniq(list(m.builds_on).map(toRow));
        const supersedes = typeof m.supersedes === 'string' && m.supersedes ? [toRow(m.supersedes)] : [];
        push({ id: memRow.get(m.id), kind: m.kind, ref: null, title: m.text || null, date: day(m.ts), status: m.status || null,
          status_text: null, track: m.track || f.id, builds_on: builds, amends: [], supersedes, depends_on: uniq(builds.concat(supersedes)),
          superseded_by: [], relations_text: null, source: null, url: null, why: m.why || null, by: byText(m.by) });
      }
    }
    for (const f of files) {
      const refs = f.refs || {};
      for (const ref of Array.isArray(refs.reports) ? refs.reports : []) {
        if (typeof ref !== 'string') continue;
        push({ id: `${f.id}:report:${ref}`, kind: 'report', ref: null, title: nameOf(ref, refs) || lastSegment(ref), date: null,
          status: null, status_text: null, track: f.id, builds_on: [], amends: [], supersedes: [], depends_on: [], superseded_by: [],
          relations_text: null, source: ref, url: urlOf(ref), why: null, by: null });
      }
    }
    const track = opts.track || (files[0] ? { id: files[0].id, title: null } : { id: 'track', title: null });
    const rel = (displayName) => ({ type: 'list', displayName, relation: true });
    return {
      schema: 'vt-dataui-history/1',
      id: `vt-history:${track.id}`,
      title: `${track.title || track.id} · History`,
      titleProperty: 'title',
      properties: {
        title: { type: 'text', displayName: 'Title' },
        date: { type: 'date', displayName: 'Date' },
        kind: { type: 'text', displayName: 'Kind', labels: KIND_LABELS, colors: { record: 1, decision: 2, dead_end: 3, gotcha: 4, convention: 5, report: 0 } },
        ref: { type: 'text', displayName: 'Ref' },
        status: { type: 'text', displayName: 'Status' },
        status_text: { type: 'text', displayName: 'Status line' },
        track: { type: 'text', displayName: 'Track' },
        // WHY relation: true (data-ui CONTRACT §14): the peek shows each id as a link to that record, never guessed
        builds_on: rel('Builds on'),
        amends: rel('Amends'),
        supersedes: rel('Supersedes'),
        depends_on: rel('Depends on'),
        superseded_by: rel('Superseded by'),
        relations_text: { type: 'text', displayName: 'Relations, as written' },
        why: { type: 'text', displayName: 'Why' },
        by: { type: 'text', displayName: 'By' },
        source: { type: 'text', displayName: 'Source' },
        url: { type: 'text', displayName: 'File' },
      },
      rows,
    };
  }

  const HIST = (VT.history = VT.history || {});
  HIST.dataset = dataset;
  HIST.count = count;
  if (typeof module === 'object' && module.exports) module.exports = { dataset, count };
  if (typeof document === 'undefined') return;

  // ================================================================== the page (a browser only)
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  // WHY the vendor mount, as dataui.js: data-ui.js loads views/<type>.js beside itself, so its layout must be kept
  const KIT = 'vendor/data-ui/';
  const BASE_URL = 'static/track-history.base';
  const state = { kit: null, failed: null, ready: false, baseText: null, base: null };
  /** Loads the vendored kit, its table and graph views and the .base, once. WHY its own loader beside dataui.js's: the
   *  KPI head's loader is the data-ui lane's and preloads only views/kpi.js; this one is additive and shares the same
   *  module instances (an import of one URL is one module) and the same stylesheet link. */
  HIST.load = function load() {
    if (state.kit) return state.kit;
    if (!document.querySelector('link[data-dui-css]')) {
      const link = document.createElement('link');
      link.rel = 'stylesheet'; link.href = `${KIT}data-ui.css`; link.dataset.duiCss = '';
      document.head.appendChild(link);
    }
    const at = (p) => new URL(`${KIT}${p}`, document.baseURI).href;
    state.kit = Promise.all([
      import(at('data-ui.js')), import(at('views/table.js')), import(at('views/graph.js')),
      fetch(BASE_URL, { cache: 'no-cache' }).then((r) => { if (!r.ok) throw new Error(`${BASE_URL}: HTTP ${r.status}`); return r.text(); }),
    ]).then(([kit, , , text]) => {
      state.baseText = text;
      state.base = kit.parseBase ? kit.parseBase(text) : null;
      state.ready = true;
      if (VT.render) VT.render();
      return kit;
    }).catch((err) => {
      state.failed = err && err.message ? err.message : String(err);
      if (VT.render) VT.render();
      throw err;
    });
    state.kit.catch(() => {});
    return state.kit;
  };
  HIST.failed = () => state.failed;
  HIST.ready = () => state.ready;

  const parts = new Map();   // track id -> {el, files, data}
  const KEY = (id) => `history:${id}`;
  /** The track's file, then each sub-track's the page has (a sub-track's file is asked for; it arrives on a later render). */
  function filesOf(t, d) {
    const out = [d.file];
    for (const c of VT.B.descendants ? VT.B.descendants(t.id) : []) {
      const e = VT.B.track(c.id);
      if (e && e.data) out.push(e.data);
    }
    return out;
  }
  /** The dataset of a track, rebuilt only when one of its track files is a new document (a poll that changed nothing
   *  keeps the same objects: bundle.js). */
  function dataOf(t, d) {
    const files = filesOf(t, d);
    let p = parts.get(t.id);
    if (!p) parts.set(t.id, (p = { el: null, files: [], data: null, fed: null }));
    if (!p.data || files.length !== p.files.length || files.some((f, i) => f !== p.files[i])) {
      p.files = files;
      p.data = dataset(files, { track: { id: t.id, title: t.title }, url: VT.B.ref, refName: VT.B.refName });
    }
    return p.data;
  }

  /** The tab's body: one kept slot for the <data-views> (its tabs are the .base's three views) and a line saying what
   *  the rows are. A kit that could not load is said plainly. */
  function render(t, d) {
    if (state.failed) return `<p class="pg-note" data-testid="vt-hist-error">The history views could not load (data-ui: ${esc(state.failed)}).</p>`;
    HIST.load();
    dataOf(t, d);
    // WHY no count here: a count of rows is a number the page would compute (P6); data-ui's own view says what it draws
    return `<div class="vt-hist" data-testid="vt-history">
      ${VT.keep.slot(KEY(t.id), { mode: 'host', cls: 'vt-hist-slot', testid: 'vt-hist-slot' })}
      <p class="pg-note" data-testid="vt-hist-foot">The track's history: its decision records (its note's vibe-history folder), the decisions, dead ends, gotchas and conventions in its memory, and its reports, with its sub-tracks'. An arrow is a dependency a record states (Builds on, Amends, Supersedes), never one inferred. <span class="faint">Drawn by data-ui.</span></p>
    </div>`;
  }

  /** After a render of the tab: the <data-views> into its kept host (made once per track), fed when the data moved. */
  function after(main, t, d) {
    if (!state.ready || !VT.keep || !document.querySelector(`[data-keep-slot="${CSS.escape(KEY(t.id))}"]`)) return;
    const data = dataOf(t, d);
    const p = parts.get(t.id);
    if (!p.el) {
      const el = document.createElement('data-views');
      el.setAttribute('view', 'Newest first');
      el.setAttribute('toolbar', 'compact');
      // WHY no-url: the page's hash is Vibe Tracks' router (#/track/<id>?tab=…); data-ui must not write its view there
      el.setAttribute('no-url', '');
      el.className = 'vt-hist-views';
      el.dataset.testid = 'vt-hist-views';
      el.baseText = state.baseText;
      if (state.base) el.base = state.base;
      p.el = el;
    }
    if (p.fed !== data) { p.el.data = data; p.fed = data; }
    const host = VT.keep.mount(KEY(t.id), p.el, { mode: 'host' });
    host.dataset.testid = 'vt-hist-host';
    host.setAttribute('data-entity-track', t.id);
  }

  // ------------------------------------------------------------------ the tab (track.js's slot)
  VT.trackTabs = VT.trackTabs || [];
  VT.trackTabs.push({
    id: 'history',
    label: 'History',
    when: (t, d) => !!(d && d.file && count(d.file) >= 1),
    render: (t, d) => render(t, d),
    after: (main, t, d) => after(main, t, d),
  });
})(typeof window !== 'undefined' ? window : globalThis);
