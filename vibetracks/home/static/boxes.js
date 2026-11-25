/* Vibe Tracks home · boxes are the tracks (PEP 0024).

   Zach, Nov 24 2026: "All vieb tracks now is though is just a side bar" and "on my computer I basically like download the
   blackbox agent repos / And when you click each page that is eaxactly what it ends up showing." A track is a box (a
   black-box agent repo on this machine); Vibe Tracks owns the tree over them in its own file, <vt home>/tree.json, and a
   box holds nothing for it ("None of the agents should have a vibetracks.toml").

   What this file does, and nothing else:
   - reads GET tree.json every second (an ETag: a 304 until something changed), so a hand edit of the file, a `vt tree`
     in a shell or a box's own status.json shows in the sidebar within a second, never by a reload;
   - draws the sidebar's tracks from it, with sidebar.js's own trackRow (one row look for boxes and notes, so the
     sidebar's style is one style): Pinned (pin order), the tree, then each named section; archived boxes hidden;
   - opens a box at #/track/<id> (the route every track has) as that box's own site in the main pane, in an iframe that
     lives outside the page's re-rendered root (so the 10 s re-render never reloads it) on the OTHER loopback name, so a
     box's code can neither read this page's token nor call act/*; its site changing on disk reloads only the frame;
   - the row menu's tree verbs, a drag that moves a row between rows or onto one, the view menu's New section, the
     Delete confirmation, and vt add's half in the New track dialog: each is POST act/tree, the same core.boxes.apply as
     `vt tree` (parity, core/parity.py TREE_WRITES);
   - the New track dialog itself where the tree lists boxes (PEP 0026): the `vt new` its fields make, Copy, and Create,
     which is act/tree new (core.boxes.make, the function `vt new` runs); a track new to the tree unfolds its parent;
   - Claude's ··· menu item for item (PEP 0027 §2: Open in ›, Pin P, Mark as unread U, Rename R, Fork F, Move up/down,
     Move to section ›, Pause Z, Archive A, Delete D), and a paused row's look (§3: the pause glyph in the dot's slot).
   NOT here: the view menu's grouping and sorting, Headless Tree under the drag. The roll-ups (a parent's pip and agents,
   PEP 0025) are vt serve's (tree.json `rollup`); sidebar.js draws them, rollups.js the pages.
   The drag is a small pointer handler over act/tree's move, to be swapped for Headless Tree's core (PEP 0024 §8). */
(function () {
  'use strict';
  const VT = window.VT;
  const esc = VT.esc;
  const POLL_MS = 1000;
  const X = (VT.boxes = {});
  let view = null;              // GET tree.json as it was last read
  let byId = new Map();
  let reading = null;           // the read in flight, if any

  // ------------------------------------------------------------------ the tree file, as vt serve reads it
  function poll() {
    if (document.hidden) return Promise.resolve();
    if (!reading) reading = read().finally(() => { reading = null; });
    return reading;
  }
  /** A read that starts after this moment (a write's own result, never the read already in flight before it). */
  async function fresh() {
    if (reading) await reading;
    return poll();
  }
  async function read() {
    // WHY a time limit: one read that never answers (a stalled keep-alive, vt serve restarting mid-reply) would hold
    // `reading` for good, and the sidebar would stop seeing new boxes (S4.4: on screen within a few seconds)
    const ctl = window.AbortController ? new AbortController() : null;
    const limit = ctl ? setTimeout(() => ctl.abort(), 4000) : null;
    try {
      const r = await fetch('tree.json', { cache: 'no-cache', headers: { Accept: 'application/json' }, signal: ctl ? ctl.signal : undefined });
      if (r.status === 404) { if (view) { view = null; byId = new Map(); VT.render(); } return; }
      if (!r.ok) return;
      const next = await r.json();
      if (view && next.version === view.version) return;
      const was = view;
      view = next;
      byId = new Map(next.tracks.map((t) => [t.id, t]));
      if (was) { const old = new Set(was.tracks.map((t) => t.id)); next.tracks.forEach((t) => { if (!old.has(t.id)) reveal(t.id); }); }
      // WHY no render mid-drag: the rows under the pointer are what the drop is measured against
      if (!drag || !drag.active) VT.render();
      if (was) live(was);
    } catch (e) { /* vt serve restarting, or the read ran out of time: the next second asks again */ } finally {
      if (limit) clearTimeout(limit);
    }
  }
  X.refresh = poll;

  X.active = () => !!(view && view.tracks.length);
  X.has = (id) => X.active() && byId.has(id);
  X.nameOf = (id) => { const t = byId.get(id); return t ? (t.label || t.title) : id; };
  /** PEP 0025: the sidebar Feedback row's count, vt serve's sum of every listed box's open feedback notes (null: no tree). */
  X.feedbackOpen = () => (view && typeof view.feedback_open === 'number' ? view.feedback_open : null);
  const shown = () => (view ? view.tracks.filter((t) => !t.archived || VT.S.boxArchived) : []);

  // ------------------------------------------------------------------ boxes as the rows sidebar.js draws
  /** A box as a track object for sidebar.js's trackRow and VT.treeOf: its own title and state (the box's files, read by
   *  vt serve), its parent the nearest one shown. Live sessions are not observed for a box: no count, never a 0. */
  function asTrack(t, parent) {
    return { id: t.id, title: t.label || t.title, box: t, state: t.state, tree: { parent }, children: [],
      last_action: t.updated ? { ts: t.updated } : null, summary: { sessions: { total_7d: null } }, sessions_live: null,
      rollup: null, needs_you: { open: t.waits || 0 } };
  }
  /** Where each shown box is drawn: 'pinned', 'section:<name>', or in the tree under its parent (null: a root). */
  function layout() {
    const list = shown();
    const here = new Map(list.map((t) => [t.id, t]));
    const vparent = (t) => {
      let p = t.parent;
      const seen = new Set([t.id]);
      while (p && !here.has(p) && !seen.has(p)) { seen.add(p); p = (byId.get(p) || {}).parent; }
      return p && here.has(p) ? p : null;
    };
    const pins = new Set(view.pinned);
    const place = (t) => (pins.has(t.id) ? 'pinned' : t.section ? `section:${t.section}` : null);
    const parentOf = new Map(list.map((t) => [t.id, vparent(t)]));
    const kids = new Map(list.map((t) => [t.id, []]));
    for (const t of list) { const p = parentOf.get(t.id); if (p && !place(t)) kids.get(p).push(t); }
    // the tree section's roots have no place and no parent shown; Pinned and a section hold what is placed there
    const roots = (where) => list.filter((t) => (where === null ? !place(t) && !parentOf.get(t.id) : place(t) === where));
    return { list, here, place, parentOf, kids, roots,
      pinned: view.pinned.map((id) => here.get(id)).filter(Boolean) };
  }
  X.tracks = () => { if (!view) return []; const L = layout(); return L.list.map((t) => asTrack(t, L.parentOf.get(t.id))); };
  X.track = (id) => { const t = byId.get(id); return t ? asTrack(t, t.parent) : null; };
  /** Home's rows for the boxes (views.js lists them before the notes): each box in the tree's own order and nesting
   *  (pins and sections are the sidebar's), with what Home's columns read. WHY no numbers of its own: a box's
   *  activity, KPIs and waits are on its own page; Home says so rather than showing a 0 nobody measured. */
  X.homeTracks = () => {
    if (!view) return [];
    const L = layout();
    return L.list.map((t) => Object.assign(asTrack(t, L.parentOf.get(t.id)), {
      children: L.list.filter((k) => L.parentOf.get(k.id) === t.id).map((k) => k.id),
      health: { color: 'none' }, headline: null, target: null, priority: null,
      progress: { value: null, unknown: 'on its own page' },
      answer: { moving: { why: 'a box: its own page shows its activity' }, improving: { why: 'on the box\'s own page' },
        waiting: { count: 0, why: 'a box: its waits are on its own page' } } }));
  };

  const folded = (key) => !!((VT.S.boxFold || {})[key]);
  /** Every row of a section, depth-first, through trackRow (sidebar.js), and the tree object trackRow reads. */
  function sectionRows(roots, L, r, ui, trackRow, key, cls = '') {
    const below = (t) => L.kids.get(t.id).flatMap((k) => [k, ...below(k)]);
    const tree = { kept: (x) => !x.box.archived, all: (x) => below(x.box).map((k) => asTrack(k, L.parentOf.get(k.id))),
      seenAt: ui.seenAt, kids: (x) => L.kids.get(x.id) };
    let h = '';
    const walk = (t, depth) => {
      const kids = L.kids.get(t.id);
      const open = VT.nodeOpen(t.id, kids.length, ui);
      h += trackRow(asTrack(t, depth ? L.parentOf.get(t.id) : null), r, depth, kids.length, open, tree, ui.doc, ui);
      if (open) kids.forEach((k) => walk(k, depth + 1));
    };
    roots.forEach((t) => walk(t, 0));
    return `<div class="stree${cls ? ' ' + cls : ''}" role="tree" aria-label="${esc(key)}" data-box-section="${esc(key)}"${key === 'Tracks' ? ' data-testid="vt-side-tree"' : ''}>${h}</div>`;
  }
  function header(key, label, opts = {}) {
    const fold = folded(key);
    const tools = opts.view ? `<span class="boxtools"><span class="boxview" role="button" tabindex="0" data-act="boxviewmenu" data-pop aria-haspopup="menu" aria-label="View options" title="View options: New section, show archived">${ICON.view}</span></span>`
      : opts.remove ? `<span class="boxtools"><span class="boxsecx" role="button" tabindex="0" data-act="boxsectionremove" data-name="${esc(opts.remove)}" aria-label="${esc('Remove the section ' + opts.remove)}" title="Remove this section (its tracks go back to the tree)">${VT.ui.icon({ name: 'x' })}</span></span>` : '';
    return `<div class="sgh boxsec" data-testid="${key === 'tracks' ? 'vt-side-tracks-header' : 'vt-side-section'}" data-key="${esc(key)}"><span class="boxsech" role="button" tabindex="0" data-act="boxfold" data-id="${esc(key)}" aria-expanded="${!fold}">${esc(label)}</span>${tools}</div>`;
  }
  /** The sidebar's tracks in box mode (sidebar.js calls this in place of its tree of notes). */
  X.rows = (r, ui, trackRow) => {
    const L = layout();
    let h = '';
    // WHY no second header under Pinned: the pinned rows head the one list of tracks, the rest right below them past a
    // faint line that takes no height, so every top-level row of the list sits at Claude's pitch from the next (S2.2
    // measures it from a pinned row to the row after it). The list's header is Pinned while anything is pinned, else
    // Tracks; either carries the view button. Named sections, below the list, have their own headers.
    if (L.pinned.length) {
      h += header('pinned', 'Pinned', { view: true });
      if (!folded('pinned')) h += sectionRows(L.pinned, L, r, ui, trackRow, 'Pinned');
      h += sectionRows(L.roots(null), L, r, ui, trackRow, 'Tracks', 'boxafterpins');
    } else {
      h += header('tracks', 'Tracks', { view: true });
      if (!folded('tracks')) h += sectionRows(L.roots(null), L, r, ui, trackRow, 'Tracks');
    }
    for (const name of view.sections) {
      const key = `section:${name}`;
      h += header(key, name, { remove: name });
      if (!folded(key)) h += sectionRows(L.roots(key), L, r, ui, trackRow, name);
    }
    if (X.naming) {
      h += `<div class="srow boxnaming"><span class="lead-slot"></span><input class="rn" data-testid="vt-box-name" aria-label="${esc(X.naming.what)}" placeholder="${esc(X.naming.what)}" autocomplete="off" spellcheck="false"></div>`;
    }
    if ((view.problems || []).length) {
      h += `<div class="boxprob" data-testid="vt-tree-problems" title="${esc(view.problems.join('\n'))}">${esc(view.problems.length === 1 ? view.problems[0] : `${view.problems.length} problems in the tree file`)}</div>`;
    }
    return h;
  };

  // ------------------------------------------------------------------ writes: POST act/tree, then read the file again
  async function tree(body, quiet) {
    let answer;
    try { answer = await VT.B.act('tree', body); } catch (e) { answer = { ok: false, body: { error: e.message || String(e) } }; }
    await fresh();
    if (!answer.ok) { VT.toast(`Not done: ${(answer.body && answer.body.error) || 'HTTP ' + answer.status}`); return null; }
    if (!quiet && answer.body && answer.body.said) VT.toast(answer.body.said);
    return answer.body;
  }
  X.rename = async (id, label) => {
    const said = await tree({ op: 'rename', id, label }, true);
    return said ? null : null;
  };

  // ------------------------------------------------------------------ the row menu (sidebar.js asks for a box's)
  const svg = (d) => `<svg class="i" viewBox="0 0 24 24" aria-hidden="true">${d}</svg>`;
  const ICON = {
    pin: svg('<path d="M9 3h6l-1 6 4 3v1H6v-1l4-3z"/><path d="M12 13v8"/>'),
    archive: svg('<rect x="3" y="4" width="18" height="4" rx="1"/><path d="M5 8v12h14V8M10 12h4"/>'),
    trash: svg('<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"/>'),
    up: svg('<path d="M12 19V5M6 11l6-6 6 6"/>'),
    down: svg('<path d="M12 5v14M6 13l6 6 6-6"/>'),
    section: svg('<path d="M4 6h16M4 12h10M4 18h7"/>'),
    view: svg('<path d="M4 7h16M7 12h10M10 17h4"/>'),
  };
  function item(icon, text, act, extra = '', key = '', cls = '') {
    return `<button class="mi${cls ? ' ' + cls : ''}" role="menuitem" data-act="${act}"${extra}${key ? ` data-key="${key}" aria-keyshortcuts="${key}"` : ''}><span class="sd">${icon}</span><span>${esc(text)}</span>${key ? `<span class="r mk">${key}</span>` : ''}</button>`;
  }
  // Claude's menus (PEP 0027 §2, Zach's screenshot of Claude Desktop, Nov 24): a word, its letter on the right, a › for a
  // submenu, separators between the groups, Delete in red, and no icons
  const SEP = '<div class="sep" role="separator"></div>';
  /** One of Claude's items: its words, its letter (run while the menu is open), or the › of a submenu. */
  function citem(text, act, { extra = '', key = '', cls = '', sub = '' } = {}) {
    const keyAttr = key ? ` data-key="${key}" aria-keyshortcuts="${key}"` : '';
    const subAttr = sub ? ` data-boxsub="${sub}" aria-haspopup="menu"` : '';
    const right = key ? `<span class="r mk">${key}</span>` : sub ? '<span class="r mchev" aria-hidden="true">›</span>' : '';
    return `<button class="mi${cls ? ' ' + cls : ''}" role="menuitem" data-act="${act}"${extra}${keyAttr}${subAttr}><span class="ml">${esc(text)}</span>${right}</button>`;
  }
  /** Claude's groups, the empty ones left out, a separator between two that have items. */
  const groups = (...gs) => gs.filter(Boolean).join(SEP);
  /** The visible siblings a row sits among in the tree section (Move up / Move down), or null outside it. */
  function siblingsOf(id) {
    const L = layout(), t = L.here.get(id);
    if (!t || L.place(t)) return null;
    const p = L.parentOf.get(id);
    const list = p ? L.kids.get(p) : L.roots(null);
    return { list: list.map((x) => x.id), parent: p };
  }
  /** The track object sidebar.js draws for a box (its dot reads the viewer's seen time; Mark as unread flips it). */
  const rowTrack = (t) => asTrack(t, t.parent);
  /** Claude's ··· menu for a box (PEP 0027 §2), item for item: Open in › | Pin P, Mark as unread U, Rename R, Fork F |
   *  Move up, Move down, Move to section › | Pause Z, Archive A, Delete D. What this page cannot do is absent, never
   *  greyed (docs/VIEWS.md); Open in and Mark as unread write nothing, so every viewer has them. */
  X.menu = (m) => {
    const t = byId.get(m.id);
    if (!t) return '';
    const can = VT.B && VT.B.can('edit');
    const pinned = view.pinned.includes(t.id);
    const at = ` data-id="${esc(t.id)}"`;
    const unread = VT.isUnread(rowTrack(t));
    const open = citem('Open in', 'boxsub', { extra: at, sub: 'open' });
    let mine = '';
    if (can) mine += pinned ? citem('Unpin', 'boxunpin', { extra: at, key: 'P' }) : citem('Pin', 'boxpin', { extra: at, key: 'P' });
    mine += unread ? citem('Mark as read', 'boxmarkread', { extra: at, key: 'U' }) : citem('Mark as unread', 'boxmarkunread', { extra: at, key: 'U' });
    if (can && VT.canRename()) mine += citem('Rename', 'boxrename', { extra: at, key: 'R' });
    if (can) mine += citem('Fork', 'boxfork', { extra: at, key: 'F' });
    let place = '';
    if (can) {
      const sib = siblingsOf(t.id);
      if (sib) {
        const i = sib.list.indexOf(t.id);
        if (i > 0) place += citem('Move up', 'boxmoveup', { extra: at });
        if (i >= 0 && i < sib.list.length - 1) place += citem('Move down', 'boxmovedown', { extra: at });
      }
      place += citem('Move to section', 'boxsub', { extra: at, sub: 'section' });
    }
    let end = '';
    if (can) {
      // WHY Pause right before Archive, and Z (vibetracks_agent PEP 0002; Zach, Nov 25: "in the 3 button menu You can give
      // like a pause/resume, archive, delete"): P is Pin's letter and Z is free
      end += t.paused ? citem('Resume', 'boxresume', { extra: at, key: 'Z' }) : citem('Pause', 'boxpause', { extra: at, key: 'Z' });
      end += t.archived ? citem('Unarchive', 'boxunarchive', { extra: at, key: 'A' }) : citem('Archive', 'boxarchive', { extra: at, key: 'A' });
      end += citem('Delete', 'boxdeleteask', { extra: at, key: 'D', cls: 'danger' });
    }
    const items = groups(open, mine, place, end);
    const anchor = document.querySelector(`[data-testid="vt-side-more"][data-node="${CSS.escape(m.key)}"]`);
    const b = m.at ? { left: m.at.x, bottom: m.at.y - 4 } : anchor ? anchor.getBoundingClientRect() : { left: m.left, bottom: m.bottom };
    const w = 232;
    const left = Math.max(8, Math.min(window.innerWidth - w - 8, b.left));
    const top = Math.max(8, Math.min(b.bottom + 4, window.innerHeight - 400));
    let h = `<div class="menu rowmenu clmenu" data-pop data-testid="vt-side-rowmenu" role="menu" aria-label="Actions" style="left:${left}px;top:${top}px;width:${w}px">${items}</div>`;
    if (X.sub && X.sub.id === t.id) h += X.sub.kind === 'open' ? openMenu(t) : sectionMenu(t);
    return h;
  };
  /** Where a submenu opens: beside its item, flipped to the left at the window's edge. */
  function subAt(w, n) {
    const s = X.sub;
    const left = s.x + w + 8 > window.innerWidth ? Math.max(8, s.left - w - 4) : s.x;
    const top = Math.max(8, Math.min(s.y - 5, window.innerHeight - 16 - 32 * n));
    return `left:${left}px;top:${top}px;width:${w}px`;
  }
  function sectionMenu(t) {
    let items = view.sections.map((name) => citem(name, 'boxsection', { extra: ` data-id="${esc(t.id)}" data-name="${esc(name)}"${t.section === name ? ' aria-checked="true"' : ''}` })).join('');
    if (t.section) items += citem('Back to the tree', 'boxsection', { extra: ` data-id="${esc(t.id)}" data-name=""` });
    items += (items ? SEP : '') + citem('New section…', 'boxnaming', { extra: ` data-kind="section" data-then="${esc(t.id)}"` });
    return `<div class="menu rowmenu clmenu boxsubmenu" data-pop data-testid="vt-box-sections" role="menu" aria-label="Move to section" style="${subAt(200, view.sections.length + 2)}">${items}</div>`;
  }
  /** The box's own site in a browser tab, the editors this machine has (vt serve looked: tree.json `openers`), its
   *  GitHub repo when its origin is one. Links only: Open in writes nothing. */
  const EDITORS = { vscode: 'VS Code', cursor: 'Cursor' };
  function openMenu(t) {
    const link = (text, href, extra = '') => `<a class="mi" role="menuitem" href="${esc(href)}" target="_blank" rel="noopener noreferrer" data-boxopen${extra}><span class="ml">${esc(text)}</span></a>`;
    let items = link('Browser tab', siteOf(t), ' data-testid="vt-box-open-site"');
    for (const scheme of view.openers || []) {
      if (EDITORS[scheme]) items += link(EDITORS[scheme], `${scheme}://file${encodeURI(t.folder.startsWith('/') ? t.folder : '/' + t.folder)}`);
    }
    if (t.repo_url) items += SEP + link('GitHub', t.repo_url, ' data-testid="vt-box-open-github"');
    return `<div class="menu rowmenu clmenu boxsubmenu" data-pop data-testid="vt-box-openin" role="menu" aria-label="Open in" style="${subAt(180, 4)}">${items}</div>`;
  }
  /** Hovering an item with a › opens its submenu beside it; hovering another item of the menu closes it. */
  document.addEventListener('pointerover', (ev) => {
    if (VT.pop !== 'rowmenu' || !VT.rowMenu || !X.has(VT.rowMenu.id)) return;
    const mi = ev.target.closest && ev.target.closest('[data-testid="vt-side-rowmenu"] .mi');
    if (!mi) return;
    if (mi.dataset.boxsub) {
      if (X.sub && X.sub.id === mi.dataset.id && X.sub.kind === mi.dataset.boxsub) return;
      const r = mi.getBoundingClientRect(), menu = mi.closest('.menu').getBoundingClientRect();
      X.sub = { id: mi.dataset.id, kind: mi.dataset.boxsub, x: menu.right - 2, y: r.top, left: menu.left };
      VT.render();
    } else if (X.sub) { X.sub = null; VT.render(); }
  });
  // a link of Open in opens its tab (or the editor); the menu then closes, as Claude's does
  document.addEventListener('click', (ev) => {
    if (!(ev.target.closest && ev.target.closest('a[data-boxopen]'))) return;
    setTimeout(() => { VT.pop = null; X.sub = null; VT.render(); }, 0);
  });

  /** A paused row's lead (PEP 0027 §3): two bars in the status dot's slot, in the muted ink; the hover says who paused
   *  it. WHY a glyph and not a grey dot: Claude has no paused row, and an idle dot is already a grey ring. */
  X.pausedLead = (rec) => `<span class="sd pausedot" data-testid="vt-side-paused">`
    + `<svg viewBox="0 0 10 10" width="10" height="10" role="img" aria-label="Paused"><title>Paused</title>`
    + '<rect x="2" y="1.5" width="2" height="7" rx="0.6"/><rect x="6" y="1.5" width="2" height="7" rx="0.6"/></svg></span>';
  /** "Paused by Zach from the page, Nov 25 08:10 · why": the row's hover. */
  X.pausedWhy = (rec) => {
    if (!rec) return '';
    const by = rec.by || {};
    const who = by.agent ? `${by.agent}${by.person ? ` (for ${by.person})` : ''}` : (by.person || 'someone');
    const when = rec.at ? new Date(rec.at) : null;
    const at = when && !isNaN(when) ? when.toLocaleString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }) : '';
    return `Paused by ${who}${by.via ? ` from the ${by.via === 'cli' ? 'shell' : 'page'}` : ''}${at ? `, ${at}` : ''}${rec.why ? ` · ${rec.why}` : ''}`;
  };

  // ------------------------------------------------------------------ the view menu, the delete confirmation
  X.overlay = (pop) => {
    if (pop === 'boxview' && view) {
      const v = X.viewAt || { left: 8, bottom: 80 };
      const items = (VT.B && VT.B.can('edit') ? item(VT.ui.icon({ name: 'plus' }), 'New section', 'boxnaming', ' data-kind="section"') : '')
        + item(ICON.archive, VT.S.boxArchived ? 'Hide archived' : 'Show archived', 'boxshowarchived', ` aria-checked="${!!VT.S.boxArchived}"`);
      return `<div class="menu rowmenu" data-pop data-testid="vt-box-viewmenu" role="menu" aria-label="View" style="left:${Math.max(8, v.left)}px;top:${v.bottom + 4}px;width:220px">${items}</div>`;
    }
    if (pop === 'boxdelete' && X.deleting && byId.has(X.deleting)) {
      const t = byId.get(X.deleting);
      return `<div class="dialog-scrim"><div class="dialog" data-pop role="dialog" aria-modal="true" data-testid="vt-box-delete" aria-label="${esc('Delete ' + X.nameOf(t.id))}">
        <div class="dh"><b>Delete ${esc(X.nameOf(t.id))}?</b></div>
        <p class="dsub">It leaves Vibe Tracks only. The box's folder <code>${esc(t.path)}</code> and its repo stay exactly as they are; its sub-tracks move up to its place. <code>vt add ${esc(t.path)}</code> lists it again.</p>
        <div class="dfoot"><button class="btn" data-act="boxcancel">Cancel</button><button class="btn primary danger" data-act="boxdelete" data-id="${esc(t.id)}" data-testid="vt-box-delete-confirm">Delete</button></div></div></div>`;
    }
    return null;
  };

  /** New track's other half (sidebar.js's dialog): `vt add` for a box that already exists, under the dialog's Under. */
  X.addBlock = () => (VT.B && VT.B.can('edit') ? `<div class="fl">Or add a box that exists <span class="faint">· its folder, or a git URL to clone (vt add)</span></div>
      <div class="boxadd"><input data-testid="vt-box-add" aria-label="A box's folder or git URL" placeholder="~/kestrel_grasp_agent or https://github.com/…" autocomplete="off" spellcheck="false"><button class="btn" data-act="boxadd" data-testid="vt-box-add-go">Add</button></div>` : '');

  // ------------------------------------------------------------------ New track: a new box (PEP 0026)
  // Zach, Nov 24: "Ok love this cool how it makes the CLI command that you copy and run..."; Oct 30: "I 100% should have
  // the option to just run it from within the GUI." The dialog writes the exact `vt new` its fields make, and Create
  // runs that same command (POST act/tree {op: new}: core.boxes.make, which `vt new` calls), so the two never differ.
  // WHY Publish starts off: "we should support local only tracks" (Nov 24), and a first push is the one step here that
  // reaches anyone else (OBJECTIVES §10.6: private unless Public is ticked as well).
  /** A string as a shell reads it back: double quotes (the form Zach copies), single quotes when a "!" would expand. */
  const shq = (s) => (/!/.test(s) ? `'${s.replace(/'/g, `'\\''`)}'` : `"${s.replace(/(["\\$`])/g, '\\$1')}"`);
  const shPath = (p) => (/^[A-Za-z0-9_./~+-]+$/.test(p) ? p : p.startsWith('~/') ? `~/${shq(p.slice(2))}` : shq(p));
  /** The box's folder name from its title, exactly as core.boxes.slug makes it (so the line under Folder is the truth). */
  X.slug = (s) => (s.toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '').slice(0, 64).replace(/_+$/, '') || 'box');
  const parentOf = (nt) => (nt.parent && byId.has(nt.parent) ? byId.get(nt.parent) : null);
  /** The command as its words: `vt new "<name>"`, then each flag with its value. */
  function commandParts(nt) {
    const name = (nt.name || '').trim(), dir = (nt.dir || '').trim(), p = parentOf(nt);
    const from = nt.from && byId.has(nt.from) ? nt.from : null;
    return [`vt new ${shq(name || 'New track')}`, p ? `--parent ${p.id}` : '', from ? `--from ${from}` : '',
      dir ? `--dir ${shPath(dir)}` : '', nt.publish ? '--publish' : '', nt.publish && nt.public ? '--public' : ''].filter(Boolean);
  }
  X.command = (nt) => commandParts(nt).join(' ');
  /** The same text, drawn so a line breaks only between two flags, never inside one ("--" / "publish"). The text it
   *  holds is the command exactly: one space between the words. */
  const commandHtml = (nt) => commandParts(nt).map((w, i) => (i ? ` <span class="boxarg">${esc(w)}</span>` : esc(w))).join('');
  const folderOf = (nt) => ((nt.dir || '').trim() || `~/${X.slug((nt.name || '').trim() || 'New track')}`);
  /** sidebar.js's newTrack() where the tree lists boxes: Name, Under, Publish to GitHub, the command, Copy and Create. */
  X.newDialog = (nt, parents) => {
    X.nt = nt;
    const ok = !!(nt.name || '').trim(), p = parentOf(nt), text = X.command(nt);
    const options = [`<option value=""${p ? '' : ' selected'}>Nothing: a top-level track</option>`]
      .concat(parents.map(({ t, depth }) => `<option value="${esc(t.id)}"${p && p.id === t.id ? ' selected' : ''}>${'\u2003'.repeat(depth)}${esc(t.title)}</option>`)).join('');
    const busy = !!X.creating;
    // PEP 0027: the ··· menu's Fork opens this same dialog with a source box (`--from`): its files, none of its history
    const from = nt.from && byId.has(nt.from) ? byId.get(nt.from) : null;
    const head = from ? `Fork ${esc(X.nameOf(from.id))}` : p ? `New sub-track of ${esc(X.nameOf(p.id))}` : 'New track';
    const what = from ? `A fork is a new box with ${esc(X.nameOf(from.id))}'s files and none of its history (<code>${esc(from.path)}</code> is not touched): a git repo with one first commit, listed here. Nothing leaves this machine unless you publish it.`
      : 'A track is a black-box agent repo on this machine. Create copies blackbox_agent\'s starter box into a new folder, makes it a git repo with one first commit and lists it here. Nothing leaves this machine unless you publish it.';
    return `<div class="dialog-scrim"><div class="dialog boxnew" data-pop data-testid="vt-newtrack" role="dialog" aria-modal="true" aria-label="${from ? 'Fork' : 'New track'}">
      <div class="dh"><b>${head}</b><button class="btn icon ghost" data-act="pop" data-id="newtrack" aria-label="Close">${VT.ui.icon({ name: 'x' })}</button></div>
      <p class="dsub">${what}</p>
      <label class="fl">Name<input data-nt="name" data-testid="vt-newtrack-name" value="${esc(nt.name || '')}" placeholder="What the track is called" autocomplete="off"></label>
      <label class="fl">Under<select data-nt="parent" data-testid="vt-newtrack-parent">${options}</select></label>
      <label class="fl">Folder <span class="faint">· optional</span><input data-nt="dir" data-testid="vt-newtrack-dir" value="${esc(nt.dir || '')}" placeholder="${esc(folderOf(Object.assign({}, nt, { dir: '' })))}" autocomplete="off" spellcheck="false"></label>
      <label class="boxcheck" data-testid="vt-newtrack-publish"><input type="checkbox" role="switch" data-nt="publish"${nt.publish ? ' checked' : ''}><span>Publish to GitHub</span><span class="faint">a private repo, pushed once; needs gh signed in</span></label>
      ${nt.publish ? `<label class="boxcheck boxsubcheck" data-testid="vt-newtrack-public"><input type="checkbox" data-nt="public"${nt.public ? ' checked' : ''}><span>Make it public</span><span class="faint">anyone can see it; a first public push cannot be taken back</span></label>` : ''}
      <div class="fl">Command <span class="faint">· what Create runs; copy it for a shell or an agent</span></div>
      <pre class="desc" data-testid="vt-newtrack-command">${commandHtml(nt)}</pre>
      <p class="dnote" data-testid="vt-newtrack-where"><span class="warnword" data-testid="vt-newtrack-noname"${ok ? ' hidden' : ''}>Give it a name. </span>Makes <span data-testid="vt-newtrack-folder">${esc(folderOf(nt))}</span>${p ? `, under ${esc(X.nameOf(p.id))}` : ', at the top level'}${nt.publish ? `, and a ${nt.public ? 'public' : 'private'} GitHub repo` : ', on this machine only'}.</p>
      ${from ? '' : X.addBlock()}
      <div class="dfoot"><button class="btn" data-act="pop" data-id="newtrack">Cancel</button><button class="btn" data-act="copy" data-what="the vt new command" data-text="${esc(text)}" data-testid="vt-newtrack-copy" ${ok ? '' : 'disabled'}>${VT.ui.icon({ name: 'copy' })}Copy command</button><button class="btn primary" data-act="boxnew" data-testid="vt-newtrack-create" ${ok && !busy ? '' : 'disabled'}>${busy ? (from ? 'Forking…' : 'Creating…') : (from ? 'Fork' : 'Create')}</button></div>
    </div></div>`;
  };
  /** Typing in Name or Folder: the command, Copy, Create and the Makes line follow in place (no re-render takes the
   *  field from under the cursor). */
  X.syncNew = (nt) => {
    const q = (id) => document.querySelector(`[data-testid="vt-newtrack-${id}"]`);
    const ok = !!(nt.name || '').trim(), text = X.command(nt);
    if (q('command')) q('command').innerHTML = commandHtml(nt);
    if (q('copy')) { q('copy').dataset.text = text; q('copy').disabled = !ok; }
    if (q('create')) q('create').disabled = !ok || !!X.creating;
    if (q('noname')) q('noname').hidden = ok;
    if (q('folder')) q('folder').textContent = folderOf(nt);
    if (q('dir')) q('dir').placeholder = folderOf(Object.assign({}, nt, { dir: '' }));
  };
  /** A track that was not in the tree before: its ancestors unfold, so the new row is on screen under its parent at once
   *  (S4.4), whether the page, a shell or an agent made it. */
  function reveal(id) {
    const seen = new Set();
    for (let p = (byId.get(id) || {}).parent; p && !seen.has(p); p = (byId.get(p) || {}).parent) {
      seen.add(p);
      if ((VT.S.tree || {})[p]) VT.treeFold(p, false);
    }
  }
  X.reveal = reveal;

  // ------------------------------------------------------------------ the actions (app.js calls VT.actions[data-act])
  const idOf = (el) => el.dataset.id || (VT.rowMenu && VT.rowMenu.id);
  Object.assign(VT.actions, {
    boxpin(el) { VT.pop = null; tree({ op: 'pin', id: idOf(el) }, true); },
    boxunpin(el) { VT.pop = null; tree({ op: 'unpin', id: idOf(el) }, true); },
    boxrename(el) { const id = idOf(el); VT.pop = null; X.sub = null; VT.startRename('track', id, 'side'); return false; },
    boxarchive(el) { VT.pop = null; tree({ op: 'archive', id: idOf(el) }); },
    /** Pause / Resume (PEP 0027 §3): vt serve signs the record (the person, via page); the page sends no `by`. */
    boxpause(el) { VT.pop = null; X.sub = null; tree({ op: 'pause', id: idOf(el) }, true); },
    boxresume(el) { VT.pop = null; X.sub = null; tree({ op: 'resume', id: idOf(el) }, true); },
    /** Claude's Mark as unread / read: this viewer's "new since you looked" (the blue dot), until the track is opened. */
    boxmarkunread(el) { VT.pop = null; X.sub = null; VT.markUnread(idOf(el)); },
    boxmarkread(el) { VT.pop = null; X.sub = null; VT.markSeen(idOf(el)); },
    /** Fork (PEP 0027 §2): New track's own dialog (PEP 0026) with this box as its source, `vt new "<name>" --from <id>`,
     *  beside it in the tree; its Create is the same act/tree new, so a fork has one path, the CLI's. */
    boxfork(el) {
      const id = idOf(el), t = byId.get(id);
      X.sub = null;
      VT.actions.newtrack({ dataset: { parent: t && t.parent && byId.has(t.parent) ? t.parent : '', from: id, name: `${X.nameOf(id)} fork` } });
      X.focusNew = true;
    },
    boxunarchive(el) { VT.pop = null; tree({ op: 'unarchive', id: idOf(el) }); },
    boxsection(el) { VT.pop = null; X.sub = null; tree({ op: 'section', id: idOf(el), name: el.dataset.name || '' }, true); },
    boxsectionremove(el) { tree({ op: 'section-remove', name: el.dataset.name }); },
    boxdeleteask(el) { X.deleting = idOf(el); X.sub = null; VT.pop = 'boxdelete'; },
    boxdelete(el) { const id = el.dataset.id || X.deleting; X.deleting = null; VT.pop = null; tree({ op: 'remove', id }); },
    boxcancel() { X.deleting = null; VT.pop = null; },
    boxmoveup(el) { VT.pop = null; step(idOf(el), -1); },
    boxmovedown(el) { VT.pop = null; step(idOf(el), 1); },
    boxsub(el) {
      const r = el.getBoundingClientRect(), menu = el.closest('.menu').getBoundingClientRect();
      const kind = el.dataset.boxsub || 'section';
      X.sub = X.sub && X.sub.kind === kind ? null : { id: el.dataset.id, kind, x: menu.right - 2, y: r.top, left: menu.left };
    },
    boxviewmenu(el) {
      const r = el.getBoundingClientRect();
      X.viewAt = { left: r.left, bottom: r.bottom };
      VT.pop = VT.pop === 'boxview' ? null : 'boxview';
    },
    boxshowarchived() { VT.S.boxArchived = !VT.S.boxArchived; VT.pop = null; },
    boxfold(el) { VT.S.boxFold = Object.assign({}, VT.S.boxFold); if (VT.S.boxFold[el.dataset.id]) delete VT.S.boxFold[el.dataset.id]; else VT.S.boxFold[el.dataset.id] = true; },
    /** Opens the name field of a new section (the view menu's New section, or Move to section's New section…). */
    boxnaming(el) { VT.pop = null; X.sub = null; X.naming = { kind: el.dataset.kind || 'section', then: el.dataset.then || null, what: 'New section name' }; X.focusNaming = true; },
    boxsectionadd(name) {
      const then = X.naming && X.naming.then;
      X.naming = null;
      tree({ op: 'section-add', name }, true).then((done) => { if (done && then) tree({ op: 'section', id: then, name }, true); });
      return false;
    },
    boxadd(el) {
      const input = el.closest('.boxadd').querySelector('input');
      const source = input ? input.value.trim() : '';
      if (!source) { VT.toast('Give a box\'s folder, or a git URL'); return false; }
      const parentSel = document.querySelector('[data-testid="vt-newtrack-parent"]');
      const parent = parentSel && X.has(parentSel.value) ? parentSel.value : null;
      tree(Object.assign({ op: 'add', source }, parent ? { parent } : {})).then((said) => { if (said) { VT.pop = null; VT.render(); } });
      return false;
    },
    /** New track's Create: `vt new` with the dialog's fields (act/tree new), then the new row, open, under its parent. */
    boxnew() {
      const nt = X.nt;
      const title = nt ? (nt.name || '').trim() : '';
      if (!title || X.creating) return false;
      const p = parentOf(nt), dir = (nt.dir || '').trim(), from = nt.from && byId.has(nt.from) ? nt.from : null;
      const body = Object.assign({ op: 'new', title }, p ? { parent: p.id } : {}, dir ? { dir } : {}, from ? { from } : {},
        nt.publish ? { publish: true } : {}, nt.publish && nt.public ? { public: true } : {});
      X.creating = true;
      tree(body).then((said) => {
        X.creating = false;
        if (said && said.id) {
          Object.assign(nt, { name: '', dir: '', from: '', publish: false, public: false });
          VT.pop = null;
          if (said.parent && (VT.S.tree || {})[said.parent]) VT.treeFold(said.parent, false);
          VT.save();
          // "selected if it was made from the page" (S4.4): the new track opens, as a row clicked would
          VT.go(`#/track/${encodeURIComponent(said.id)}`);
        }
        VT.render();
      });
    },
    /** The end of a drag: one move, as `vt tree move` would make it. */
    boxdrop(target) { if (target && target.ok) tree(target.body, true); return false; },
  });
  function step(id, by) {
    const sib = siblingsOf(id);
    if (!sib) return;
    const i = sib.list.indexOf(id), j = i + by;
    if (i < 0 || j < 0 || j >= sib.list.length) return;
    tree(Object.assign({ op: 'move', id, parent: sib.parent }, by < 0 ? { before: sib.list[j] } : { after: sib.list[j] }), true);
  }
  // Esc in a field of New track (or Fork) closes the dialog, as Claude's do (app.js only blurs a field on Esc, and Fork
  // puts the cursor in Name, so a dialog that only blurred would stay over the sidebar)
  document.addEventListener('keydown', (ev) => {
    if (ev.key !== 'Escape' || VT.pop !== 'newtrack' || !X.active()) return;
    if (!(ev.target && ev.target.closest && ev.target.closest('[data-testid="vt-newtrack"]'))) return;
    ev.preventDefault(); ev.stopPropagation();
    VT.pop = null;
    VT.render();
  }, true);
  // New track's Name and Folder: Enter is Create, as in Claude's own dialogs
  document.addEventListener('keydown', (ev) => {
    const nt = ev.target && ev.target.dataset ? ev.target.dataset.nt : null;
    if (ev.key !== 'Enter' || (nt !== 'name' && nt !== 'dir') || VT.pop !== 'newtrack' || !X.active() || !X.nt) return;
    ev.preventDefault();
    if (VT.actions.boxnew() !== false) VT.render();
  });
  // The new section's name field: Enter makes it, Esc (or leaving it empty) does not
  document.addEventListener('keydown', (ev) => {
    const input = ev.target && ev.target.dataset && ev.target.dataset.testid === 'vt-box-name' ? ev.target : null;
    if (!input) return;
    if (ev.key === 'Enter') {
      ev.preventDefault(); ev.stopPropagation();
      const name = input.value.trim();
      if (name) VT.actions.boxsectionadd(name); else X.naming = null;
      VT.render();
    } else if (ev.key === 'Escape') {
      ev.preventDefault(); ev.stopPropagation();
      X.naming = null;
      VT.render();
    } else ev.stopPropagation();
  }, true);
  // The menu's letters (Claude's: P pin, U unread, R rename, F fork, A archive, D delete; Z pause), while a box's menu is open
  document.addEventListener('keydown', (ev) => {
    if (VT.pop !== 'rowmenu' || !VT.rowMenu || !X.has(VT.rowMenu.id) || ev.metaKey || ev.ctrlKey || ev.altKey) return;
    if (ev.target && ev.target.closest && ev.target.closest('input, textarea, select, [contenteditable]')) return;
    const key = (ev.key || '').toUpperCase();
    if (!/^[A-Z]$/.test(key)) return;
    const el = document.querySelector(`[data-testid="vt-side-rowmenu"] [data-key="${key}"]`);
    if (!el) return;
    ev.preventDefault(); ev.stopImmediatePropagation();
    el.click();
  }, true);
  // Alt+↑ / Alt+↓: Move up / Move down among its siblings, for the focused box row, else (focus elsewhere in the
  // sidebar, or nowhere) the open box: the selected row is the track a person is on
  document.addEventListener('keydown', (ev) => {
    if (!ev.altKey || ev.ctrlKey || ev.metaKey || (ev.key !== 'ArrowUp' && ev.key !== 'ArrowDown')) return;
    const at = ev.target && ev.target.closest ? ev.target : null;
    const row = at && at.closest('[data-box-section] [role="treeitem"][data-node^="track:"]');
    let id = row ? row.dataset.node.slice('track:'.length) : null;
    if (!id && (!at || at === document.body || (at.closest('[data-testid="vt-home-sidebar"]') && !at.closest('input, textarea, select, [contenteditable]')))
      && VT.route.name === 'track') id = VT.route.id;
    if (!id || !X.has(id)) return;
    ev.preventDefault();
    step(id, ev.key === 'ArrowUp' ? -1 : 1);
  });

  // ------------------------------------------------------------------ drag: between two rows, or onto one
  // WHY a pointer handler and not the browser's drag-and-drop: a row is a link, whose native drag carries its URL and
  // shows no drop line; the pointer gives the line Claude and Notion draw, and the same move as act/tree.
  let drag = null;
  const bar = document.createElement('div');
  bar.className = 'boxdropline';
  bar.hidden = true;
  document.body.appendChild(bar);
  function rowsOf(section) {
    return [...section.querySelectorAll('[role="treeitem"][data-node^="track:"]')].map((el) => {
      const t = el.querySelector('.t');
      return { el, id: el.dataset.node.slice('track:'.length), depth: +el.dataset.depth || 0, parent: el.dataset.parent || null,
        r: el.getBoundingClientRect(), tx: (t || el).getBoundingClientRect().left };
    });
  }
  /** Where a drop at (x, y) lands in the tree section: {ok, body (act/tree's move), line | onto}. */
  function dropAt(x, y) {
    const section = document.querySelector('[data-box-section="Tracks"]');
    if (!section) return null;
    const rows = rowsOf(section);
    if (!rows.length) return null;
    const me = rows.findIndex((w) => w.id === drag.id);
    const mine = new Set([drag.id]);
    if (me >= 0) for (let k = me + 1; k < rows.length && rows[k].depth > rows[me].depth; k++) mine.add(rows[k].id);
    const deep = rows.find((w) => w.depth > 0), flat = rows.find((w) => w.depth === 0);
    const step = deep && flat ? Math.max(8, (deep.tx - flat.tx) / deep.depth) : 16;
    const side = section.getBoundingClientRect();
    let i = rows.findIndex((w) => y >= w.r.top && y < w.r.bottom);
    if (i >= 0) {
      const w = rows[i], rel = (y - w.r.top) / w.r.height;
      if (rel >= 0.25 && rel <= 0.75) {
        const ok = !mine.has(w.id);
        return { ok, onto: w, body: { op: 'move', id: drag.id, parent: w.id } };
      }
      if (rel > 0.75) i += 1;
    } else {
      i = rows.findIndex((w) => y < w.r.top);
      if (i < 0) i = rows.length;
    }
    const above = rows[i - 1] || null, below = rows[i] || null;
    const lo = below ? below.depth : 0;
    const hi = Math.max(lo, above ? above.depth : 0);
    const base = above ? above.tx - above.depth * step : below.tx - below.depth * step;
    let d = lo;
    for (let k = hi; k >= lo; k--) if (x >= base + k * step - step / 2) { d = k; break; }
    let body;
    if (below && d === below.depth) body = { op: 'move', id: drag.id, parent: below.parent, before: below.id };
    else {
      let s = i - 1;
      while (s >= 0 && rows[s].depth > d) s--;
      const anchor = rows[s];
      body = { op: 'move', id: drag.id, parent: anchor.parent, after: anchor.id };
    }
    const lineY = above && below ? (above.r.bottom + below.r.top) / 2 : above ? above.r.bottom + 1 : below.r.top - 1;
    const ok = !mine.has(body.parent) && body.before !== drag.id && body.after !== drag.id
      && !(body.after && mine.has(body.after) && body.after !== drag.id);
    return { ok, body, line: { x: base + d * step - 4, y: lineY, w: side.right - (base + d * step - 4) - 6 } };
  }
  function show(target) {
    document.querySelectorAll('.boxdroponto').forEach((el) => el.classList.remove('boxdroponto'));
    bar.hidden = true;
    if (!target || !target.ok) return;
    if (target.onto) { target.onto.el.classList.add('boxdroponto'); return; }
    bar.style.left = `${Math.round(target.line.x)}px`;
    bar.style.top = `${Math.round(target.line.y - 1)}px`;
    bar.style.width = `${Math.max(40, Math.round(target.line.w))}px`;
    bar.hidden = false;
  }
  document.addEventListener('pointerdown', (ev) => {
    if (ev.button !== 0 || !X.active() || !(VT.B && VT.B.can('edit'))) return;
    const row = ev.target.closest && ev.target.closest('[data-box-section="Tracks"] [role="treeitem"][data-node^="track:"]');
    if (!row || row.classList.contains('editing') || ev.target.closest('[data-act="rowmenu"], [data-act="treefold"], input')) return;
    drag = { id: row.dataset.node.slice('track:'.length), x0: ev.clientX, y0: ev.clientY, active: false, target: null };
  });
  document.addEventListener('pointermove', (ev) => {
    if (!drag) return;
    if (!drag.active) {
      if (Math.hypot(ev.clientX - drag.x0, ev.clientY - drag.y0) < 4) return;
      drag.active = true;
      document.documentElement.classList.add('vt-boxdragging');
    }
    ev.preventDefault();
    drag.target = dropAt(ev.clientX, ev.clientY);
    show(drag.target);
  });
  function endDrag(ev, cancel) {
    if (!drag) return;
    const d = drag;
    drag = null;
    show(null);
    document.documentElement.classList.remove('vt-boxdragging');
    if (!d.active) return;
    // the click that ends a drag must not open the row it ends on (and a drag that ends with no click eats nothing later)
    const eat = (e) => { e.preventDefault(); e.stopPropagation(); window.removeEventListener('click', eat, true); };
    window.addEventListener('click', eat, true);
    setTimeout(() => window.removeEventListener('click', eat, true), 400);
    setTimeout(() => VT.render(), 0);
    if (!cancel && d.target) VT.actions.boxdrop(d.target);
  }
  document.addEventListener('pointerup', (ev) => endDrag(ev, false));
  document.addEventListener('pointercancel', (ev) => endDrag(ev, true));
  document.addEventListener('dragstart', (ev) => {
    if (X.active() && ev.target && ev.target.closest && ev.target.closest('[data-box-section]')) ev.preventDefault();
  });
  document.addEventListener('keydown', (ev) => { if (drag && drag.active && ev.key === 'Escape') { drag.target = null; endDrag(ev, true); } }, true);

  // ------------------------------------------------------------------ a box's own site in the main pane
  const pane = document.createElement('div');
  pane.id = 'vt-boxpane';
  pane.dataset.testid = 'vt-box-pane';
  pane.hidden = true;
  const frame = document.createElement('iframe');
  frame.title = 'The box\'s own site';
  frame.setAttribute('referrerpolicy', 'no-referrer');
  pane.appendChild(frame);
  document.body.appendChild(pane);
  /** The box's site on the other loopback name: another origin than this page's, the same vt serve. */
  function siteOf(t, version) {
    const host = location.hostname === 'localhost' ? '127.0.0.1' : 'localhost';
    const origin = /^(127\.0\.0\.1|localhost)$/.test(location.hostname) ? `${location.protocol}//${host}${location.port ? ':' + location.port : ''}` : '';
    return `${origin}/box/${encodeURIComponent(t.id)}/${version ? `?v=${version}` : ''}`;
  }
  function go(url) {
    // WHY replace: moving the frame must not add a history entry (Back leaves the box page, not the frame's last box)
    try { if (frame.contentWindow && frame.dataset.box) { frame.contentWindow.location.replace(url); return; } } catch (e) { /* not loaded */ }
    frame.src = url;
  }
  function sync() {
    const r = VT.route;
    const t = r && r.name === 'track' ? byId.get(r.id) : null;
    const main = document.querySelector('#vt-home > main.main');
    // a row is a link: its own drag would carry the URL and hide the drop line (the pointer handler above draws it)
    document.querySelectorAll('[data-box-section] a[role="treeitem"]').forEach((a) => { a.draggable = false; });
    if (!t || !X.active() || !main) { pane.hidden = true; return; }
    if (frame.dataset.box !== t.id) { go(siteOf(t)); frame.dataset.box = t.id; frame.dataset.v = String(t.site_version || ''); }
    const m = main.getBoundingClientRect();
    const bar = main.querySelector('.topbar');
    const top = bar && bar.offsetParent && bar.getBoundingClientRect().height ? bar.getBoundingClientRect().bottom : Math.max(0, m.top);
    Object.assign(pane.style, { left: `${Math.round(m.left)}px`, top: `${Math.round(top)}px`, width: `${Math.round(m.width)}px`, height: `${Math.round(window.innerHeight - top)}px` });
    pane.hidden = false;
  }
  /** S1.4: the open box's site changed on disk: reload the frame only, in place. */
  function live(was) {
    const id = frame.dataset.box;
    const t = id ? byId.get(id) : null;
    if (!t || pane.hidden) return;
    const v = String(t.site_version || '');
    if (v !== frame.dataset.v) { frame.dataset.v = v; go(siteOf(t, v)); }
  }
  const home = document.getElementById('vt-home');
  if (home && window.MutationObserver) new MutationObserver(sync).observe(home, { childList: true, attributes: true, attributeFilter: ['style', 'class'] });
  window.addEventListener('resize', sync);
  document.addEventListener('pointermove', () => { if (document.documentElement.classList.contains('vt-resizing')) sync(); });

  // ------------------------------------------------------------------ the route: #/track/<id> is a box's page when a box has the id
  const notePage = VT.pages.track || {};
  VT.page('track', Object.assign({}, notePage, {
    render(r) { return X.has(r.id) ? `<div class="boxmain" data-testid="vt-box-main" data-track-id="${esc(r.id)}"></div>` : notePage.render(r); },
    title(r) { return X.has(r.id) ? X.nameOf(r.id) : notePage.title ? notePage.title(r) : 'Track'; },
    enter(r) { if (X.has(r.id)) { VT.markSeen(r.id); return; } if (notePage.enter) notePage.enter(r); },
    after(main, r) { if (X.has(r.id)) { sync(); return; } if (notePage.after) notePage.after(main, r); },
    key(ev, r) { return X.has(r.id) ? false : notePage.key ? notePage.key(ev, r) : false; },
  }));
  if (notePage.popover) VT.pages.track.popover = (pop, r) => (X.has(r.id) ? '' : notePage.popover(pop, r));

  // the name field of a new section takes the focus once it is drawn
  if (home && window.MutationObserver) {
    new MutationObserver(() => {
      if (X.focusNew) {
        const name = document.querySelector('[data-testid="vt-newtrack-name"]');
        if (name) { X.focusNew = false; name.focus(); name.select(); }
      }
      if (!X.focusNaming) return;
      const input = document.querySelector('[data-testid="vt-box-name"]');
      if (input) { X.focusNaming = false; input.focus(); }
    }).observe(home, { childList: true, subtree: true });
  }
  document.addEventListener('focusout', (ev) => {
    if (ev.target && ev.target.dataset && ev.target.dataset.testid === 'vt-box-name' && X.naming && !ev.target.value.trim()) {
      setTimeout(() => { if (X.naming && document.activeElement && document.activeElement.dataset.testid !== 'vt-box-name') { X.naming = null; VT.render(); } }, 150);
    }
  });

  poll();
  setInterval(poll, POLL_MS);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) poll(); });
})();
