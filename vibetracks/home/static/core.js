/* Vibe Tracks home · core (B2, 2026-10-09): the shared state, router, fetch cache and helpers every area uses.
   Areas register themselves with VT.page(name, {...}) in their own file (sidebar.js, views.js, review.js, track.js);
   app.js boots. The page renders the bundle vt state computed and nothing else (bundle.js, docs/peps/0011 §6): a field
   the bundle does not carry is null and reads "unknown" here, never 0 and never "fine".
   ONE CONCEPT, A TRACK (Zach, Oct 25: "lets just have one concept. that of a track. tracks can have children tracks.
   that is all that is needed to know"; PEP 0011 §14): a top-level track is a track with no parent, nothing more.

   Routes (the hash, so every view is a link and Back works):
     #/                 home (Rows / Table / Board / Cards over state.json)
     #/review[?track=]  review: the inbox, one line per top-level track (?open=<id>|all unfolds; ?track= one track)
     #/review?zen=1     Zen: one decision at a time (&top= or &track= narrows it, &i= is the position)
     #/feedback         Feedback, the issue tracker (issues.js, docs/peps/0016, 0018): one list, Table and Board;
                        #/issues (its name before Oct 29) is the same page
     #/track/<id>       a track's page (tracks/<id>.json), the same page with or without sub-tracks
   A link written before Oct 25 for a top-level track's page, or Review's one-tree run under its old key, is rewritten
   to these in place (VT.redirectOld), so no other route exists.
   Hooks for checks: window.__vtHomeDoc (state.json), #vt-home[data-ready="1"], #vt-home[data-route]. */
(function () {
  'use strict';
  const VT = (window.VT = window.VT || {});
  const STORE = 'vt-home-ui-v1';
  const SEEN = 'vt-home-seen-v1';
  VT.POLL_MS = 10000;
  // WHY subs off (Zach, Oct 9: "you have made agents too primary. Agents work on tracks"): a track row says how many
  // agents work on it; the sessions themselves are one toggle (Display) or one click (the track's Agents tab) away.
  // WHY these columns by default (docs/VIEWS.md, "Home"; PEP 0010's one question): a row answers moving, improving and
  // waiting first; the due date and health are one Display click away.
  VT.DEFAULTS = { v: 4, view: 'rows', group: 'tree', order: 'attention', tabset: 'active', subs: false, ended: false,
    props: { moving: 1, improving: 1, waiting: 1, state: 1, agents: 1, target: 0, health: 0 }, collapsed: {},
    theme: 'system', tree: {}, sideW: null, kpiView: 'cards', trackTab: 'overview', agOpen: {} };
  /** The sidebar's width: Claude's default (tokens.css --side-w), dragged between these bounds, remembered per viewer. */
  VT.SIDE = { def: 288, min: 220, max: 480 };

  // ------------------------------------------------------------------ persisted preferences (per viewer)
  function load() {
    try {
      const saved = JSON.parse(localStorage.getItem(STORE) || '{}');
      // v1 (B2) saved "sessions under tracks" on by default; v2 starts everyone on the new default once.
      if ((saved.v || 1) < 2) { delete saved.subs; delete saved.otherOpen; saved.v = 2; }
      // v3 (the final view set): the Home's columns became moving / improving / waiting; old column choices start over
      if (saved.v < 3) { delete saved.props; saved.v = 3; }
      // v4 (one concept, a track; PEP 0011 §14): the sidebar's top-level rows fold like every other row (VT.S.tree, by
      // track id), so a top-level row folded under the old key stays folded; the Home's grouping by the tree keeps any
      // other choice, and the rows that once said "nothing below" are gone with their key
      if (saved.v < 4) {
        const tree = Object.assign({}, saved.tree || {});
        for (const id of Object.keys(saved.side || {})) if (id !== '__other' && saved.side[id]) tree[id] = true;
        saved.tree = tree;
        if (!['health', 'state', 'none'].includes(saved.group)) delete saved.group;
        delete saved.side; delete saved.leaf;
        saved.v = 4;
      }
      if (saved.trackTab === 'sessions') saved.trackTab = 'agents';
      return Object.assign({}, VT.DEFAULTS, saved, { props: Object.assign({}, VT.DEFAULTS.props, saved.props || {}),
        collapsed: Object.assign({}, saved.collapsed || {}), tree: Object.assign({}, saved.tree || {}) });
    } catch (e) { return JSON.parse(JSON.stringify(VT.DEFAULTS)); }
  }
  VT.S = load();
  VT.clampSide = (w) => Math.round(Math.max(VT.SIDE.min, Math.min(VT.SIDE.max, w)));
  /** Puts the remembered width on #vt-home (it survives every re-render: only its children are replaced). */
  VT.applySideWidth = () => {
    const el = document.getElementById('vt-home');
    if (!el) return;
    if (VT.S.sideW) el.style.setProperty('--side-w', VT.clampSide(VT.S.sideW) + 'px');
    else el.style.removeProperty('--side-w');
  };
  VT.applySideWidth();
  VT.save = () => { try { localStorage.setItem(STORE, JSON.stringify(VT.S)); } catch (e) { /* private window */ } };
  VT.applyTheme = () => {
    const t = VT.S.theme;
    if (t === 'light' || t === 'dark') document.documentElement.dataset.theme = t;
    else delete document.documentElement.dataset.theme;
  };
  VT.applyTheme();

  // "New since you last looked" (Claude's blue dot): per viewer, the time each track page was last opened. A first
  // visit takes everything as seen, so the sidebar does not open all blue.
  let seen = {};
  try { seen = JSON.parse(localStorage.getItem(SEEN) || '{}'); } catch (e) { seen = {}; }
  VT.seenAt = (id) => seen[id] || seen.__first || null;
  VT.markSeen = (id) => { seen[id] = Date.now(); try { localStorage.setItem(SEEN, JSON.stringify(seen)); } catch (e) { /* ok */ } };
  // Claude's "Mark as unread" (PEP 0027 §2): the track reads new to this viewer until it is opened or marked read. WHY a
  // seen time of 1 (the epoch's first millisecond): every action is newer than it, and it is still this one store
  VT.UNREAD = 1;
  VT.markUnread = (id) => { seen[id] = VT.UNREAD; try { localStorage.setItem(SEEN, JSON.stringify(seen)); } catch (e) { /* ok */ } };
  /** New to this viewer since they last looked (Claude's blue dot), or marked unread. */
  VT.isUnread = (t, seenAt) => {
    const at = (seenAt || VT.seenAt)(t.id);
    if (at === VT.UNREAD) return true;
    const last = t.last_action ? Date.parse(t.last_action.ts) : 0;
    return !!(last && at && last > at);
  };
  if (!seen.__first) { seen.__first = Date.now(); try { localStorage.setItem(SEEN, JSON.stringify(seen)); } catch (e) { /* ok */ } }

  // ------------------------------------------------------------------ small helpers
  // ------------------------------------------------------------------ the vendored kits (PEP 0023, Stage 0)
  /* Zach's Preview window stayed open 27 hours, across a vendor update, holding the old data-ui.js; its first table view then linked the
     new views/table.js against it: "does not provide an export named 'fmtClock'". So a page loads a kit at a path that names its build
     (vibetracks/home/vendor.py): one build, one module namespace, and a chunk of another build is a clean 410, never a broken link. */
  const metaOf = (name) => { const el = typeof document !== 'undefined' && document.querySelector(`meta[name="${name}"]`); return el ? el.getAttribute('content') : null; };
  const pinned = (lib, version) => new URL(version ? `vendor/${lib}@${version}/` : `vendor/${lib}/`, document.baseURI).href;
  VT.kitBase = () => window.VT_KIT_BASE || pinned('data-ui', metaOf('vt-kit'));
  VT.viewerBase = () => window.VT_VIEWER_BASE || pinned('like-obsidian', metaOf('vt-viewer'));
  let kitAsked = 0;
  /** After a vendor update an open page is on a build the server no longer has: reload it, at a calm moment. Asked on a route change and
   *  with each bundle read. WHY a reload and not a word on the page: the state is in the link and the files, and Zach's windows stay open
   *  for days. Never mid-typing, and at most once per build, so a server that cannot agree never loops the page. */
  VT.checkKit = async (now_ = false) => {
    const mine = metaOf('vt-kit');
    if (!mine || (!now_ && Date.now() - kitAsked < 3000)) return false;
    kitAsked = Date.now();
    let now;
    try {
      const r = await fetch('vendor/data-ui/VENDOR.json', { cache: 'no-cache' });
      if (!r.ok) return false;
      now = String((await r.json()).manifest_sha256 || '').slice(0, 12);
    } catch (e) { return false; }
    if (!now || now === mine) return false;
    const typing = document.activeElement && document.activeElement.closest && document.activeElement.closest('input, textarea, select, [contenteditable]');
    let tried = null;
    try { tried = sessionStorage.getItem('vt-kit-reload'); } catch (e) { /* private window */ }
    if (typing || tried === now) return false;
    try { sessionStorage.setItem('vt-kit-reload', now); } catch (e) { /* private window */ }
    location.reload();
    return true;
  };

  VT.esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const P = {
    home: '<path d="M3 11l9-7 9 7"/><path d="M5 10v10h14V10"/>', review: '<path d="M4 12l5 5L20 6"/>',
    issues: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="2.5"/>',
    // PEP 0034: a release is a tag on a frozen version
    releases: '<path d="M20.6 13.4 13.4 20.6a2 2 0 0 1-2.8 0L3 13V3h10l7.6 7.6a2 2 0 0 1 0 2.8z"/><circle cx="7.5" cy="7.5" r="1.5"/>',
    feedback: '<path d="M21 15a2 2 0 0 1-2 2H8l-4 4V5a2 2 0 0 1 2-2h13a2 2 0 0 1 2 2z"/><path d="M8 9h8M8 13h5"/>',
    search: '<circle cx="11" cy="11" r="6.5"/><path d="M20 20l-4.2-4.2"/>',
    plus: '<path d="M12 5v14M5 12h14"/>', chev: '<path d="M6 9l6 6 6-6"/>', caret: '<path d="M9 6l6 6-6 6"/>',
    display: '<path d="M4 6h10M18 6h2M4 12h4M12 12h8M4 18h12M20 18h0"/><circle cx="16" cy="6" r="2"/><circle cx="10" cy="12" r="2"/><circle cx="18" cy="18" r="2"/>',
    rows: '<path d="M4 6h16M4 12h16M4 18h16"/>', table: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 10h18M9 4v16"/>',
    board: '<rect x="3" y="4" width="5" height="16" rx="1"/><rect x="10" y="4" width="5" height="10" rx="1"/><rect x="17" y="4" width="4" height="13" rx="1"/>',
    cards: '<rect x="3" y="4" width="8" height="7" rx="1.5"/><rect x="13" y="4" width="8" height="7" rx="1.5"/><rect x="3" y="13" width="8" height="7" rx="1.5"/><rect x="13" y="13" width="8" height="7" rx="1.5"/>',
    green: '<circle cx="12" cy="12" r="9"/><path d="M7.5 13.5l3-3 2.5 2.5 3.5-4"/>', yellow: '<circle cx="12" cy="12" r="9"/><path d="M12 7v6M12 16.5v.5"/>',
    red: '<circle cx="12" cy="12" r="9"/><path d="M7.5 9.5l3 3 2.5-2.5 3.5 4"/>', none: '<circle cx="12" cy="12" r="9"/><path d="M8 12h8"/>',
    open: '<path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>',
    copy: '<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V5a1 1 0 0 0-1-1H5a1 1 0 0 0-1 1v10a1 1 0 0 0 1 1h3"/>',
    menu: '<path d="M4 7h16M4 12h16M4 17h16"/>', grid: '<rect x="4" y="4" width="16" height="16" rx="3"/><path d="M9 4v16"/>',
    refresh: '<path d="M20 11a8 8 0 1 0-2.3 5.7M20 5v6h-6"/>', folder: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
    gear: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>',
    user: '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>',
    sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
    x: '<path d="M6 6l12 12M18 6L6 18"/>', back: '<path d="M15 6l-6 6 6 6"/>', clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    flag: '<path d="M5 21V4M5 4h11l-2 4 2 4H5"/>', terminal: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M7 9l3 3-3 3M13 15h4"/>',
    dots: '<circle cx="5.5" cy="12" r=".9"/><circle cx="12" cy="12" r=".9"/><circle cx="18.5" cy="12" r=".9"/>', pencil: '<path d="M4 20h4L19 9l-4-4L4 16z"/><path d="M13.5 6.5l4 4"/>',
  };
  VT.P = P;
  // Phosphor-style warning triangle, Claude's error glyph in the status slot.
  const WARN = '<svg viewBox="0 0 256 256" aria-hidden="true"><path d="M236.8 188.09 149.35 36.22a24.76 24.76 0 0 0-42.7 0L19.2 188.09a23.51 23.51 0 0 0 0 23.72A24.35 24.35 0 0 0 40.55 224h174.9a24.35 24.35 0 0 0 21.33-12.19 23.51 23.51 0 0 0 .02-23.72ZM120 104a8 8 0 0 1 16 0v40a8 8 0 0 1-16 0Zm8 88a12 12 0 1 1 12-12 12 12 0 0 1-12 12Z"/></svg>';

  VT.secondsSince = (iso) => (iso ? Math.max(0, (Date.now() - Date.parse(iso)) / 1000) : null);
  /** An age in the one form every part prints, floored: under a minute "now", then whole minutes, whole hours under
   *  48 h, then whole days. {n, unit} (unit null: under a minute); null when the age is unknown.
   *  WHY one formatter (round 3, detection): one timestamp read "21d" on the needs badge and "21.2 d ago" on the last
   *  activity, a day apart once the fraction passed .95; VT.ago and VT.short (the badge's) now both read this. */
  VT.ageParts = (s) => {
    if (s == null || !isFinite(s)) return null;
    if (s < 60) return { n: 0, unit: null };
    if (s < 3600) return { n: Math.floor(s / 60), unit: 'min' };
    if (s < 172800) return { n: Math.floor(s / 3600), unit: 'h' };
    return { n: Math.floor(s / 86400), unit: 'd' };
  };
  /** An age as words: "just now", "5 min", "3 h", "21 d"; "unknown" when it is not known. */
  VT.age = (s) => { const a = VT.ageParts(s); return a == null ? 'unknown' : a.unit ? `${a.n} ${a.unit}` : 'just now'; };
  VT.dur = (s) => {
    if (s == null) return 'unknown';
    const m = Math.floor(s / 60);
    if (m < 1) return `${Math.round(s)}s`;
    if (m < 60) return `${m}m`;
    if (m < 2880) return `${Math.floor(m / 60)}h ${String(m % 60).padStart(2, '0')}m`;
    return `${(m / 1440).toFixed(1)}d`;
  };
  VT.ago = (iso) => {
    const a = VT.ageParts(VT.secondsSince(iso));
    if (a == null) return 'unknown';
    return a.unit ? `${a.n} ${a.unit} ago` : 'just now';
  };
  /** A number the bundle gave, to six significant digits for reading (the full value stays in the bundle); a string or
   *  an integer as it is. Formatting only: never a rounding the data then carries. */
  VT.num = (v) => (typeof v === 'number' && isFinite(v) && !Number.isInteger(v) ? String(+v.toPrecision(6)) : String(v));
  /** The badge's short form of the same age (VT.ageParts): "now", "5m", "3h", "21d". */
  VT.short = (s) => { const a = VT.ageParts(s); return a == null ? '' : a.unit ? `${a.n}${a.unit === 'min' ? 'm' : a.unit}` : 'now'; };
  /** A KPI value as the tiles print it (kpi-chart.js uses this one): a percent KPI (`format: 'percent'`, the catalog's,
   *  carried as headline.format) as "62.5 %", else to a precision by size (0.412734 -> "0.413", 120 -> "120"). null is
   *  "not measured". Formatting only: the bundle keeps the full value.
   *  WHY one function for every view (V-12): the Home printed a headline's raw six-digit float beside its tile's
   *  three-digit value. */
  VT.fmtKpi = (v, kpi) => {
    if (typeof v !== 'number' || !isFinite(v)) return 'not measured';
    if (kpi && kpi.format === 'percent') return (v * 100).toFixed(VT.pctDigits(v, Math.abs(v) >= 1 || v === 0 ? 0 : 1)) + ' %';
    const a = Math.abs(v);
    const d = a >= 100 ? 0 : a >= 10 ? 1 : a >= 1 ? 2 : a >= 0.01 ? 3 : 4;
    const text = v.toLocaleString('en-US', { minimumFractionDigits: 0, maximumFractionDigits: d });
    // a value that is not 0 never prints as 0
    return v !== 0 && Number(text.replace(/,/g, '')) === 0 ? String(+v.toPrecision(2)) : text;
  };
  /** How many decimals a share needs as a percent so it never reads as a bound it is not: a share strictly between 0
   *  and 1 never prints "100" or "0" (0.998 -> 99.8, 0.0004 -> 0.04), and only exactly 1 and 0 do.
   *  WHY (round 5, Zach's "render truthfully"): ruckig's Checks passing, 489 of 490, read "100 %" and hid a red test. */
  VT.pctDigits = (share, base) => {
    const p = Math.abs(share) * 100;
    let d = base;
    while (d < 6 && p !== 0 && p !== 100 && [0, 100].includes(Number(p.toFixed(d)))) d += 1;
    return d;
  };
  /** A change as the tiles print it: "+1.2", "−0.03", a percent KPI's in points ("+1.2 pts"); '' when not a number. A
   *  change that is not 0 never prints as "+0.0" (exactly 0 is the caller's "no change"). */
  VT.signedKpi = (v, kpi) => {
    if (typeof v !== 'number' || !isFinite(v)) return '';
    if (kpi && kpi.format === 'percent') {
      const p = Math.abs(v) * 100;
      let d = 1;
      while (d < 6 && p !== 0 && Number(p.toFixed(d)) === 0) d += 1;
      return (v >= 0 ? '+' : '−') + p.toFixed(d) + ' pts';
    }
    return (v >= 0 ? '+' : '−') + VT.fmtKpi(Math.abs(v), kpi);
  };
  /** A duration in minutes in its largest sensible unit: "14 min", "3.2 h", "4.5 d" (the exact minutes belong in a
   *  title beside it). WHY (round 5): ruckig's time to signal read "6,508 min". */
  VT.fmtMinutes = (m) => {
    if (typeof m !== 'number' || !isFinite(m)) return 'not measured';
    const a = Math.abs(m), sign = m < 0 ? '−' : '';
    if (a < 60) return `${sign}${VT.fmtKpi(a, {})} min`;
    if (a < 1440) return `${sign}${(a / 60).toFixed(1)} h`;
    return `${sign}${(a / 1440).toFixed(1)} d`;
  };
  /** The exact minutes, for that title: "6,508 min". */
  VT.exactMinutes = (m) => `${(m < 0 ? '−' : '')}${Math.abs(m).toLocaleString('en-US', { maximumFractionDigits: 3 })} min`;
  VT.fmtDate = (value) => {
    if (!value) return '';
    const d = new Date(String(value).length <= 10 ? value + 'T12:00:00' : value);
    return isNaN(d) ? String(value) : d.toLocaleDateString(undefined, { month: 'short', day: 'numeric' });
  };
  VT.fmtTime = (iso) => {
    const d = new Date(iso);
    return isNaN(d) ? '' : d.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' });
  };

  // ------------------------------------------------------------------ the document's words
  // `paused`, `done` and `archived` are a person's verdict (vibe-status); the rest are computed by vt state.
  VT.RANK = { needs_you: 0, error: 1, stale: 2, working: 3, idle: 4, paused: 5, done: 6, archived: 7 };
  VT.HRANK = { red: 0, yellow: 1, green: 2, none: 3 };
  VT.WORD = { needs_you: 'Needs you', error: 'Error', stale: 'Stale', working: 'Working', idle: 'Idle', paused: 'Paused', done: 'Done', archived: 'Archived', ended: 'Ended', unknown: 'Unknown' };
  VT.HEALTH = { green: 'On track', yellow: 'At risk', red: 'Off track', none: '—' };
  VT.ACTIVE = (t) => t.state.word !== 'done' && t.state.word !== 'archived';
  // The tracks are state.json's, as views (bundle.js): one tree of tracks, a top-level one being a track with no parent.
  VT.tracks = () => (VT.B ? VT.B.views() : []);
  VT.findTrack = (id) => (VT.B ? VT.B.find(id) : null);
  /** The top-level track a track sits under (itself when it has no parent): the root of its tree. */
  VT.topOf = (t) => (t && VT.B ? VT.B.ancestors(t.id)[0] || t : null);
  /** How long the oldest thing waiting on you has waited, seconds: the age of state.json's answer.waiting.oldest, a
   *  time vt state gave (null: no recorded time). Formatting a given time as an age is all the page does. */
  VT.needAge = (t) => VT.secondsSince(t && t.needs_you ? t.needs_you.oldest_ts : null);
  /** How many things wait on you: state.json's answer.waiting.count, never a count made here. */
  VT.needCount = (t) => (t && t.needs_you ? t.needs_you.open || 0 : 0);
  /** Live sessions: state.json's sessions.live as vt state gave it, or null when it is unknown (a stale live file, an
   *  adapter that does not see every session, nothing ingested).
   *  WHY never a count made here (round 3, P6): this fell back to counting t.sessions when sessions.live was null, and
   *  a summary carries no sessions, so unknown read 0 and the sidebar said nothing at all. */
  VT.liveCount = (t) => (t && typeof t.sessions_live === 'number' ? t.sessions_live : null);
  /** The live count a row that stands for a whole subtree shows (a folded sidebar row, a Board lane, a Cards header):
   *  state.json's rollup.live over the subtree for a track with sub-tracks (null when unknown, or in a bundle written
   *  before the field), else the track's own (VT.liveCount). */
  VT.subtreeLive = (t) => {
    if (!t || !(t.children || []).length || !t.rollup) return VT.liveCount(t);
    return typeof t.rollup.live === 'number' ? t.rollup.live : null;
  };

  /** The dot a track wears in the sidebar and lists, Claude's meanings: awaiting > error > running > ready > idle.
   *  `seenAt(id)` is when this viewer last opened the track (VT.seenAt when left out): "ready" is new since then. */
  VT.trackDot = (t, seenAt) => {
    const w = t.state.word;
    if (w === 'needs_you') return 'awaiting';
    if (w === 'error') return 'error';
    // WHY a track working only because another machine reports it still blinks: the dot is the track's derived state
    // (B2's contract); the "as of" lives on its sessions' still dots and in its why.
    if (w === 'working') return 'running';
    if (w === 'done' || w === 'archived') return 'done';
    if (w === 'paused') return 'idle';   // a person's verdict: never "new since you looked"
    if (VT.isUnread(t, seenAt)) return 'ready';
    return 'idle';
  };
  VT.sessionDot = (s) => {
    const w = s.state.word;
    // Another machine's session (r3): never Claude's blinking "running" (that means live here); a still dot says
    // "working as of its host's last report" (VT.asOf prints how old).
    if (s.remote) return s.remote.current && w === 'working' ? 'asof' : (w === 'ended' ? 'done' : 'idle');
    if (w === 'needs_you') return 'awaiting';
    if (w === 'error') return 'error';
    if (w === 'working') return 'running';
    // WHY its own dot (round 3, rig): a session whose liveness is unknown wore the ended ring, title and dimming
    if (w === 'unknown') return 'unknown';
    return 'idle';
  };
  /** A session's liveness as words for its dot's hover: live (and its status), ended, or unknown, never ended for null. */
  VT.liveTitle = (s) => (s.live === true ? `live · ${s.status || 'unknown status'}${s.waiting_for ? ' (' + s.waiting_for + ')' : ''}`
    : s.live === false ? 'ended (no live process)'
      : 'live unknown (no process proof, or its machine\'s live file is stale or does not list every session)');
  /** A session row's name: its own title; an untitled subagent "subagent of <its parent's name>" (its parent's row
   *  when `byId` has it, else the parent's own id); any other untitled session the first 8 characters of its own id.
   *  WHY (round 3): every untitled subagent row read the first 8 characters after "claude-code:" of its sid, which is
   *  its PARENT's id, so 85 rows on aruco-studio read like their parent and like each other. A sid stays opaque here:
   *  only a top-level sid's own id is shortened, never a subagent's split. */
  VT.sessionName = (s, byId, depth = 0) => {
    if (s.title) return s.title;
    const short = (sid) => (sid ? String(sid).slice(String(sid).indexOf(':') + 1).slice(0, 8) : 'an unknown session');
    if (s.parent || s.kind === 'subagent') {
      const p = s.parent && byId ? byId.get(s.parent) : null;
      return `subagent of ${p && depth < 8 ? VT.sessionName(p, byId, depth + 1) : short(s.parent)}`;
    }
    return short(s.id);
  };
  /** "as of 3 min ago" for another machine's session: its host's last report, never a live claim. */
  VT.asOf = (s) => (s && s.remote ? `as of ${VT.ago(s.remote.as_of)}` : '');
  VT.remoteTitle = (s) => s.remote ? `on ${s.remote.host}: last reported as of ${VT.ago(s.remote.as_of)}; not observed live from here` : '';
  /** The machines a track runs on, besides this one (a bundle names them per session, in the track file). */
  VT.hostChips = (t) => (t.hosts || []).map((h) => `<span class="hostchip old" data-testid="vt-host-chip" title="${VT.esc(`runs on ${h.host}, as of ${h.as_of ? VT.ago(h.as_of) : 'unknown'}`)}">${VT.esc(h.host)}</span>`).join('');
  VT.dotTitle = (t) => `${VT.WORD[t.state.word] || t.state.word}: ${t.state.why}`;
  /** A track's state as VT.ui.stateWord's props. The page derives the count, the wait and the dot from the documents
   *  (the home document's clock, this viewer's "seen" times), so the part itself reads nothing. */
  VT.stateProps = (t) => ({
    word: t.state.word, why: t.state.why, dot: VT.trackDot(t), needCount: VT.needCount(t),
    waitingSeconds: t.state.word === 'needs_you' ? VT.needAge(t) : null,
    waitTitle: t.state.word === 'needs_you' && VT.needAge(t) == null ? 'nothing waiting has a recorded ask time' : null,
    href: `#/review?track=${encodeURIComponent(t.id)}`,
  });

  /** How to open a session: the links its ADAPTER built (a track file's session `open[]`: {label, href} or {label,
   *  command}), never ones this page makes up, so the page names no agent (PEP 0011 §2.3, "open[]"). An href opens;
   *  a command copies. Absent, not greyed, when the bundle grants no open_links (an export never does). */
  VT.openLinks = (s, max) => {
    if (!(VT.B && VT.B.can('open_links'))) return '';
    const links = (Array.isArray(s.open) ? s.open : []).slice(0, max || 4);
    const out = links.map((o) => {
      const label = VT.esc(o.label || 'Open');
      if (o.href) {
        const web = /^https?:/i.test(o.href);
        return `<a class="openag" data-testid="vt-open-link" href="${VT.esc(o.href)}"${web ? ' target="_blank" rel="noopener"' : ''} title="${VT.esc(o.href)}">${VT.ui.icon({ name: 'open' })}${label}</a>`;
      }
      if (o.command) return `<button class="openag" data-act="copy" data-testid="vt-open-command" data-text="${VT.esc(o.command)}" title="${VT.esc(o.command)}">${VT.ui.icon({ name: 'copy' })}${label}</button>`;
      return '';
    }).filter(Boolean);
    return out.length ? out.join('') : '<span class="openag none" title="its adapter gave no way to open it">no link</span>';
  };

  /** The one Open a dense row has room for: the adapter's first link. */
  VT.openPrimary = (s) => VT.openLinks(s, 1);

  // ------------------------------------------------------------------ components (VT.ui): props -> HTML string
  // The page's primitives (docs/peps/0005, "Component conventions"; Storybook's Components layer). Each is a pure
  // function of its props: no reads of VT.doc, VT.S, localStorage or fetch, so a story renders it from args and the
  // home's whole-page re-render can call it every 10 s. Safe defaults: a missing prop renders the "unknown" state,
  // and a kind the part does not know renders a labelled fallback, never an empty slot.
  VT.ui = VT.ui || {};
  const esc = VT.esc;

  /**
   * @typedef {Object} IconProps
   * @property {string} name   a key of VT.P (an unknown name draws a dashed placeholder square, named in data-icon-missing)
   * @property {number} [size] px; the home draws 15 (svg.i)
   * @property {string} [cls]  extra classes
   */
  /** A 24-unit stroke icon in currentColor; decoration (aria-hidden): the word beside it carries the meaning.
   *  @param {IconProps} props */
  VT.ui.icon = ({ name, size, cls } = {}) => {
    const known = Object.prototype.hasOwnProperty.call(P, name);
    const style = size != null ? ` style="width:${+size}px;height:${+size}px"` : '';
    const body = known ? P[name] : '<rect x="5" y="5" width="14" height="14" rx="3" stroke-dasharray="2.5 2.5"/>';
    return `<svg class="i${cls ? ' ' + cls : ''}" viewBox="0 0 24 24" aria-hidden="true"${known ? '' : ` data-icon-missing="${esc(name)}"`}${style}>${body}</svg>`;
  };

  /** The kinds a status slot knows (tokens.css, "Claude's status dots"); 'unknown' is a state vt state could not
   *  observe (a session whose liveness is unknown), drawn as a "?" in the slot, never as idle or ended. */
  VT.DOTS = ['awaiting', 'running', 'ready', 'idle', 'error', 'done', 'asof', 'unknown'];
  /**
   * @typedef {Object} StatusDotProps
   * @property {'awaiting'|'running'|'ready'|'idle'|'error'|'done'|'asof'|'unknown'} kind  any other kind renders "?"
   *   with its name
   * @property {string} [title] hover text: the derived state's reason
   */
  /** Claude's status slot, the one dot every track and session row leads with.
   *  @param {StatusDotProps} props */
  VT.ui.statusDot = ({ kind, title } = {}) => {
    if (!VT.DOTS.includes(kind)) {
      const said = title || `unknown status${kind ? `: ${kind}` : ''}`;
      return `<span class="sd unknown" data-dot="unknown"${kind ? ` data-kind="${esc(kind)}"` : ''} role="img" aria-label="${esc(said)}" title="${esc(said)}"><b aria-hidden="true">?</b></span>`;
    }
    if (kind === 'unknown') {
      const said = title || 'unknown';
      return `<span class="sd unknown" data-dot="unknown" role="img" aria-label="${esc(said)}" title="${esc(said)}"><b aria-hidden="true">?</b></span>`;
    }
    return `<span class="sd ${kind}" data-dot="${kind}"${title ? ` title="${esc(title)}"` : ''}>${kind === 'error' ? WARN : '<i></i>'}</span>`;
  };

  /**
   * @typedef {Object} AgeBadgeProps
   * @property {number|null} seconds how long it has waited; null (unknown) renders nothing, never "0m"
   * @property {string} [title]      hover text; "waiting <duration>" when left out
   */
  /** How long something has waited: a clock and a short duration, heavier after 2 h and again after a day.
   *  @param {AgeBadgeProps} props */
  VT.ui.ageBadge = ({ seconds, title } = {}) => {
    if (seconds == null || !isFinite(seconds)) return '';
    const cls = seconds >= 86400 ? 'a2' : seconds >= 7200 ? 'a1' : '';
    // the badge floors its age (VT.short, the one formatter VT.ago reads too); the hover keeps the full wait, to the
    // minute (truthful rendering: a value cut for room stays one step away)
    return `<span class="age ${cls}" title="${esc(title || 'waiting ' + VT.dur(seconds))}">${VT.ui.icon({ name: 'clock' })}${VT.short(seconds)}</span>`;
  };

  /**
   * @typedef {Object} HealthProps
   * @property {'green'|'yellow'|'red'|'none'} color track.health.color; any other value reads "unknown"
   */
  /** A track's health word with its icon: On track, At risk, Off track, or a dash when no rule applies.
   *  @param {HealthProps} props */
  VT.ui.health = ({ color } = {}) => (Object.prototype.hasOwnProperty.call(VT.HEALTH, color)
    ? `<span class="hl ${color}">${VT.ui.icon({ name: color })}${VT.HEALTH[color]}</span>`
    : `<span class="hl none" title="${esc(`health "${color == null ? '' : color}" is not one this page knows`)}">${VT.ui.icon({ name: 'none' })}unknown</span>`);

  /**
   * @typedef {Object} StateWordProps
   * @property {string} word             track.state.word (VT.WORD's keys); any other word reads "unknown"
   * @property {string} [why]            track.state.why, on hover
   * @property {string} [dot]            the status slot's kind (VT.trackDot); needs_you is always "awaiting"
   * @property {number} [needCount]      decisions waiting (needs_you only)
   * @property {number|null} [waitingSeconds] the oldest one's age (needs_you only); null: no badge
   * @property {string|null} [waitTitle] the age badge's hover text
   * @property {string} [href]           where "Needs you" links (Review, filtered to the track)
   * @property {boolean} [plain]         no link (where a link would be wrong)
   * @property {boolean} [noCount]       "Needs you" with no count after it (the bundle gives none for this word)
   */
  /** A track's derived state in one word, its dot first; "Needs you" links to Review and says how many and how long.
   *  VT.stateProps(track) derives the props from a home-document track.
   *  @param {StateWordProps} props */
  VT.ui.stateWord = ({ word, why, dot, needCount, waitingSeconds, waitTitle, href, plain, noCount } = {}) => {
    if (word === 'needs_you') {
      // noCount: the bundle carries no count for this word (a subtree's roll-up written before contract F): no number
      const inner = `${VT.ui.statusDot({ kind: 'awaiting' })}${VT.WORD[word]}${noCount ? '' : ` · ${needCount == null ? 'unknown' : needCount}`}`;
      const shown = plain || !href ? `<span class="stw needs_you">${inner}</span>`
        : `<a class="stw needs_you needs" href="${esc(href)}" title="${esc(why)} · open Review">${inner}</a>`;
      return shown + ' ' + VT.ui.ageBadge({ seconds: waitingSeconds, title: waitTitle || null });
    }
    const known = Object.prototype.hasOwnProperty.call(VT.WORD, word);
    const title = why || (known ? '' : `state "${word == null ? '' : word}" is not one this page knows`);
    return `<span class="stw ${esc(word)}" title="${esc(title)}">${VT.ui.statusDot({ kind: dot || (known ? 'idle' : 'unknown') })}${known ? VT.WORD[word] : 'unknown'}</span>`;
  };

  /**
   * @typedef {Object} SparklineProps
   * @property {(number|null)[]} values readings in order; null is a reading not taken (a gap, never a zero)
   * @property {number|null} [target]   a dashed hairline at this value
   * @property {number} [width=120]     px
   * @property {number} [height=28]     px
   * @property {string} [label]         the accessible name: with it the SVG is role="img", without it aria-hidden (its host labels it)
   * @property {'higher'|'lower'} [better] which way is better: a faint band on that side of the target
   * @property {boolean} [stale]        the last reading is old: its dot is drawn hollow
   * @property {string} [cls]           extra classes
   */
  /** A trend without axes: the readings, a hairline for the target, a dot on the last reading. No reading at all draws
   *  a dashed rule, never a line at 0.
   *  @param {SparklineProps} props */
  VT.ui.sparkline = ({ values, target = null, width = 120, height = 28, label, better, stale, cls = '' } = {}) => {
    const w = width, h = height, pad = 2;
    const points = (values || []).map((y, x) => ({ x, y }));
    const pts = points.filter((p) => p.y != null && isFinite(p.y));
    const klass = `spark ${cls}${stale ? (cls ? ' ' : '') + 'stale' : ''}`;
    const named = label ? `${label}${better === 'higher' || better === 'lower' ? ` · ${better} is better` : ''}${stale ? ' · the last reading is stale' : ''}` : '';
    const a11y = label ? ` role="img" aria-label="${esc(named)}"` : ' aria-hidden="true"';
    if (!pts.length) return `<svg class="${klass}" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}"${a11y}><line x1="0" x2="${w}" y1="${h / 2}" y2="${h / 2}" class="spark-none"/></svg>`;
    const xs = points.map((p) => p.x), ys = pts.map((p) => p.y).concat(target != null ? [target] : []);
    const x0 = Math.min(...xs), x1 = Math.max(...xs);
    let y0 = Math.min(...ys), y1 = Math.max(...ys);
    if (y0 === y1) { y0 -= 1; y1 += 1; }
    const X = (x) => pad + (x1 === x0 ? (w - 2 * pad) / 2 : ((x - x0) / (x1 - x0)) * (w - 2 * pad));
    const Y = (y) => h - pad - ((y - y0) / (y1 - y0)) * (h - 2 * pad);
    let d = '', pen = false;
    for (const p of points) {
      if (p.y == null || !isFinite(p.y)) { pen = false; continue; }
      d += `${pen ? 'L' : 'M'}${X(p.x).toFixed(1)} ${Y(p.y).toFixed(1)} `; pen = true;
    }
    const last = pts[pts.length - 1];
    const ty = target != null ? Y(target) : null;
    const band = ty != null && (better === 'higher' || better === 'lower')
      ? `<rect class="spark-better" x="0" width="${w}" y="${better === 'higher' ? 0 : ty.toFixed(1)}" height="${(better === 'higher' ? ty : h - ty).toFixed(1)}"/>` : '';
    const tgt = ty != null ? `<line class="spark-target" x1="0" x2="${w}" y1="${ty.toFixed(1)}" y2="${ty.toFixed(1)}"/>` : '';
    return `<svg class="${klass}" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}"${a11y}>${band}${tgt}<path d="${d}"/><circle${stale ? ' class="spark-stale"' : ''} cx="${X(last.x).toFixed(1)}" cy="${Y(last.y).toFixed(1)}" r="2"/></svg>`;
  };

  // ------------------------------------------------------------------ fetch cache (detail documents, needs, roadmap)
  const cache = {};
  /** The cached JSON at url, fetching it when missing or older than ttl ms; re-renders when it arrives. */
  VT.load = (url, ttl) => {
    const e = cache[url] || (cache[url] = { data: null, error: null, at: 0, inflight: false, status: null });
    if (!e.inflight && (!e.at || Date.now() - e.at > (ttl == null ? 15000 : ttl))) {
      e.inflight = true;
      fetch(url, { headers: { Accept: 'application/json' }, cache: 'no-store' })
        .then(async (r) => {
          e.status = r.status;
          const body = await r.json().catch(() => null);
          if (!r.ok) throw new Error((body && (body.detail || body.error)) || `HTTP ${r.status}`);
          e.data = body; e.error = null;
        })
        .catch((err) => { e.error = err && err.message ? err.message : String(err); })
        .finally(() => { e.inflight = false; e.at = Date.now(); VT.render(); });
    }
    return e;
  };
  VT.invalidate = (prefix) => { for (const k of Object.keys(cache)) if (k.startsWith(prefix)) cache[k].at = 0; };

  // ------------------------------------------------------------------ open <details> across the whole-page re-render
  /** The keys of the <details data-keep="key"> open under root (read before a re-render replaces them). */
  VT.keptOpen = (root) => new Set(root ? [...root.querySelectorAll('details[data-keep][open]')].map((d) => d.dataset.keep) : []);
  /** Re-opens the <details data-keep> whose key was open before the re-render. */
  VT.reopen = (root, kept) => { if (root && kept && kept.size) for (const d of root.querySelectorAll('details[data-keep]')) if (kept.has(d.dataset.keep)) d.open = true; };

  // ------------------------------------------------------------------ the focused field across the whole-page re-render
  /* WHY: the page re-renders whole every 10 s (app.js) and on any late answer, and replacing the node under a typist drops
     the focus, so the rest of a name typed in two halves goes nowhere (the New track dialog). One guard here instead of one
     per dialog. A field is found again by its data-testid or id, and only when that is unique on both sides of the render.
     Not for the inline rename input: its Enter / Esc / blur listeners live on the node itself, so app.js holds the whole
     render back while it has focus (rename.js) and a fresh node could not take over. */
  const FIELD = 'input, textarea, select';
  const NO_TEXT = new Set(['checkbox', 'radio', 'range', 'file', 'button', 'submit', 'reset', 'image', 'color', 'hidden']);
  const fieldKey = (el) => (el.dataset.testid && el.dataset.testid !== 'vt-rename' ? `[data-testid="${CSS.escape(el.dataset.testid)}"]` : el.id ? `#${CSS.escape(el.id)}` : null);
  /** The focused field under root (before a re-render replaces it): how to find it again, and what the person had done to it. */
  VT.keptFocus = (root) => {
    const el = document.activeElement;
    if (!root || !el || !el.matches || !el.matches(FIELD) || !root.contains(el)) return null;
    const key = fieldKey(el);
    if (!key || root.querySelectorAll(key).length !== 1) return null;
    const kept = { key, value: el.value, scrollTop: el.scrollTop };
    if (el.matches('textarea, input') && !NO_TEXT.has(el.type)) {
      try { kept.range = [el.selectionStart, el.selectionEnd, el.selectionDirection]; } catch (err) { /* a type with no caret (number, email) */ }
    }
    return kept;
  };
  /** Puts focus, value, caret and selection back on the field that replaced the focused one. */
  VT.refocus = (root, kept) => {
    if (!root || !kept) return;
    const els = root.querySelectorAll(kept.key);
    if (els.length !== 1 || !els[0].matches(FIELD) || els[0] === document.activeElement) return;
    const el = els[0];
    if (el.value !== kept.value) el.value = kept.value;
    el.focus({ preventScroll: true });
    if (kept.range) { try { el.setSelectionRange(kept.range[0], kept.range[1], kept.range[2] || 'none'); } catch (err) { /* ok */ } }
    el.scrollTop = kept.scrollTop;
  };

  // ------------------------------------------------------------------ the reader's place across a re-render
  /* WHY (Zach, 2026-10-29, fb-b64dda95: "The dashboard randomly shifts and moves while I'm reading it"; vibetracks.1):
     the page is re-rendered whole on every push and every 10 s. That removes the node the browser's own scroll
     anchoring holds (CSS Scroll Anchoring), so whatever above the reader grew or shrank in the new markup (a claim
     landing in the column beside the dashboard, a rule of the road, a sub-track's line) moved everything the reader
     was looking at: 84 px per claim for a reader at the README (tests/browser/still_while_read.mjs, Nov 25). So the
     render (app.js, and the stories' copy of it) keeps the reader's place the way the browser would: before the new markup, the parts that start on screen
     and name themselves uniquely (a section, a KPI, a test id, a heading's or paragraph's words); after it (and after
     the area's own after(), which puts the kept dashboard back), the window scrolls by however far the first of them
     that is still there moved. At the very top (scrollY 0) nothing is above the reader and nothing is done: the head's
     own lines keep their height instead (pages.css .pg-tsub). A row added on screen still pushes what is under it:
     it lands in place, where the reader sees it. */
  const PLACE = '[data-section], [data-kpi], [data-testid], h1, h2, h3, p';
  const placeSig = (el) => (el.dataset.section ? `[data-section="${CSS.escape(el.dataset.section)}"]`
    : el.dataset.kpi ? `[data-kpi="${CSS.escape(el.dataset.kpi)}"]${el.dataset.testid ? `[data-testid="${CSS.escape(el.dataset.testid)}"]` : ''}`
      : el.dataset.testid ? `[data-testid="${CSS.escape(el.dataset.testid)}"]` : el.tagName.toLowerCase());
  // WHY no words for a section or a KPI row: its words are the live part (a value, an age); its name is enough
  const placeKey = (el) => (el.dataset.section || el.dataset.kpi ? '' : (el.textContent || '').trim().slice(0, 60));
  /** The parts that start on screen and name themselves uniquely under scope, top first (at most eight; none at the
   *  top), and the scroll of each inner scroller that asks to keep it (data-keep-scroll="<key>", the claims column). */
  VT.readerPlace = (scope) => {
    const out = [];
    out.scrollers = scope ? [...scope.querySelectorAll('[data-keep-scroll]')].filter((el) => el.scrollTop > 0).map((el) => ({ key: el.dataset.keepScroll, top: el.scrollTop })) : [];
    if (!scope || window.scrollY <= 0) return out;
    const onScreen = [];
    for (const el of scope.querySelectorAll(PLACE)) {
      const r = el.getBoundingClientRect();
      if (r.height > 0 && r.top >= 0 && r.top < window.innerHeight) onScreen.push({ el, top: r.top });
      if (onScreen.length >= 40) break;
    }
    onScreen.sort((a, b) => a.top - b.top);
    for (const { el, top } of onScreen) {
      const sig = placeSig(el), key = placeKey(el);
      const same = [...scope.querySelectorAll(sig)].filter((x) => placeKey(x) === key);
      if (same.length === 1) out.push({ sig, key, top });
      if (out.length >= 8) break;
    }
    return out;
  };
  /** After the new markup: each kept scroller back where it was, then the window scrolled by the smallest move among
   *  those parts that are still there. WHY the smallest: a part above the reader that grew moves every one of them by
   *  the same amount, which is what is taken back; a row added on screen moves only the parts under it, and the ones
   *  above it, which did not move, say the window must stay (taking back the larger move would lift what the reader
   *  sees above the new row instead). */
  VT.keepPlace = (scope, place) => {
    if (!scope || !place) return;
    for (const s of place.scrollers || []) {
      const el = scope.querySelector(`[data-keep-scroll="${CSS.escape(s.key)}"]`);
      if (el) el.scrollTop = s.top;
    }
    let moved = null;
    for (const p of place) {
      const same = [...scope.querySelectorAll(p.sig)].filter((x) => placeKey(x) === p.key && x.getBoundingClientRect().height > 0);
      if (same.length !== 1) continue;
      const d = same[0].getBoundingClientRect().top - p.top;
      if (moved == null || Math.abs(d) < Math.abs(moved)) moved = d;
    }
    if (moved != null && Math.abs(moved) >= 0.5) window.scrollTo({ top: window.scrollY + moved, left: window.scrollX, behavior: 'instant' });
  };


  // ------------------------------------------------------------------ routing + areas
  VT.pages = {};
  VT.page = (name, spec) => { VT.pages[name] = spec; };
  VT.actions = {};
  // A link written before Oct 25 named a top-level track's page "#/<word>/<id>" and Review's one-tree run
  // "&<word>=<id>" with this word. Deprecated (PEP 0011 §14): it is read in an old link and rewritten, never written
  // or shown (tests/test_tracks_only.py allows it on this one line).
  const OLD_WORD = 'project';
  /** An old link as the page names it now: "#/track/<id>" for a top-level track's old page, "&top=<id>" for Review's
   *  old one-tree run, every other part kept as written; null when the hash is already the page's own.
   *  WHY rewritten rather than routed (Zach, Oct 25: "lets just have one concept. that of a track"): there is one
   *  page per track, so the address bar, a copied link and every part that reads the route (the side peek's KPI,
   *  feature and test views ask for a track page) see "#/track/<id>", never a second route. */
  VT.canonicalHash = (hash) => {
    const raw = String(hash || '').replace(/^#/, '');
    const at = raw.indexOf('?');
    const path = at < 0 ? raw : raw.slice(0, at);
    let qs = at < 0 ? '' : raw.slice(at + 1);
    const parts = path.split('/').filter(Boolean);
    const to = parts[0] === OLD_WORD && parts[1] ? `/track/${parts[1]}` : path;
    if (parts[0] === 'review' && qs) {
      const params = new URLSearchParams(qs);
      if (params.has(OLD_WORD)) {
        if (!params.has('top')) params.set('top', params.get(OLD_WORD));
        params.delete(OLD_WORD);
        qs = params.toString();
      }
    }
    const out = `#${to}${qs ? `?${qs}` : ''}`;
    return out === `#${raw}` ? null : out;
  };
  /** The route a hash names: Home, Review, Issues, or a track's page (the one page every track has). */
  VT.routeOf = (hash) => {
    const raw = (VT.canonicalHash(hash) || hash || '#/').replace(/^#/, '');
    const [path, qs] = raw.split('?');
    const parts = path.split('/').filter(Boolean).map(decodeURIComponent);
    const query = {};
    new URLSearchParams(qs || '').forEach((v, k) => { query[k] = v; });
    if (parts[0] === 'review') return { name: 'review', id: null, query };
    // WHY two words for one page: it was Issues until PEP 0018 named it Feedback (Zach, 2026-10-29: "I like the word
    // feedback"); a link written before still opens it
    if (parts[0] === 'issues' || parts[0] === 'feedback') return { name: 'issues', id: null, query };
    // PEP 0034: the release register, Home's third tab
    if (parts[0] === 'releases') return { name: 'releases', id: null, query };
    if (parts[0] === 'track' && parts[1]) {
      // PEP 0028 §8: after a box's id, the page of its site ("landing", or the page's own path, its trailing "/" kept:
      // "comparison/" is a folder's page, "comparison" a file); none is the page the track opens on. A note's page
      // has no pages and ignores it.
      const tail = (/^\/*track\/[^/]+\/*(.*)$/.exec(path) || [])[1] || '';
      let page = '';
      try { page = decodeURIComponent(tail); } catch (e) { page = ''; }
      return page ? { name: 'track', id: parts[1], query, page } : { name: 'track', id: parts[1], query };
    }
    return { name: 'home', id: null, query };
  };
  VT.parseRoute = () => VT.routeOf(location.hash);
  /** Rewrites an old link in the address bar in place (replaceState: no history entry, no hashchange); app.js calls it
   *  on every hash change, before it reads the route. Returns whether it rewrote. */
  VT.redirectOld = () => {
    const to = VT.canonicalHash(location.hash);
    if (!to) return false;
    try { history.replaceState(history.state, '', `${location.pathname}${location.search}${to}`); return true; } catch (e) { return false; }
  };
  VT.redirectOld();
  VT.route = VT.parseRoute();
  VT.go = (hash) => { if (location.hash !== hash) location.hash = hash; else VT.render(); };

  // ------------------------------------------------------------------ toast + copy
  VT.toastMsg = null;
  let toastTimer = null;
  VT.toast = (msg) => { VT.toastMsg = msg; clearTimeout(toastTimer); toastTimer = setTimeout(() => { VT.toastMsg = null; VT.render(); }, 3200); VT.render(); };
  VT.copy = async (text, what) => {
    try { await navigator.clipboard.writeText(text); } catch (e) {
      const area = document.createElement('textarea'); area.value = text; document.body.appendChild(area); area.select();
      try { document.execCommand('copy'); } finally { area.remove(); }
    }
    VT.toast(what ? `Copied ${what}` : 'Copied: ' + (text.length > 120 ? text.slice(0, 117) + '…' : text));
  };
})();
