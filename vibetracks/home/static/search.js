/* Vibe Tracks home · the search palette (PEP 0031).

   Zach, 2026-11-25: "pleae support a search bar … bind it also to the hot keys ctrl K ctrl O and ctrk P for now … my goal
   is to be abel to like quickly jump to any section in the app with that text. Priority should be given to the open vibe
   track. My use case was that I wanted to see where else it spoke about like ruler v1 so I wanted to search the files for
   ruler v1." His screenshot: Claude's sidebar, "+ New", "🔍 Search  Ctrl+K", "Artifacts".

   What this file does:
   - opens one palette on Ctrl+K, Ctrl+O or Ctrl+P from anywhere on the page (a text field included, as Claude's), and from
     inside a box's frame (its frame host says so: box-frame.html posts {vt: 'box-key'}), on the sidebar's Search row, and
     on VT.actions.search; Escape, ✕ or a click outside closes it;
   - draws Claude's palette (ported from ClaudeParty's Palette.tsx: the query box, the type tabs, groups, two-line rows, the
     match bold, the first row highlighted as results come, ↑ ↓ to move, Enter to open, ← → at the box's ends to change
     type, the key hints at the foot);
   - matches the quick switch in the page as each key is typed: the tracks, the app's pages, each box's dashboard tabs,
     and every box's files and headings (GET search/catalog, read once and again on each open with an ETag), with
     MiniSearch (vendor/minisearch, PEP 0031 §3: picked by a bench on his boxes);
   - asks vt serve for the places in the boxes' files that say what is typed (GET search?q=&track=, from two characters,
     the backend behind it swappable: core/search.py), grouped by track, the open track's first;
   - opens a pick where it lives: a track's row, a dashboard tab, a spec note on its page (#node=spec:<id>), a feedback note
     on its page, OBJECTIVES on the objective's page, ideas on Ideas …, through VT.boxes.openAt; a file no page of the box
     shows opens the box's landing, the closest page that does.
   NOT here: what is searched and how it ranks (core/search.py and its backend); the frame and its address (boxes.js).
   Measured in the page for the ruler and the report: window.__vtSearch.samples, one per answer drawn (keystroke → quick
   rows, keystroke → text rows, vt serve's own time). */
(function () {
  'use strict';
  const VT = window.VT;
  const esc = VT.esc;
  const S = (VT.search = {});
  /** Full text from two characters, as Claude's palette (its content search starts at two). */
  const MIN_TEXT = 2;
  /** WHY 40 ms: vt serve answers a phrase in 10-40 ms (PEP 0031 §5), so a short wait keeps a burst of keys one request. */
  const DEBOUNCE_MS = 40;
  /** Rows a track's places show before its "Show all" row: the open track's first ones in full view, the others' few. */
  const SHOW_OPEN = 20;
  const SHOW_OTHER = 4;
  const QUICK_TRACKS = 5;
  const QUICK_PAGES = 8;
  const QUICK_OTHER = 5;
  const TABS = ['All', 'Tracks', 'Pages', 'Text'];
  /** The dashboard's built-in tabs (blackbox_agent viewer, src/core/slices.js PAGES), in its order. */
  const DASH_TABS = [['overview', 'Overview'], ['spec', 'Spec'], ['feedback', 'Feedback'], ['iterations', 'Iterations'],
    ['ideas', 'Ideas'], ['agents', 'Agents'], ['activity', 'Activity'], ['analysis', 'Analysis'], ['references', 'References'],
    ['notes', 'Notes'], ['audits', 'Audits'], ['ablation', 'Ablation']];
  const APP_PAGES = [['#/', 'Home'], ['#/review', 'Review'], ['#/feedback', 'Feedback']];
  const MAC = /Mac|iPhone|iPad/.test(navigator.platform || '');
  S.HINT = MAC ? '⌘K' : 'Ctrl+K';

  const G = {
    box: '<path d="M4 7.5 12 3l8 4.5v9L12 21l-8-4.5z"/><path d="M4 7.5 12 12l8-4.5M12 12v9"/>',
    page: '<rect x="4" y="4" width="16" height="16" rx="2.5"/><path d="M4 9h16"/>',
    file: '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5"/>',
    head: '<path d="M6 4v16M18 4v16M6 12h12"/>',
    text: '<path d="M4 6h16M4 10h16M4 14h10M4 18h7"/>',
    more: '<path d="M6 9l6 6 6-6"/>',
    x: '<path d="M6 6l12 12M18 6 6 18"/>',
    enter: '<path d="M9 10 4 15l5 5"/><path d="M20 4v7a4 4 0 0 1-4 4H4"/>',
  };
  const svg = (k) => `<svg viewBox="0 0 24 24" aria-hidden="true">${G[k]}</svg>`;

  // ------------------------------------------------------------------ state
  let root = null, input = null, list = null, foot = null, tabsEl = null;
  let shown = false;
  let tab = 'All';
  let hi = 0;                 // the highlighted selectable row
  let rows = [];              // the selectable rows drawn, in order: {kind, ...}
  let quick = { tracks: [], pages: [] };
  let text = null;            // vt serve's answer for `text.q`
  let textErr = null;
  let pending = null;         // {q, ctl, timer}
  let expanded = new Set();   // tracks whose places are all shown
  let typedAt = 0, typedQ = '';
  let backTo = null;          // what had the focus before the palette
  const perf = (window.__vtSearch = { samples: [], opens: 0 });
  const idle = (fn) => (window.requestIdleCallback ? window.requestIdleCallback(fn, { timeout: 2000 }) : setTimeout(fn, 200));

  // ------------------------------------------------------------------ the catalog and the quick switch (MiniSearch)
  let catalog = null, etag = null, index = null, indexKey = '';
  let reading = null;
  function readCatalog() {
    // WHY only over boxes: the catalog is vt serve's, on the owner's page with a tree (a share, an export or a page of
    // notes has none, and a read there would be a 404 in every console)
    if (!(VT.boxes && VT.boxes.active())) return Promise.resolve();
    if (reading) return reading;
    reading = (async () => {
      try {
        const r = await fetch('search/catalog', { cache: 'no-cache', headers: etag ? { 'If-None-Match': etag } : {} });
        if (r.status === 304 || !r.ok) return;
        catalog = await r.json();
        etag = r.headers.get('ETag');
        index = null;
        // WHY now and not on the first key: building it takes 90-300 ms on his boxes (8.7k items); a keystroke must not pay it
        idle(() => ensureIndex());
        if (shown) draw();
      } catch (e) { /* vt serve restarting: the next open asks again */ } finally { reading = null; }
    })();
    return reading;
  }
  const boxes = () => (VT.boxes && VT.boxes.active() ? VT.boxes.list() : []);
  const trackTitle = (id) => (VT.boxes && VT.boxes.nameOf ? VT.boxes.nameOf(id) : id);
  const hasDash = (t) => !!t && /^dashboard\/?(index\.html)?$/.test(String(t.site_default || ''));
  const openTrack = () => (VT.route && VT.route.name === 'track' && VT.boxes && VT.boxes.has(VT.route.id) ? VT.route.id : null);

  /** The quick switch's documents: the tracks, the app's pages, each dashboard's tabs, every file and heading. */
  function docs() {
    const out = [];
    const list_ = boxes();
    list_.forEach((t, i) => {
      out.push({ id: `t:${t.id}`, kind: 'track', h: trackTitle(t.id), f: t.id, a: (t.aliases || []).join(' '), t: t.id, order: i });
      if (hasDash(t)) DASH_TABS.forEach(([key, label]) => out.push({ id: `p:${t.id}:${key}`, kind: 'tab', h: label, f: '', t: t.id, tab: key }));
    });
    APP_PAGES.forEach(([hash, label]) => out.push({ id: `a:${hash}`, kind: 'app', h: label, f: '', t: '', hash }));
    const known = new Set(list_.map((t) => t.id));
    ((catalog && catalog.items) || []).forEach((it, i) => {
      if (!known.has(it.t)) return;
      out.push({ id: `c:${i}`, kind: it.l ? 'head' : 'file', h: it.h, f: it.f, t: it.t, l: it.l || null, w: it.w });
    });
    return out;
  }
  function ensureIndex() {
    const key = JSON.stringify([catalog?.version, boxes().map((t) => [t.id, t.title, t.aliases, hasDash(t)])]);
    if (index && key === indexKey) return index;
    if (!window.MiniSearch) return null;
    const all = docs();
    const ms = new window.MiniSearch({ fields: ['h', 'f', 'a'], storeFields: ['kind', 'h', 'f', 't', 'l', 'w', 'tab', 'hash', 'order'], idField: 'id' });
    ms.addAll(all);
    index = ms;
    indexKey = key;
    return ms;
  }
  /** The quick switch for `q`: tracks and pages, the open track's first (MiniSearch's score, the open track's items ×3,
   *  a track ×2, a file ×1.3: a person typing a name means the thing, not a heading inside it). */
  function quickFor(q) {
    const ms = q ? ensureIndex() : null;
    if (!ms) return { tracks: [], pages: [] };
    const here = openTrack();
    const weight = { track: 2, tab: 1, app: 1.2, file: 1.3, head: 1 };
    const found = ms.search(q, {
      prefix: true, fuzzy: 0.2, combineWith: 'AND', boost: { h: 2 },
      boostDocument: (id, term, f) => (f && f.t === here ? 3 : 1) * ((f && weight[f.kind]) || 1),
    });
    const tracks = [], pages = [];
    for (const r of found) {
      if (r.kind === 'track') { if (tracks.length < QUICK_TRACKS) tracks.push(r); }
      else if (pages.length < QUICK_PAGES * 3) pages.push(r);
      if (tracks.length >= QUICK_TRACKS && pages.length >= QUICK_PAGES * 3) break;
    }
    // WHY a stable re-sort and not the score alone: "the open track's first" is a rule, not a weight to be outscored
    pages.sort((a, b) => (b.t === here) - (a.t === here));
    return { tracks, pages: pages.slice(0, QUICK_PAGES) };
  }

  // ------------------------------------------------------------------ full text from vt serve
  function askText(q) {
    if (pending) { clearTimeout(pending.timer); if (pending.ctl) pending.ctl.abort(); pending = null; }
    if (q.length < MIN_TEXT || !(VT.boxes && VT.boxes.active())) { text = null; textErr = null; return; }
    const ctl = window.AbortController ? new AbortController() : null;
    const track = openTrack();
    const p = { q, ctl, timer: null };
    pending = p;
    p.timer = setTimeout(async () => {
      try {
        const url = `search?q=${encodeURIComponent(q)}${track ? `&track=${encodeURIComponent(track)}` : ''}`;
        const r = await fetch(url, { cache: 'no-store', signal: ctl ? ctl.signal : undefined });
        const body = await r.json();
        if (pending !== p) return;
        pending = null;
        if (!r.ok) { textErr = { q, message: body.error || `HTTP ${r.status}` }; text = null; }
        else { text = body; textErr = null; expanded = new Set(); }
        if (shown) draw('text');
      } catch (e) {
        if (pending === p && !(ctl && ctl.signal.aborted)) { pending = null; textErr = { q, message: String(e.message || e) }; if (shown) draw('text'); }
      }
    }, DEBOUNCE_MS);
  }

  // ------------------------------------------------------------------ where a pick opens
  /** The route and the frame's own hash that show a place of a box: its dashboard's page for the file when the box has a
   *  dashboard (core/search.py `where`), else its landing. {page, frame} for VT.boxes.openAt. */
  function openOf(trackId, w, linked) {
    const t = VT.boxes ? VT.boxes.get(trackId) : null;
    const dash = hasDash(t);
    const k = w && w.kind;
    if (!dash || !k || k === 'landing' || k === 'file') return { page: 'landing', frame: '' };
    // a note's own page only where the box is linked (its SOURCES.md): without links the dashboard draws it empty
    if (k === 'spec') return { page: '', frame: linked && w.id ? `#node=spec:${encodeURIComponent(w.id)}` : '#spec' };
    if (k === 'feedback') return { page: '', frame: linked && w.id ? `#node=feedback:${encodeURIComponent(w.id)}` : '#feedback' };
    if (k === 'objective') return { page: '', frame: linked ? '#objective' : '#spec' };
    if (k === 'tab' && w.tab) return { page: '', frame: `#${w.tab}` };
    return { page: 'landing', frame: '' };
  }
  /** The page a pick opens, in words (the row's right end), as openOf decides it. */
  function whereWord(trackId, w, linked) {
    const o = openOf(trackId, w, linked);
    if (o.page === 'landing') return 'Landing';
    if (/^#node=spec:/.test(o.frame)) return 'Spec note';
    if (/^#node=feedback:/.test(o.frame)) return 'Feedback note';
    if (o.frame === '#objective') return 'Objective';
    const key = o.frame.slice(1);
    return (DASH_TABS.find(([k]) => k === key) || [0, key])[1];
  }
  const linkedOf = (trackId) => !!(catalog && catalog.linked && catalog.linked[trackId]);
  function go(row) {
    if (!row) return;
    if (row.kind === 'more') { expanded.add(row.track); draw('keep'); return; }
    close(false);
    if (row.kind === 'app') { VT.go(row.hash); return; }
    if (row.kind === 'track') { VT.go(`#/track/${encodeURIComponent(row.track)}`); return; }
    if (row.kind === 'tab') { VT.boxes.openAt(row.track, '', `#${row.tab}`); return; }
    const o = openOf(row.track, row.w, row.linked);
    if (VT.boxes && VT.boxes.openAt && VT.boxes.openAt(row.track, o.page, o.frame)) return;
    VT.go(`#/track/${encodeURIComponent(row.track)}`);
  }

  // ------------------------------------------------------------------ drawing
  /** Text with its ranges bold; an explicit "…" where vt serve cut the line (truthful rendering). */
  function marked(s, ranges, before, after) {
    let h = before ? '<span class="pl-cut">…</span>' : '';
    let i = 0;
    for (const [a, b] of ranges || []) {
      if (a > i) h += esc(s.slice(i, a));
      h += `<b class="pl-m">${esc(s.slice(a, b))}</b>`;
      i = b;
    }
    h += esc(s.slice(i));
    return h + (after ? '<span class="pl-cut">…</span>' : '');
  }
  /** WHY the line's lead-in is cut again here (ClaudeParty's `shown`, Claude's palette re-cuts its snippet too): a row holds
   *  about 110 characters, so a match late in a long line would sit past its right end, under the row's own ellipsis.
   *  At most LEAD characters before the first match stay, from a word's start, with an explicit "…" where it is cut. */
  const LEAD = 40;
  function lead(hit) {
    const first = hit.ranges && hit.ranges[0];
    if (!first || first[0] <= LEAD) return hit;
    let from = first[0] - LEAD;
    const space = hit.text.indexOf(' ', from);
    if (space >= 0 && space < first[0]) from = space + 1;
    if (/[\uDC00-\uDFFF]/.test(hit.text[from] || '')) from--;
    return { ...hit, text: hit.text.slice(from), ranges: hit.ranges.map(([a, b]) => [a - from, b - from]).filter(([, b]) => b > 0), cut_before: true };
  }
  /** Where `q`'s words are in a title (the quick switch's rows), merged. */
  function titleMarks(s, q) {
    const out = [];
    for (const w of q.trim().toLowerCase().split(/\s+/).filter(Boolean)) {
      const low = s.toLowerCase();
      for (let at = low.indexOf(w); at >= 0; at = low.indexOf(w, at + w.length)) out.push([at, at + w.length]);
    }
    out.sort((a, b) => a[0] - b[0]);
    const merged = [];
    for (const r of out) { const last = merged[merged.length - 1]; if (last && r[0] <= last[1]) last[1] = Math.max(last[1], r[1]); else merged.push([r[0], r[1]]); }
    return merged;
  }
  function row(r, i, inner, icon, side, cls) {
    return `<div class="pl-row${i === hi ? ' sel' : ''}${cls ? ' ' + cls : ''}" role="option" id="vt-search-opt-${i}" aria-selected="${i === hi}" data-index="${i}" data-kind="${r.kind}"${r.track ? ` data-track="${esc(r.track)}"` : ''}>`
      + `<span class="pl-icon">${svg(icon)}</span><span class="pl-main">${inner}</span>`
      + `<span class="pl-side">${side || ''}<span class="pl-enter">${svg('enter')}</span></span></div>`;
  }
  function pagesGroup(list_, label, q, add) {
    let h = `<div class="pl-group"><span class="gt">${label}</span></div>`;
    for (const m of list_) {
      if (m.kind === 'app') {
        const r = { kind: 'app', hash: m.hash };
        h += row(r, add(r), `<span class="pl-title">${marked(m.h, titleMarks(m.h, q))}</span><span class="pl-meta">Vibe Tracks</span>`, 'page', '');
        continue;
      }
      const r = m.kind === 'tab' ? { kind: 'tab', track: m.t, tab: m.tab } : { kind: m.kind, track: m.t, w: m.w, file: m.f, line: m.l, linked: linkedOf(m.t) };
      const meta = m.kind === 'tab' ? `${esc(trackTitle(m.t))} · tab` : `${esc(trackTitle(m.t))} · <span class="pl-loc">${esc(m.f)}${m.l ? `:${m.l}` : ''}</span>`;
      const icon = m.kind === 'tab' ? 'page' : m.kind === 'head' ? 'head' : 'file';
      h += row(r, add(r), `<span class="pl-title">${marked(m.h, titleMarks(m.h, q))}</span><span class="pl-meta">${meta}</span>`, icon,
        m.kind === 'tab' ? '' : esc(whereWord(m.t, m.w, linkedOf(m.t))));
    }
    return h;
  }
  /** The text groups for `q` as vt serve answered them, or the one line that says why there are none yet. */
  function textGroups(q) {
    if (!(VT.boxes && VT.boxes.active())) return { list: [], note: '<div class="pl-note">No boxes on this page to search.</div>' };
    if (q.length < MIN_TEXT) return { list: [], note: `<div class="pl-note">Type ${MIN_TEXT} characters to search the boxes' files.</div>` };
    if (textErr && textErr.q === q) return { list: [], note: `<div class="pl-note bad" data-testid="vt-search-error">${esc(textErr.message)}</div>` };
    if (!text || text.q !== q) return { list: [], note: `<div class="pl-note" data-testid="vt-search-searching">Searching the boxes' files…</div>` };
    if (!text.tracks.length) return { list: [], note: `<div class="pl-note" data-testid="vt-search-none">No file says “${esc(q)}”.</div>` };
    return { list: text.tracks, note: '' };
  }
  function textGroup(g, add) {
    const all = expanded.has(g.track);
    const cap = all ? g.hits.length : g.open ? SHOW_OPEN : SHOW_OTHER;
    const n = g.count === 1 ? '1 place' : `${g.count}${text.truncated ? '+' : ''} places`;
    // WHY the title alone in its own element: a row's track is the heading above it, read as the track's name
    let h = `<div class="pl-group${g.open ? ' open' : ''}" data-testid="vt-search-track" data-track="${esc(g.track)}"><span class="gt">${esc(g.title)}</span><span class="gn">${n}</span></div>`;
    for (const raw of g.hits.slice(0, cap)) {
      const hit = lead(raw);
      const r = { kind: 'hit', track: g.track, w: hit.where, file: hit.file, line: hit.line, linked: !!g.linked };
      const head = hit.heading ? ` <span class="pl-cut">›</span> ${esc(hit.heading.split(' > ').pop())}` : '';
      h += row(r, add(r), `<span class="pl-title"><span class="pl-loc">${esc(hit.file)}:${hit.line}</span><span class="pl-cut">${head}</span></span>`
        + `<span class="pl-snip">${marked(hit.text, hit.ranges, hit.cut_before, hit.cut_after)}</span>`, 'text', esc(whereWord(g.track, hit.where, !!g.linked)), 'pl-hit');
    }
    const rest = g.count - Math.min(cap, g.hits.length);
    if (rest > 0) {
      const loaded = g.hits.length - Math.min(cap, g.hits.length);
      if (loaded > 0) {
        const r = { kind: 'more', track: g.track };
        h += row(r, add(r), `<span class="pl-title">Show ${loaded} more in ${esc(g.title)}</span>`, 'more', '', 'pl-more');
      } else h += `<div class="pl-note">${rest} more in ${esc(g.title)}; the first ${g.hits.length} are listed</div>`;
    }
    return h;
  }
  function body(q) {
    rows = [];
    let h = '';
    const here = openTrack();
    const add = (r) => { rows.push(r); return rows.length - 1; };
    const want = (k) => tab === 'All' || tab === k;
    if (!q) {
      // the empty view: the open track's pages, then the tracks opened last (Claude's: Needs attention, Recents)
      const t = here ? VT.boxes.get(here) : null;
      if (t && hasDash(t) && want('Pages')) {
        h += `<div class="pl-group open"><span class="gt">${esc(trackTitle(here))}</span></div>`;
        for (const [key, label] of DASH_TABS.slice(0, 6)) {
          const r = { kind: 'tab', track: here, tab: key };
          h += row(r, add(r), `<span class="pl-title">${esc(label)}</span>`, 'page', 'Tab');
        }
      }
      if (want('Tracks')) {
        const recent = boxes().filter((b) => !b.archived && b.id !== here)
          .map((b) => ({ b, at: VT.seenAt ? (VT.seenAt(b.id) || 0) : 0 })).sort((a, b) => b.at - a.at).slice(0, 8);
        if (recent.length) h += '<div class="pl-group"><span class="gt">Recent tracks</span></div>';
        for (const { b } of recent) {
          const r = { kind: 'track', track: b.id };
          h += row(r, add(r), `<span class="pl-title">${esc(trackTitle(b.id))}</span>`, 'box', '');
        }
      }
      return h;
    }
    if (want('Tracks') && quick.tracks.length) {
      h += '<div class="pl-group"><span class="gt">Tracks</span></div>';
      for (const m of quick.tracks) {
        const r = { kind: 'track', track: m.t };
        const alias = (VT.boxes.get(m.t)?.aliases || []).find((name) => titleMarks(name, q).length);
        const detail = alias ? `<span class="pl-snip">Alias · ${marked(alias, titleMarks(alias, q))}</span>` : '';
        h += row(r, add(r), `<span class="pl-title">${marked(m.h, titleMarks(m.h, q))}</span>${detail}`, 'box', m.t === here ? 'Open' : '');
      }
    }
    // WHY the open track's sections and places before every other track's (Zach: "Priority should be given to the open
    // vibe track"): first seen with "ruler v1", where eight other tracks' headings pushed the open track's own places
    // below the fold
    const mine = quick.pages.filter((m) => here && m.t === here), theirs = quick.pages.filter((m) => !(here && m.t === here));
    if (want('Pages') && mine.length) h += pagesGroup(mine, 'Pages and sections', q, add);
    const groups = textGroups(q);
    if (want('Text') && groups.note) h += groups.note;
    if (want('Text')) for (const g of groups.list.filter((x) => x.open)) h += textGroup(g, add);
    if (want('Pages') && theirs.length) h += pagesGroup(theirs.slice(0, here ? QUICK_OTHER : QUICK_PAGES), here ? 'Other pages and sections' : 'Pages and sections', q, add);
    if (want('Text')) for (const g of groups.list.filter((x) => !x.open)) h += textGroup(g, add);
    if (!rows.length && (tab !== 'Text' && tab !== 'All' || (text && text.q === q && !text.tracks.length && tab === 'All'))) {
      if (tab !== 'All' && tab !== 'Text') h += `<div class="pl-note" data-testid="vt-search-none">No ${tab.toLowerCase()} match “${esc(q)}”.</div>`;
    }
    return h;
  }
  function counts(q) {
    if (!q) return {};
    const textN = text && text.q === q ? text.places : null;
    return { Tracks: quick.tracks.length, Pages: quick.pages.length, Text: textN };
  }
  function draw(why) {
    if (!root) return;
    const q = input.value.trim();
    const was = rows[hi];
    if (why !== 'text' && why !== 'keep') quick = quickFor(q);
    const t0 = performance.now();
    list.innerHTML = body(q);
    // the first row stays highlighted as results come (Claude's), unless the reader moved: then the row they were on
    if (why === 'text' || why === 'keep') {
      const same = was && rows.findIndex((r) => r.kind === was.kind && r.track === was.track && r.file === was.file && r.line === was.line && r.tab === was.tab && r.hash === was.hash);
      hi = was && hi > 0 && same >= 0 ? same : why === 'keep' ? Math.min(hi, rows.length - 1) : 0;
    } else hi = 0;
    hi = Math.max(0, Math.min(hi, rows.length - 1));
    mark();
    const c = counts(q);
    tabsEl.innerHTML = TABS.map((k) => `<button class="pl-tab${k === tab ? ' on' : ''}" role="tab" aria-selected="${k === tab}" data-tab="${k}" tabindex="-1">${k}${c[k] != null && q ? `<span class="n">${c[k]}${k === 'Text' && text && text.truncated ? '+' : ''}</span>` : ''}</button>`).join('');
    const took = text && text.q === q ? `${text.places}${text.truncated ? '+' : ''} places · ${text.took_ms} ms` : '';
    foot.innerHTML = `<span>Close <kbd>Esc</kbd></span><span>Move <kbd>↑</kbd><kbd>↓</kbd></span><span>Open <kbd>↵</kbd></span><span>Change type <kbd>←</kbd><kbd>→</kbd></span>`
      + (took ? `<span class="took" data-testid="vt-search-took">${took}</span>` : '');
    root.dataset.q = q;
    root.dataset.textQ = text ? text.q : '';
    if (typedAt && q === typedQ) {
      const now = performance.now();
      const s = perf.samples[perf.samples.length - 1];
      if (why === 'text') { if (s && s.q === q && s.text_ms == null) { s.text_ms = +(now - typedAt).toFixed(1); s.server_ms = text ? text.took_ms : null; s.places = text ? text.places : null; } }
      else if (why === 'input') perf.samples.push({ q, quick_ms: +(now - typedAt).toFixed(1), draw_ms: +(now - t0).toFixed(1), text_ms: q.length < MIN_TEXT ? 0 : null });
    }
  }
  function mark() {
    list.querySelectorAll('.pl-row.sel').forEach((el) => { el.classList.remove('sel'); el.setAttribute('aria-selected', 'false'); });
    const el = list.querySelector(`[data-index="${hi}"]`);
    if (el) { el.classList.add('sel'); el.setAttribute('aria-selected', 'true'); el.scrollIntoView({ block: 'nearest' }); input.setAttribute('aria-activedescendant', el.id); }
    else input.removeAttribute('aria-activedescendant');
  }

  // ------------------------------------------------------------------ the palette's element (outside #vt-home: a re-render never touches it)
  function build() {
    root = document.createElement('div');
    root.id = 'vt-search';
    root.dataset.testid = 'vt-search';
    root.hidden = true;
    root.innerHTML = `<div class="pl" role="dialog" aria-modal="true" aria-label="Search">`
      + `<div class="pl-head"><input class="pl-q" type="text" role="combobox" aria-expanded="true" aria-controls="vt-search-list" aria-autocomplete="list"`
      + ` placeholder="Search tracks, pages and the boxes' files" aria-label="Search" data-testid="vt-search-input" autocomplete="off" spellcheck="false">`
      + `<button class="pl-x" type="button" aria-label="Close search" title="Close (Esc)" data-testid="vt-search-close">${svg('x')}</button></div>`
      + `<div class="pl-tabs" role="tablist" aria-label="Type"></div><div class="pl-rule"></div>`
      + `<div class="pl-list" id="vt-search-list" role="listbox" aria-label="Results" data-testid="vt-search-list"></div><div class="pl-foot" aria-hidden="true"></div></div>`;
    document.body.appendChild(root);
    input = root.querySelector('.pl-q');
    list = root.querySelector('.pl-list');
    foot = root.querySelector('.pl-foot');
    tabsEl = root.querySelector('.pl-tabs');
    input.addEventListener('input', () => {
      typedAt = performance.now();
      typedQ = input.value.trim();
      askText(typedQ);
      draw('input');
    });
    input.addEventListener('keydown', onKey);
    root.addEventListener('mousedown', (ev) => {
      if (ev.target === root) { ev.preventDefault(); close(true); return; }
      // the query box keeps the focus, so ↑ ↓ Enter and Esc still reach it after a click on the palette's own space
      if (!(ev.target instanceof HTMLInputElement)) ev.preventDefault();
    });
    root.addEventListener('click', (ev) => {
      const x = ev.target.closest('.pl-x');
      if (x) { close(true); return; }
      const t = ev.target.closest('[data-tab]');
      if (t) { tab = t.dataset.tab; draw('keep'); return; }
      const r = ev.target.closest('.pl-row');
      if (r) go(rows[+r.dataset.index]);
    });
    list.addEventListener('mousemove', (ev) => {
      const r = ev.target.closest('.pl-row');
      if (r && +r.dataset.index !== hi) { hi = +r.dataset.index; mark(); }
    });
  }
  function onKey(ev) {
    const n = rows.length;
    if (ev.key === 'ArrowDown') { if (n) { hi = (hi + 1) % n; mark(); } ev.preventDefault(); return; }
    if (ev.key === 'ArrowUp') { if (n) { hi = (hi - 1 + n) % n; mark(); } ev.preventDefault(); return; }
    if (ev.key === 'Enter') { ev.preventDefault(); go(rows[hi]); return; }
    if (ev.key === 'Escape') { ev.preventDefault(); ev.stopPropagation(); close(true); return; }
    if ((ev.key === 'ArrowLeft' || ev.key === 'ArrowRight') && !ev.shiftKey && !ev.altKey && !ev.ctrlKey && !ev.metaKey
      && input.selectionStart === input.selectionEnd) {
      // ← at the start or → at the end of the query changes type (Claude's palette, ClaudeParty's port)
      const i = TABS.indexOf(tab);
      if (ev.key === 'ArrowLeft' && input.selectionStart === 0 && i > 0) { tab = TABS[i - 1]; draw('keep'); ev.preventDefault(); }
      else if (ev.key === 'ArrowRight' && input.selectionStart === input.value.length && i < TABS.length - 1) { tab = TABS[i + 1]; draw('keep'); ev.preventDefault(); }
    }
  }
  function open() {
    if (!root) build();
    perf.opens += 1;
    perf.openedAt = performance.now();
    readCatalog();
    if (!shown) {
      const a = document.activeElement;
      backTo = a && a !== document.body && root && !root.contains(a) ? a : null;
      shown = true;
      root.hidden = false;
      tab = 'All';
      // the last query stays, selected, so typing replaces it; its places are asked again, since the open track (the
      // one ranked first) may have changed since
      text = null;
      askText(input.value.trim());
      draw();
      // the tracks or their sites moved since the last open: the index is built again now, before the first key lands
      setTimeout(() => ensureIndex(), 0);
    }
    // WHY a window focus first: the keys may come from inside a box's frame (its frame host relays them), where the
    // focus still sits; the page takes it back before the query box can have it
    try { window.focus(); } catch (e) { /* ok */ }
    input.focus({ preventScroll: true });
    input.select();
  }
  function close(restore) {
    if (!root || !shown) return;
    shown = false;
    root.hidden = true;
    if (pending) { clearTimeout(pending.timer); if (pending.ctl) pending.ctl.abort(); pending = null; }
    if (restore && backTo && backTo.isConnected) { try { backTo.focus({ preventScroll: true }); } catch (e) { /* ok */ } }
    backTo = null;
  }
  S.open = open;
  S.close = () => close(true);
  S.shown = () => shown;
  S.openOf = openOf;
  VT.actions.search = () => { open(); return false; };

  // ------------------------------------------------------------------ the keys: Ctrl+K, Ctrl+O, Ctrl+P (Zach's three, "for now")
  const KEYS = new Set(['k', 'o', 'p']);
  S.isKey = (ev) => (ev.ctrlKey || ev.metaKey) && !ev.altKey && !ev.shiftKey && KEYS.has(String(ev.key || '').toLowerCase());
  // WHY the capture phase on window: before any page or field handler, so a text field, a menu or the tree's own keys
  // never see them; WHY preventDefault: Ctrl+O and Ctrl+P are the browser's Open and Print
  window.addEventListener('keydown', (ev) => {
    if (!S.isKey(ev)) return;
    ev.preventDefault();
    ev.stopPropagation();
    open();
  }, true);
  // a box's frame host (box-frame.html, on the box's origin) relays the three keys pressed inside the box's page
  window.addEventListener('message', (ev) => {
    const m = ev.data;
    if (!m || m.vt !== 'box-key' || !KEYS.has(m.key)) return;
    const pane = document.getElementById('vt-boxpane');
    const from = pane && [...pane.querySelectorAll('iframe')].some((f) => f.contentWindow === ev.source);
    if (from) open();
  });
  // read the catalog once the page is idle and its tree is read, so the first open already has it
  let tries = 0;
  const early = () => { if (VT.boxes && VT.boxes.active()) readCatalog(); else if (++tries < 20) setTimeout(early, 1000); };
  idle(early);
})();
