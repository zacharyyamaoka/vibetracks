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
     on its dashboard when the site has one (PEP 0028 §8: #/track/<id>/landing is the landing), and the frame host
     (box-frame.html) tells this page where the box's page went, so the address follows it (boxpage.js); each box
     opened keeps its frame, parked out of the pane while another is shown, so opening it again is instant (PEP 0028
     §8.1; at most KEEP, by measured memory); a box's frame starts loading on the press of its row (§8.2), and the
     last box stays on screen until the new one has drawn itself, never a blank pane (§8.3);
   - the row menu's tree verbs, a drag that moves a row between rows, onto one or out to the left (Headless Tree's, PEP
     0030: boxtree.js), the view menu's New section, the
     Delete confirmation, and vt add's half in the New track dialog: each is POST act/tree, the same core.boxes.apply as
     `vt tree` (parity, core/parity.py TREE_WRITES);
   - the New track dialog itself where the tree lists boxes (PEP 0026): the `vt new` its fields make, Copy, and Create,
     which is act/tree new (core.boxes.make, the function `vt new` runs); a track new to the tree unfolds its parent;
   - Claude's ··· menu item for item (PEP 0027 §2: Open in ›, Pin P, Mark as unread U, Rename R, Fork F, Move up/down,
     Move to section ›, Pause Z, Archive A, Delete D), and a paused row's look (§3: the pause glyph in the status's place).
   NOT here: the roll-ups (a parent's pip and agents, PEP 0025) are vt serve's (tree.json `rollup`); sidebar.js draws
   them, rollups.js the pages. The drag's model and behaviour are Headless Tree's (vendor/headless-tree, PEP 0030); this
   file hands it the rows sidebar.js drew and draws its drop line. */
(function () {
  'use strict';
  const VT = window.VT;
  const esc = VT.esc;
  const POLL_MS = 1000;
  const X = (VT.boxes = {});
  let view = null;              // GET tree.json as it was last read
  let answered = false;         // the tree file has answered once (a tree, or 404: no box listed)
  let byId = new Map();
  let reading = null;           // the read in flight, if any
  let pulledForward = false;
  let hintRead = null;

  // ------------------------------------------------------------------ the tree file, as vt serve reads it
  function poll(accept) {
    if (document.hidden) return Promise.resolve();
    if (!reading) reading = read(accept).finally(() => { reading = null; });
    return reading;
  }
  /** A read that starts after this moment (a write's own result, never the read already in flight before it). */
  async function fresh() {
    if (reading) await reading;
    return poll();
  }
  async function read(accept) {
    // WHY a time limit: one read that never answers (a stalled keep-alive, vt serve restarting mid-reply) would hold
    // `reading` for good, and the sidebar would stop seeing new boxes (S4.4: on screen within a few seconds)
    const ctl = window.AbortController ? new AbortController() : null;
    const limit = ctl ? setTimeout(() => ctl.abort(), 4000) : null;
    try {
      const r = await fetch('tree.json', { cache: 'no-cache', headers: { Accept: 'application/json' }, signal: ctl ? ctl.signal : undefined });
      if (accept && !accept()) return;
      if (r.status === 404) { answered = true; if (view) { view = null; byId = new Map(); VT.render(); } return; }
      if (!r.ok) return;
      const next = await r.json();
      if (accept && !accept()) return;
      if (view && next.version === view.version) return;
      // WHY not while a row is dragged: the rows under the pointer are what Headless Tree measures the drop against, and
      // a new sidebar would take the dragged row out of the page; the next read, after the drop, takes it
      if (view && dragging()) return;
      const was = view;
      view = next;
      answered = true;
      byId = new Map(next.tracks.map((t) => [t.id, t]));
      if (was) { const old = new Set(was.tracks.map((t) => t.id)); next.tracks.forEach((t) => { if (!old.has(t.id)) reveal(t.id); }); }
      if (X.active()) loadTree();
      VT.render();
      if (was) live(was);
    } catch (e) { /* vt serve restarting, or the read ran out of time: the next second asks again */ } finally {
      if (limit) clearTimeout(limit);
    }
  }
  X.refresh = () => poll();

  X.active = () => !!(view && view.tracks.length);
  /** Whether the tree file has answered once, so X.active() says which list the sidebar draws (sidebar.js's reveal). */
  X.answered = () => answered;
  X.has = (id) => X.active() && byId.has(id);
  X.nameOf = (id) => byId.get(id)?.title || id;
  /** PEP 0025: the sidebar Feedback row's count, vt serve's sum of every listed box's open feedback notes (null: no tree). */
  X.feedbackOpen = () => (view && typeof view.feedback_open === 'number' ? view.feedback_open : null);
  /** PEP 0031: a box's row of GET tree.json as last read (its title, folder, site_default), null when none; the tree's boxes in its order. */
  X.get = (id) => byId.get(id) || null;
  X.list = () => (view ? view.tracks.slice() : []);
  // ------------------------------------------------------------------ the view menu's picks (PEP 0027 §4)
  // Zach, Nov 24: "so one goruping is for example all of them flat shorted by recent / One could be to group it by like
  // the parents, etc..." Claude's view menu: Group by, Sort by, Show. WHY this viewer's (VT.S, localStorage, like the
  // folds): a grouping changes how one person draws the list, not the tree (core/parity.py BOX_VIEW_PREFERENCES).
  // WHY these defaults: today's tree (Parent, Manual), so nothing moves until he picks otherwise.
  const VIEW_DEFAULTS = { group: 'parent', sort: 'manual', done: true };
  X.prefs = () => Object.assign({}, VIEW_DEFAULTS, VT.S.boxView || {});
  /** The tree as the file orders it, the one view where a drag or Move up / Move down means what it shows. */
  X.manual = () => { const v = X.prefs(); return v.group === 'parent' && v.sort === 'manual'; };
  /** The boxes listed: archived ones only when Show › Archived is on; done ones hidden by Show › Done only in the
   *  sidebar (`side`), never on Home, whose own Done preset lists them. */
  const shown = (side = false) => {
    const v = X.prefs();
    return view ? view.tracks.filter((t) => (!t.archived || VT.S.boxArchived) && (!side || v.done || t.state.word !== 'done')) : [];
  };
  const GROUPS = [['parent', 'Parent'], ['none', 'None'], ['state', 'State']];
  const GROUP_ORDER = ['none', 'parent', 'state'];   // Claude's submenu order: None, Parent, State
  const SORTS = [['manual', 'Manual'], ['updated', 'Last updated'], ['created', 'Created'], ['name', 'Name']];
  /** The state groups, in the order a person acts on them; a paused track (PEP 0027 §3) sits under Paused. WHY
   *  "Blocked" for needs_you: it is status.json's own word for it (core/box_states.py WORDS). */
  const STATES = [['needs_you', 'Blocked'], ['error', 'Error'], ['working', 'Working'], ['idle', 'Idle'], ['paused', 'Paused'], ['done', 'Done'], ['unknown', 'Unknown']];
  const stateOf = (t) => (t.paused ? 'paused' : STATES.some(([w]) => w === t.state.word) ? t.state.word : 'unknown');
  /** Sort by: Manual is the file's order; Last updated and Created newest first (unknown last); Name A to Z. */
  function sorter(sort) {
    const at = new Map((view ? view.tracks : []).map((t, i) => [t.id, i]));
    const time = (v) => { const n = v ? Date.parse(v) : NaN; return Number.isFinite(n) ? n : -Infinity; };
    const name = (t) => X.nameOf(t.id);
    const by = {
      manual: () => 0,
      updated: (a, b) => time(b.updated) - time(a.updated),
      created: (a, b) => time(b.created) - time(a.created),
      name: (a, b) => name(a).localeCompare(name(b), undefined, { sensitivity: 'base', numeric: true }),
    }[sort] || (() => 0);
    return (a, b) => by(a, b) || at.get(a.id) - at.get(b.id);
  }

  // ------------------------------------------------------------------ boxes as the rows sidebar.js draws
  /** A box as a track object for sidebar.js's trackRow and VT.treeOf: its own title and state (the box's files, read by
   *  vt serve), its parent the nearest one shown. Live sessions are not observed for a box: no count, never a 0. */
  function asTrack(t, parent) {
    return { id: t.id, title: X.nameOf(t.id), box: t, state: t.state, tree: { parent }, children: [],
      last_action: t.updated ? { ts: t.updated } : null, summary: { sessions: { total_7d: null } }, sessions_live: null,
      rollup: null, needs_you: { open: t.waits || 0 } };
  }
  /** Where each shown box is drawn: 'pinned', 'section:<name>', or in the tree under its parent (null: a root).
   *  `side`: the sidebar's, in the view menu's Sort by and Show; else every box in the file's order (Home). */
  function layout(side = false) {
    const list = side ? shown(true).sort(sorter(X.prefs().sort)) : shown();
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
  function sectionRows(roots, L, r, ui, trackRow, group, label, cls = '', flat = false) {
    // flat (Group by None or State): every row at one indent, none folding, none under a parent
    const kidsOf = (t) => (flat ? [] : L.kids.get(t.id));
    const below = (t) => kidsOf(t).flatMap((k) => [k, ...below(k)]);
    const tree = { kept: (x) => !x.box.archived, all: (x) => below(x.box).map((k) => asTrack(k, L.parentOf.get(k.id))),
      seenAt: ui.seenAt, kids: (x) => kidsOf(x) };
    let h = '';
    const walk = (t, depth) => {
      const kids = kidsOf(t);
      const open = VT.nodeOpen(t.id, kids.length, ui);
      h += trackRow(asTrack(t, depth ? L.parentOf.get(t.id) : null), r, depth, kids.length, open, tree, ui.doc, ui);
      if (open) kids.forEach((k) => walk(k, depth + 1));
    };
    roots.forEach((t) => walk(t, 0));
    return `<div class="stree${cls ? ' ' + cls : ''}" role="tree" aria-label="${esc(label)}" data-box-section="${esc(label)}" data-box-group="${esc(group)}"${group === 'tracks' ? ' data-testid="vt-side-tree"' : ''}>${h}</div>`;
  }
  function header(key, label, opts = {}) {
    const fold = folded(key);
    // a section's header carries both when it heads the list (every track in a named section, nothing pinned)
    const viewTool = opts.view ? `<span class="boxview" role="button" tabindex="0" data-act="boxviewmenu" data-pop aria-haspopup="menu" aria-label="View options" title="Group by, sort by, show; a new section">${ICON.view}</span>` : '';
    const removeTool = opts.remove ? `<span class="boxsecx" role="button" tabindex="0" data-act="boxsectionremove" data-name="${esc(opts.remove)}" aria-label="${esc('Remove the section ' + opts.remove)}" title="Remove this section (its tracks go back to the tree)">${VT.ui.icon({ name: 'x' })}</span>` : '';
    const tools = viewTool || removeTool ? `<span class="boxtools">${viewTool}${removeTool}</span>` : '';
    // WHY show section disclosure at rest: people need to see which sections are open without moving the pointer.
    const labelText = `<span class="boxseclabel" title="${esc(label)}">${esc(label)}</span>`;
    const chevron = VT.ui.icon({ name: 'caret', cls: 'boxsecchevron' });
    return `<div class="sgh boxsec" data-testid="${key === 'tracks' ? 'vt-side-tracks-header' : 'vt-side-section'}" data-key="${esc(key)}" data-box-heading="${esc(key)}"><button class="boxsech" type="button" data-act="boxfold" data-id="${esc(key)}" aria-expanded="${!fold}">${labelText}${chevron}</button>${tools}</div>`;
  }
  /** The sidebar's tracks in box mode (sidebar.js calls this in place of its tree of notes). */
  X.rows = (r, ui, trackRow) => {
    const L = layout(true);
    const v = X.prefs(), flat = v.group !== 'parent';
    // Group by None or State: every track not pinned and in no section, flat (its place in the tree kept in the file)
    const rest = flat ? L.list.filter((t) => !L.place(t)) : L.roots(null);
    let h = '';
    const byState = () => {
      let out = '';
      for (const [word, text] of STATES) {
        const rows = rest.filter((t) => stateOf(t) === word);
        if (!rows.length) continue;
        const key = `state:${word}`;
        out += header(key, text);
        if (!folded(key)) out += sectionRows(rows, L, r, ui, trackRow, key, `Tracks: ${text}`, '', true);
      }
      return out;
    };
    // WHY no second header under Pinned: the pinned rows head the one list of tracks, the rest right below them past a
    // faint line that takes no height, so every top-level row of the list sits at Claude's pitch from the next (S2.2
    // measures it from a pinned row to the row after it). The list's header is Pinned while anything is pinned, else
    // Tracks, else (every track in a named section) the first section's; that one carries the view button. Named sections, below the list, have their own headers. Pinned stays on
    // top in every grouping, and Group by State puts a header per state word under it (PEP 0027 §4).
    if (L.pinned.length) {
      h += header('pinned', 'Pinned', { view: true });
      if (!folded('pinned')) h += sectionRows(L.pinned, L, r, ui, trackRow, 'pinned', 'Pinned', '', flat);
      h += v.group === 'state' ? byState() : '<div class="box-drop-inline" data-box-heading="tracks" aria-hidden="true"></div>'
        + sectionRows(rest, L, r, ui, trackRow, 'tracks', 'Tracks', 'boxafterpins', flat);
    } else if (!rest.length && view.sections.length) {
      // WHY no Tracks header when every track is in a named section (Zach's tree since Nov 25, BAM and Personal): an
      // empty header above the first section reads as a list that failed to load. The zero-height drop line keeps its
      // place, as under Pinned (a track dragged onto it goes back to the tree), and the view button moves to the first
      // section's header.
      h += v.group === 'state' ? '' : '<div class="box-drop-inline" data-box-heading="tracks" aria-hidden="true"></div>'
        + sectionRows(rest, L, r, ui, trackRow, 'tracks', 'Tracks', '', flat);
    } else {
      h += header('tracks', 'Tracks', { view: true });
      if (!folded('tracks')) h += v.group === 'state' ? byState() : sectionRows(rest, L, r, ui, trackRow, 'tracks', 'Tracks', '', flat);
    }
    const sectionsHead = !L.pinned.length && !rest.length;
    for (const [i, name] of view.sections.entries()) {
      const key = `section:${name}`;
      h += header(key, name, { remove: name, view: sectionsHead && i === 0 });
      if (!folded(key)) h += sectionRows(L.roots(key), L, r, ui, trackRow, key, name, '', flat);
    }
    // Headless Tree takes the rows once they are in the page (the render that called this inserts them first)
    Promise.resolve().then(mountTree);
    if (X.naming) {
      h += `<div class="srow boxnaming"><span class="lead-slot"></span><input class="rn" data-testid="vt-box-name" aria-label="${esc(X.naming.what)}" placeholder="${esc(X.naming.what)}" autocomplete="off" spellcheck="false"></div>`;
    }
    if ((view.problems || []).length) {
      h += `<div class="boxprob" data-testid="vt-tree-problems" title="${esc(view.problems.join('\n'))}">${esc(view.problems.length === 1 ? view.problems[0] : `${view.problems.length} problems in the tree file`)}</div>`;
    }
    return h;
  };

  /** The folds above a box's sidebar row, as X.rows draws it, for sidebar.js's reveal of the open track: {rows: the
   *  boxes shown above it in its branch (their folds are VT.S.tree's), heads: the headers it sits under (VT.S.boxFold
   *  keys)}; null when the sidebar does not list it (archived or done, hidden by Show; in no section the file names). */
  X.foldsAbove = (id) => {
    if (!X.active()) return null;
    const L = layout(true);
    const t = L.here.get(id);
    if (!t) return null;
    const v = X.prefs();
    const rows = [];
    let top = t;
    // a branch climbs to its first box in Pinned or a section (placed rows head their section) or to a root of the tree
    if (v.group === 'parent') {
      for (let p = L.parentOf.get(t.id), seen = new Set([t.id]); p && !L.place(top) && !seen.has(p); p = L.parentOf.get(p)) {
        seen.add(p);
        rows.push(p);
        top = L.here.get(p);
      }
    }
    const where = L.place(top);
    if (where === 'pinned') return { rows, heads: ['pinned'] };
    if (where) return view.sections.includes(where.slice('section:'.length)) ? { rows, heads: [where] } : null;
    // the tree's own list: no header of its own under Pinned; Group by State heads it per state word
    const heads = L.pinned.length ? [] : ['tracks'];
    if (v.group === 'state') heads.push(`state:${stateOf(t)}`);
    return { rows, heads };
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

  // ------------------------------------------------------------------ the row menu (sidebar.js asks for a box's)
  const svg = (d) => `<svg class="i" viewBox="0 0 24 24" aria-hidden="true">${d}</svg>`;
  const ICON = {
    // Claude's view button: the filter glyph, three lines narrowing
    view: svg('<path d="M4 7h16M7 12h10M10 17h4"/>'),
  };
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
    const L = layout(true), t = L.here.get(id);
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
    if (can) mine += citem('Edit aliases', 'boxaliases', { extra: at });
    if (can) mine += citem('Fork', 'boxfork', { extra: at, key: 'F' });
    let place = '';
    if (can) {
      // WHY only in the manual tree: elsewhere the list's order is the view's, and a move there would be one nobody sees
      const sib = X.manual() ? siblingsOf(t.id) : null;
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
  /** A menu's items answer the pointer once it has moved since the menu opened. WHY (2026-11-25): a menu kept on screen
   *  near the window's bottom opens over the ··· the pointer just clicked, and the browser reports the item that
   *  appears under the still pointer as hovered; Open in then opened its submenu by itself, and a letter typed next
   *  went beside the menu Zach was reading. Claude's menus (Radix) open a submenu on the pointer's movement over its
   *  item, never on the item appearing under it. tests/test_box_menu_hover.py */
  // a press or a key (how a menu opens, or is driven by keys) disarms the hover until the pointer moves again
  const still = { moved: false };
  const movedSince = () => still.moved;
  for (const type of ['pointerdown', 'keydown']) document.addEventListener(type, () => { still.moved = false; }, true);
  document.addEventListener('pointermove', (ev) => {
    if (still.moved || !(ev.movementX || ev.movementY)) return;
    still.moved = true;
    // the first real move over the item that was already under the pointer: answer it now (no new pointerover comes)
    if (VT.pop === 'rowmenu' || VT.pop === 'boxview') ev.target.dispatchEvent(new PointerEvent('pointerover', { bubbles: true, clientX: ev.clientX, clientY: ev.clientY }));
  }, true);
  /** Hovering an item with a › opens its submenu beside it; hovering another item of the menu closes it. */
  document.addEventListener('pointerover', (ev) => {
    if (VT.pop !== 'rowmenu' || !VT.rowMenu || !X.has(VT.rowMenu.id)) return;
    if (!movedSince()) return;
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

  /** A paused row's status (PEP 0027 §3): two bars where the status dot sits (the row's right end), in the muted ink; the hover says who paused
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
  // ------------------------------------------------------------------ the view menu (PEP 0027 §4)
  /** Claude's view menu (Zach's screenshot, Nov 24): Group by › · Sort by › · Show › | New section | Reset to defaults ·
   *  View all; each submenu's pick on the right of its item, checked in the submenu. */
  const labelOf = (list, key) => (list.find(([k]) => k === key) || [key, key])[1];
  const CHECK = '<svg class="mcheck" viewBox="0 0 16 16" aria-hidden="true"><path d="M3.5 8.5l3 3 6-7" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>';
  function viewMenu() {
    const v = X.prefs(), at = X.viewAt || { left: 8, bottom: 80 };
    const sub = (text, kind, value) => `<button class="mi" role="menuitem" data-act="boxviewsub" data-viewsub="${kind}" aria-haspopup="menu"><span class="ml">${esc(text)}</span>${value ? `<span class="mval">${esc(value)}</span>` : ''}<span class="r mchev" aria-hidden="true">›</span></button>`;
    const shows = sub('Group by', 'group', labelOf(GROUPS, v.group)) + sub('Sort by', 'sort', labelOf(SORTS, v.sort)) + sub('Show', 'show', '');
    const make = VT.B && VT.B.can('edit') ? citem('New section', 'boxnaming', { extra: ' data-kind="section"' }) : '';
    const reset = citem('Reset to defaults', 'boxviewreset') + citem('View all', 'boxviewall');
    const w = 248, left = Math.max(8, Math.min(window.innerWidth - w - 8, at.left));
    let h = `<div class="menu rowmenu clmenu boxviewmenu" data-pop data-testid="vt-box-viewmenu" role="menu" aria-label="View" style="left:${left}px;top:${at.bottom + 4}px;width:${w}px">${groups(shows, make, reset)}</div>`;
    if (X.viewSub) h += viewSubmenu(X.viewSub, v);
    return h;
  }
  function viewSubmenu(s, v) {
    const pick = (kind, key, text) => `<button class="mi" role="menuitemradio" aria-checked="${v[kind] === key}" data-act="boxviewpick" data-kind="${kind}" data-value="${key}"><span class="ml">${esc(text)}</span>${v[kind] === key ? CHECK : ''}</button>`;
    const flag = (key, text, on) => `<button class="mi" role="menuitemcheckbox" aria-checked="${on}" data-act="boxviewshow" data-value="${key}"><span class="ml">${esc(text)}</span>${on ? CHECK : ''}</button>`;
    const items = s.kind === 'group' ? GROUP_ORDER.map((k) => pick('group', k, labelOf(GROUPS, k))).join('')
      : s.kind === 'sort' ? SORTS.map(([k, text]) => pick('sort', k, text)).join('')
        : flag('archived', 'Archived', !!VT.S.boxArchived) + flag('done', 'Done', !!v.done);
    const w = 180, n = s.kind === 'sort' ? 4 : s.kind === 'group' ? 3 : 2;
    const left = s.x + w + 8 > window.innerWidth ? Math.max(8, s.left - w - 4) : s.x;
    const top = Math.max(8, Math.min(s.y - 6, window.innerHeight - 16 - 32 * n));
    return `<div class="menu rowmenu clmenu boxsubmenu" data-pop data-testid="vt-box-view-${s.kind}" role="menu" aria-label="${s.kind === 'group' ? 'Group by' : s.kind === 'sort' ? 'Sort by' : 'Show'}" style="left:${left}px;top:${top}px;width:${w}px">${items}</div>`;
  }
  function subOf(mi, kind) {
    const r = mi.getBoundingClientRect(), menu = mi.closest('.menu').getBoundingClientRect();
    return { kind, x: menu.right - 2, y: r.top, left: menu.left };
  }
  /** Hovering Group by, Sort by or Show opens its submenu beside it; hovering New section, Reset or View all closes it. */
  document.addEventListener('pointerover', (ev) => {
    if (VT.pop !== 'boxview') return;
    if (!movedSince()) return;   // as the row menu: only once the pointer has moved (see above)
    const mi = ev.target.closest && ev.target.closest('[data-testid="vt-box-viewmenu"] .mi');
    if (!mi) return;
    const kind = mi.dataset.viewsub || null;
    if (kind && X.viewSub && X.viewSub.kind === kind) return;
    if (!kind && !X.viewSub) return;
    X.viewSub = kind ? subOf(mi, kind) : null;
    VT.render();
  });

  X.overlay = (pop) => {
    if (pop === 'boxview' && view) return viewMenu();
    if (pop === 'boxaliases' && aliasEdit) {
      return `<div class="dialog-scrim"><div class="dialog" data-pop role="dialog" aria-modal="true" aria-labelledby="vt-box-alias-title">
        <div class="dh"><b id="vt-box-alias-title">Edit aliases</b></div>
        <p class="dsub">${esc(X.nameOf(aliasEdit.id))} · Track name from README.md</p>
        <label class="fl">Search aliases · one per line<textarea rows="4" data-testid="vt-box-aliases" spellcheck="false">${esc(aliasEdit.text)}</textarea></label>
        <div class="dfoot"><button class="btn" data-act="pop" data-id="boxaliases">Cancel</button><button class="btn primary" data-act="boxaliassave"${aliasEdit.saving ? ' disabled' : ''}>Save aliases</button></div></div></div>`;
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

  /** PEP 0032: Home's line for the boxes on this machine the tree does not list (tree.json `found`), with Add all
   *  (act/tree discover, `vt tree discover --add`). A vt serve that ticks lists a box that appears by itself within
   *  30 s, so this shows the ones it offers instead: those already there, unlisted, at its first look on this machine
   *  (left out by someone, or waiting for a parent), and every one on a launch that does not tick (a lane's --no-tick). */
  X.foundLine = () => {
    const found = view && Array.isArray(view.found) ? view.found : [];
    if (!found.length || !(VT.B && VT.B.can('edit'))) return '';
    const what = found.length === 1 ? `1 box found on this machine, not in the tree: ${found[0].path}` : `${found.length} boxes found on this machine, not in the tree`;
    return `<p class="sub" data-testid="vt-home-found" title="${esc(found.map((f) => `${f.path}  ${f.title}`).join('\n'))}">${esc(what)} · <button class="btn small" data-act="boxdiscover" data-testid="vt-home-found-add">Add all</button></p>`;
  };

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
  let aliasEdit = null;
  document.addEventListener('input', (ev) => {
    if (VT.pop === 'boxaliases' && ev.target.dataset.testid === 'vt-box-aliases') aliasEdit.text = ev.target.value;
  });
  const idOf = (el) => el.dataset.id || (VT.rowMenu && VT.rowMenu.id);
  Object.assign(VT.actions, {
    boxpin(el) { VT.pop = null; tree({ op: 'pin', id: idOf(el) }, true); },
    boxunpin(el) { VT.pop = null; tree({ op: 'unpin', id: idOf(el) }, true); },
    boxaliases(el) {
      const t = byId.get(idOf(el));
      if (!t) return;
      aliasEdit = { id: t.id, text: (t.aliases || []).join('\n'), saving: false };
      X.sub = null;
      VT.pop = 'boxaliases';
      VT.render();
      document.querySelector('[data-testid="vt-box-aliases"]')?.focus();
      return false;
    },
    boxaliassave() {
      if (!aliasEdit || aliasEdit.saving) return false;
      const edit = aliasEdit;
      edit.saving = true;
      tree({ op: 'rename', id: edit.id, aliases: edit.text.split(/\r?\n/) }).then((answer) => {
        if (edit !== aliasEdit || VT.pop !== 'boxaliases') return;
        edit.saving = false;
        if (answer) VT.pop = null;
        VT.render();
      });
    },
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
      X.viewSub = null;
      VT.pop = VT.pop === 'boxview' ? null : 'boxview';
    },
    /** A click on Group by / Sort by / Show opens (or closes) its submenu, as hovering does. */
    boxviewsub(el) { const kind = el.dataset.viewsub; X.viewSub = X.viewSub && X.viewSub.kind === kind ? null : subOf(el, kind); },
    /** Group by › / Sort by › pick: this viewer's, kept with the page's other choices (VT.save, after every action). */
    boxviewpick(el) {
      VT.S.boxView = Object.assign({}, VT.S.boxView || {}, { [el.dataset.kind]: el.dataset.value });
      VT.pop = null; X.viewSub = null;
    },
    /** Show › Archived / Done: whether those rows are listed. */
    boxviewshow(el) {
      if (el.dataset.value === 'archived') VT.S.boxArchived = !VT.S.boxArchived;
      else VT.S.boxView = Object.assign({}, VT.S.boxView || {}, { done: !X.prefs().done });
      VT.pop = null; X.viewSub = null;
    },
    boxviewreset() { VT.S.boxView = Object.assign({}, VIEW_DEFAULTS); VT.S.boxArchived = false; VT.pop = null; X.viewSub = null; },
    /** View all: Home, the table of every track (Claude's opens its full list). */
    boxviewall() { VT.pop = null; X.viewSub = null; VT.go('#/'); return false; },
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
    /** Home's Add all (PEP 0032): `vt tree discover --add`; vt serve looks again and lists what it finds at the top level. */
    boxdiscover() { tree({ op: 'discover' }).then(() => VT.render()); return false; },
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
    boxdrop(target) {
      if (target && target.ok) tree(target.body, true).then((said) => {
        // WHY: the first move in an automatic view is real work, then Manual shows the saved order.
        if (said && !X.manual()) {
          VT.S.boxView = Object.assign(X.prefs(), { group: 'parent', sort: 'manual' });
          VT.save();
          VT.render();
        }
      });
      return false;
    },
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
    if (!id || !X.has(id) || !X.manual()) return;
    ev.preventDefault();
    step(id, ev.key === 'ArrowUp' ? -1 : 1);
  });

  // ------------------------------------------------------------------ drag: Headless Tree's (PEP 0030)
  // Zach, Nov 24: "we should deinftily use like a stock tree here etc to get thoose nice folder/drag and drop reordering
  // interactions". Headless Tree is the tree model and the drag (boxtree.js: its settings, and a drop as act/tree's move):
  // between two rows, onto one, out to the left below a parent's last child, never into its own subtree, and its keyboard
  // drag. It renders nothing, so after every render it is handed the rows sidebar.js drew, and its drop line and target
  // are drawn here. WHY the rows' own HTML drag and no pointer handler: Headless Tree is built on the HTML drag events; a
  // row is a link, and its drag carrying the box's address is harmless (dropped outside the page, it is that link).
  let HT = null, ht = null, htTried = false;
  let refused = false;    // Headless Tree refused the last dragover (its own subtree): no target is shown there
  let pressedOn = null;   // where the press began: a drag never starts on the ··· or the fold chevron
  const kids = new Map(); // the tree section as shown: a row's id (boxTree.ROOT: the top level) -> its children's ids
  const bar = document.createElement('div');
  bar.className = 'boxdropline';
  bar.hidden = true;
  document.body.appendChild(bar);
  // where Headless Tree's keyboard drag would drop, for a screen reader (its React package's AssistiveTreeDescription)
  const said = document.createElement('div');
  said.setAttribute('aria-live', 'assertive');
  said.dataset.testid = 'vt-box-dragsaid';
  said.style.cssText = 'position:fixed;left:0;top:0;width:1px;height:1px;overflow:hidden;clip-path:inset(50%);white-space:nowrap';
  document.body.appendChild(said);
  const metaOf = (name) => { const el = document.querySelector(`meta[name="${name}"]`); return el ? el.getAttribute('content') : null; };
  /** The vendored module at the build vt serve names (PEP 0023: a page never mixes two builds), else its plain path. */
  const treeUrl = () => new URL(metaOf('vt-tree') ? `vendor/headless-tree@${metaOf('vt-tree')}/index.mjs` : 'vendor/headless-tree/index.mjs', document.baseURI).href;
  function loadTree() {
    if (htTried) return;
    htTried = true;
    import(/* @vite-ignore */ treeUrl()).then((m) => { HT = m; mountTree(); })
      .catch((e) => { console.warn('Vibe Tracks: Headless Tree did not load, so the rows do not drag:', e); });
  }
  const canDrag = (items) => X.active() && !!(VT.B && VT.B.can('edit')) && !VT.editing
    && (!items || items.every((item) => !item.getId().startsWith('/')));
  const treeOf = () => (ht && ht.getElement() && ht.getElement().isConnected ? ht : null);
  /** A row is being dragged, by the pointer or the keyboard: Headless Tree's own drag state. */
  function dragging() { const d = ht && ht.getState().dnd; return !!(d && d.draggedItems && d.draggedItems.length); }
  const byKeys = () => dragging() && [1, 2].includes(ht.getState().assistiveDndState);   // Started, Dragging
  const rowId = (el) => el.dataset.node.slice('track:'.length);
  const ROW = '[role="treeitem"][data-node^="track:"]';
  const HEADING = '[data-box-heading]';
  const DROP = `${ROW}, ${HEADING}`;
  // A slash cannot occur in a track ID. Headless Tree sees the section headings as parents of their displayed rows.
  const nodeId = (el) => el.matches(HEADING) ? `/${el.dataset.boxHeading}` : rowId(el);
  function nameOf(id) {
    if (id.startsWith('/section:')) return id.slice(9);
    if (id.startsWith('/state:')) return STATES.find(([state]) => state === id.slice(7))[1];
    return id === '/pinned' ? 'Pinned' : id === '/tracks' ? 'Tracks' : X.nameOf(id);
  }
  /** px per level and from a row's edge to its title, as sidebar.js's CSS draws them (--tree-ind, the lead slot). */
  function geometry(rows) {
    const ind = parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--tree-ind')) || 14;
    const r = rows[0], t = r && r.querySelector('.t');
    const lead = t ? t.getBoundingClientRect().left - r.getBoundingClientRect().left - (+r.dataset.depth || 0) * ind : 36;
    return { ind, lead };
  }
  /** Convert the displayed parent to an atomic move in the file. A computed state group only supplies a neighbour. */
  function dropMove(body) {
    const track = byId.get(body.id);
    if (!track || !body.parent) return;
    if (body.parent === '/pinned') {
      body.pinned = true;
      delete body.parent;
    } else {
      if (view.pinned.includes(body.id)) body.pinned = false;
      if (body.parent.startsWith('/section:')) {
        body.section = body.parent.slice(9);
        delete body.parent;
      } else {
        const neighbour = byId.get(body.before || body.after);
        if (body.parent.startsWith('/state:') && !neighbour) return;
        body.parent = neighbour ? neighbour.parent : body.parent.startsWith('/') ? null : body.parent;
        if (track.section) body.section = null;
      }
    }
    VT.actions.boxdrop({ ok: true, body });
  }
  /** After every render, hand Headless Tree the rows in the order and groups drawn by the sidebar. */
  function mountTree() {
    const container = HT && canDrag() ? document.querySelector('[data-testid="vt-home-sidebar"] .side-list') : null;
    if (!container) { if (ht) ht.registerElement(null); return; }
    if (!ht) {
      ht = VT.boxTree.create(HT, { children: (id) => kids.get(id) || [], name: nameOf, canDrag,
        canDrop: (_items, target) => target.item.getId() !== VT.boxTree.ROOT, onMove: dropMove, onChange: paint });
    }
    if (ht.getElement() === container && dragging()) return;   // the drag in flight keeps the rows it measures
    if (byKeys()) ht.stopKeyboardDrag();                        // its rows left the page
    const headings = [...container.querySelectorAll(HEADING)];
    const groups = new Map([...container.querySelectorAll('[data-box-group]')].map((el) => [el.dataset.boxGroup, el]));
    const flat = X.prefs().group !== 'parent';
    const L = layout(true);
    kids.clear();
    kids.set(VT.boxTree.ROOT, headings.map(nodeId));
    for (const t of L.list) kids.set(t.id, flat ? [] : L.kids.get(t.id).map((k) => k.id));
    for (const heading of headings) {
      const group = groups.get(heading.dataset.boxHeading);
      kids.set(nodeId(heading), group ? [...group.querySelectorAll(ROW)].filter((el) => el.dataset.depth === '0').map(rowId) : []);
    }
    const rows = [...container.querySelectorAll(ROW)];
    const nodes = [...container.querySelectorAll(DROP)];
    ht.setConfig((c) => Object.assign({}, c, { indent: geometry(rows).ind }));
    const expanded = rows.filter((el) => el.getAttribute('aria-expanded') === 'true').map(rowId);
    ht.applySubStateUpdate('expandedItems', [...expanded, ...headings.filter((el) => groups.has(el.dataset.boxHeading)).map(nodeId)]);
    ht.rebuildTree();
    const items = ht.getItems();
    // WHY: a drop is measured on Headless Tree's rows; were they not the rows on screen, it would move the wrong track
    if (items.length !== nodes.length || items.some((it, i) => it.getId() !== nodeId(nodes[i]))) {
      ht.registerElement(null);
      rows.forEach((el) => { el.draggable = false; });
      console.warn('Vibe Tracks: the tree on screen is not the tree Headless Tree reads, so the rows do not drag');
      return;
    }
    if (ht.getElement() !== container) {
      ht.registerElement(null);
      ht.registerElement(container);
      container.addEventListener('keydown', keyDrag);
    }
    items.forEach((it, i) => {
      const el = nodes[i], meta = it.getItemMeta();
      if (it.getElement() !== el) { it.registerElement(null); it.registerElement(el); }
      if (!el.matches(ROW)) return;
      el.draggable = true;
      el.setAttribute('aria-setsize', String(meta.setSize));
      el.setAttribute('aria-posinset', String(meta.posInSet + 1));
    });
  }
  /** While Headless Tree's keyboard drag runs (Ctrl+Shift+D, then ↑ ↓, Enter or Esc) the arrows are its own: sidebar.js's
   *  focus move must not run on the same key. Added after Headless Tree's own listener on the same element, so it runs second. */
  function keyDrag(ev) { if (dragging() && /^(ArrowUp|ArrowDown|ArrowLeft|ArrowRight|Enter|Escape)$/.test(ev.key)) ev.stopPropagation(); }
  /** The drop line where Headless Tree says it goes (getDragLineData(), at the title's column of its level), or the row it
   *  would go under; nothing over a refused row. */
  function paint() {
    document.querySelectorAll('.boxdroponto').forEach((el) => el.classList.remove('boxdroponto'));
    bar.hidden = true;
    const tree = treeOf();
    const target = tree && dragging() && !refused ? tree.getDragTarget() : null;
    if (target && !VT.boxTree.ordered(target) && target.item.getId().startsWith('/state:')) {
      said.textContent = '';
      return;
    }
    said.textContent = target && byKeys() ? whereSaid(target) : '';
    if (!target) return;
    if (!VT.boxTree.ordered(target)) {
      const el = target.item.getId() !== VT.boxTree.ROOT ? target.item.getElement() : null;
      if (el && el.isConnected) el.classList.add('boxdroponto');
      return;
    }
    const line = tree.getDragLineData();
    if (!line) return;
    const box = tree.getElement().getBoundingClientRect();
    const { ind, lead } = geometry([...tree.getElement().querySelectorAll(ROW)]);
    const inset = lead - ind - 4;  // the synthetic section level has no visible indent
    bar.style.left = `${Math.round(box.left + line.left + inset)}px`;
    bar.style.top = `${Math.round(box.top + line.top - 1)}px`;
    bar.style.width = `${Math.max(40, Math.round(line.width - inset - 6))}px`;
    bar.hidden = false;
  }
  function whereSaid(target) {
    const name = (it) => nameOf(it.getId());
    const moving = ht.getState().dnd.draggedItems.map(name).join(', ');
    if (!VT.boxTree.ordered(target)) return `${moving}: onto ${name(target.item)}${target.item.getId().startsWith('/') ? '' : ', as its sub-track'}. Enter drops, Escape cancels.`;
    const under = target.item.getId() === VT.boxTree.ROOT ? 'at the top level' : `under ${name(target.item)}`;
    return `${moving}: ${under}, place ${target.insertionIndex + 1}. Enter drops, Escape cancels.`;
  }
  function endDrag() { document.documentElement.classList.remove('vt-boxdragging'); refused = false; paint(); }
  // Headless Tree's row handlers (getProps(): onDragStart, onDragOver, onDrop, ...) on the rows sidebar.js drew, one
  // listener per event on the document, as React would attach them
  const HANDLERS = { dragstart: 'onDragStart', dragenter: 'onDragEnter', dragover: 'onDragOver', dragleave: 'onDragLeave',
    drop: 'onDrop', dragend: 'onDragEnd' };
  function dropPosition(ev, el) {
    // A heading is only a destination, never a sibling. Its entire height receives tracks, even when collapsed.
    const heading = el.matches(HEADING), box = el.getBoundingClientRect();
    return { clientX: ev.clientX + (ht.getConfig().indent || 14),
      clientY: heading ? box.top + box.height / 2 : ev.clientY, dataTransfer: ev.dataTransfer,
      preventDefault: () => ev.preventDefault(), stopPropagation: () => ev.stopPropagation() };
  }
  for (const [type, handler] of Object.entries(HANDLERS)) {
    document.addEventListener(type, (ev) => {
      const at = ev.target && ev.target.closest ? ev.target : null;
      const tree = treeOf();
      const row = at && tree ? at.closest(DROP) : null;
      if (!row || !tree.getElement().contains(row)) {
        // a link outside the editable Headless Tree model has no sidebar drag of its own
        if (type === 'dragstart' && at && X.active() && at.closest('[data-box-section]')) ev.preventDefault();
        if (type === 'dragend') endDrag();
        return;
      }
      if (type === 'dragstart') {
        if (!row.matches(ROW) || !canDrag() || (pressedOn && pressedOn.closest && pressedOn.closest('[data-act="rowmenu"], [data-act="treefold"], input'))) { ev.preventDefault(); return; }
        if (ev.dataTransfer) ev.dataTransfer.effectAllowed = 'move';
        refused = false;
        document.documentElement.classList.add('vt-boxdragging');
      }
      const props = tree.getItemInstance(nodeId(row)).getProps();
      // State headings present computed data. Drops still work on the rows, which are real tracks.
      if (row.dataset.boxHeading?.startsWith('state:') && ['dragenter', 'dragover', 'drop'].includes(type)) {
        refused = true;
        paint();
        return;
      }
      if (type === 'dragenter' || type === 'dragover') {
        // WHY its dragover on a dragenter too: a browser sends dragover on a timer of its own (and may skip one while the
        // pointer moves), so the first event over a new row is its dragenter; the target follows the pointer from there
        props.onDragOver(dropPosition(ev, row));
        refused = !ev.defaultPrevented;
        if (type === 'dragenter') props.onDragEnter(dropPosition(ev, row));
        paint();
        return;
      }
      if (type === 'dragleave') {
        // WHY only when the pointer is off the tree: a row's text and dot send leaves of their own, and so does every row
        // crossed on the way; Headless Tree's leave means "over no row" (it drops the target 100 ms later, unless a row
        // took the pointer)
        const box = tree.getElement().getBoundingClientRect();
        if (ev.clientX < box.left || ev.clientX >= box.right || ev.clientY < box.top || ev.clientY >= box.bottom) props.onDragLeave(ev);
        return;
      }
      if (props[handler]) props[handler](type === 'drop' ? dropPosition(ev, row) : ev);
      if (type === 'drop' || type === 'dragend') endDrag();
    });
  }
  // Headless Tree's focus follows the page's, so its keyboard drag starts from the row a person is on
  document.addEventListener('focusin', (ev) => {
    const tree = treeOf(), row = tree && ev.target && ev.target.closest ? ev.target.closest(ROW) : null;
    if (row && tree.getElement().contains(row) && !dragging()) tree.getItemInstance(rowId(row)).setFocused();
  });
  document.addEventListener('mousedown', (ev) => { pressedOn = ev.target; }, true);
  // a drag whose row left the page mid-way never hears its dragend; the browser sends no pointer move during a drag, so
  // the next one means it is over
  document.addEventListener('pointermove', () => { if (dragging() && !byKeys()) { ht.applySubStateUpdate('dnd', null); endDrag(); } });

  // ------------------------------------------------------------------ a box's own site in the main pane
  // Zach, 2026-11-25: "how fast the screens apper when you click them right now they take wayyyyy to long to load". Each
  // box opened keeps its own frame (PEP 0028 §8.1): a box opened again is shown at once, as it was left (its page, its
  // tab, its scroll), instead of loading its site anew (94-112 requests, 2.5-5 MB, 0.9-7.6 s measured on his Preview).
  // The frames not shown are parked outside the pane, where the browser does not render them.
  const pane = document.createElement('div');
  pane.id = 'vt-boxpane';
  pane.dataset.testid = 'vt-box-pane';
  pane.hidden = true;
  // PEP 0028 §8.3: while the box clicked draws itself, the last box stays on screen with a thin line moving along the
  // pane's top; with no box to keep (the first opened from Home), the pane in the page's own colours says which box is
  // opening. Both only after 100 ms (boxes.css), so a switch that is done by then shows neither.
  const wait = document.createElement('div');
  wait.className = 'boxwait';
  wait.dataset.testid = 'vt-box-wait';
  wait.hidden = true;
  wait.innerHTML = '<div class="boxwaitbar"></div><div class="boxwaitname"></div>';
  pane.appendChild(wait);
  document.body.appendChild(pane);
  // WHY 24 on desktop: at 8, cycling through the 18 visible tracks evicted every dashboard before its next visit.
  // Each parked dashboard measured about 14 MB. Keep the smaller cache on devices that report 4 GB of RAM or less.
  const deviceMemory = navigator.deviceMemory;
  const KEEP = deviceMemory && deviceMemory <= 4 ? 8 : 24;
  X.KEEP = KEEP;
  /** box id -> { el: its iframe, box, onPage: the page of its site it shows, as its frame host last said ({box, path,
   *  search, hash}) or as last asked, v: the served revision it was loaded at, used: when it was last the route's, ready:
   *  its page has drawn itself (its frame host says so, PEP 0028 §8.3) }. */
  const frames = new Map();
  let current = null;   // the frame the route names
  let onScreen = null;  // the frame on screen: the route's once it has drawn itself, the last one until then
  let waking = null;    // one ready frame held in the pane for an ordinary link press
  let clock = 0;
  /** The other loopback name: another origin than this page's, the same vt serve ('' off loopback: this origin). */
  function boxOrigin() {
    const host = location.hostname === 'localhost' ? '127.0.0.1' : 'localhost';
    return /^(127\.0\.0\.1|localhost)$/.test(location.hostname) ? `${location.protocol}//${host}${location.port ? ':' + location.port : ''}` : location.origin;
  }
  /** A page of the box's site, framed by the frame host (box-frame.html) on the box's origin, which says where the box's
   *  page is as the reader moves in it (PEP 0028 §8). */
  function siteOf(t, path, version, keep, generation, implicit) {
    // WHY a catalogue token is already an exact implicit selection. Explicit dashboard and authored URLs stay canonical.
    const src = implicit && t.site_overview
      ? VT.boxPage.hrefOf(t.id, path, null, null, false, t.site_overview)
      : VT.boxPage.hrefOf(t.id, path, version, keep, implicit);
    const issued = generation ? `&generation=${generation}` : '';
    return `${boxOrigin()}/static/box-frame.html?src=${encodeURIComponent(src)}&parent=${encodeURIComponent(location.origin)}${issued}`;
  }
  // WHY use site_version: the server keys it by the served artifact, even when an upgrade keeps the box commit.
  const siteRevision = (t) => String(t.site_version || '');
  function make(t) {
    const el = document.createElement('iframe');
    el.title = 'The box\'s own site';
    el.setAttribute('referrerpolicy', 'no-referrer');
    el.dataset.box = t.id;
    const f = { el, box: t.id, onPage: null, v: siteRevision(t), used: 0, ready: false };
    frames.set(t.id, f);
    return f;
  }
  /** WHY 17 s: the frame host's own bound (box-frame.html: the stock dashboard's longest wait before it says ready). A
   *  frame whose host never says it has drawn (vt serve restarting under it, an error page) is shown after it, as is. */
  const MOST_MS = 17000;
  function go(f, t, path, { version, keep, implicit = false } = {}) {
    if (waking?.frame === f) waking = null;
    const gen = (f.gen = (f.gen || 0) + 1);
    const url = siteOf(t, path, version, keep, gen, implicit);
    f.v = siteRevision(t);
    f.implicit = implicit;
    f.resolvingDefault = implicit;
    f.onPage = { box: t.id, path, search: keep ? keep.search : '', hash: keep ? keep.hash : '' };
    f.el.dataset.page = path;
    f.ready = false;
    setTimeout(() => { if (f.gen === gen && !f.ready && frames.get(f.box) === f) { f.ready = true; present(); } }, MOST_MS);
    // WHY replace: moving the frame must not add a history entry (Back leaves the box page, not the frame's last page)
    try { if (f.el.isConnected && f.el.contentWindow && f.el.dataset.loaded) { f.el.contentWindow.location.replace(url); return; } } catch (e) { /* not loaded */ }
    f.el.dataset.loaded = '1';
    // set before it joins the page, so its first page replaces the frame's blank one: no history entry of its own
    f.el.src = url;
    if (!f.el.isConnected) pane.appendChild(f.el);
  }
  /** Which frame is on screen (data-frame): the route's once its page has drawn itself (§8.3); until then the one that
   *  was on screen, held as it is (inert: it is no longer the route's) under the moving line, or, with none, the pane
   *  saying which box is opening. A frame moving within its own box (a link, Back, a live reload) stays on screen. Every
   *  other frame is out of sight and reached by nothing (a click, a Tab, a screen reader): parked out of the pane, where
   *  the browser does not render it, once its page has drawn; in the pane but invisible while it draws (a press's
   *  frame, the one clicked, a parked one's live reload), so it is ready when it is shown. A ready frame is also
   *  brought into the pane invisibly during its link's press so the renderer can resume before the native click.
   *  WHY leave those frames in the viewport: the
   *  browser runs no animation frame in a frame out of the viewport, and the stock dashboard waits on them before it
   *  draws (measured: parked, it never got ready). */
  function present() {
    if (onScreen && frames.get(onScreen.box) !== onScreen) onScreen = null;
    if (current && (current.ready || current === onScreen)) onScreen = current;
    for (const f of frames.values()) {
      const on = f === onScreen;
      const parked = f.ready && waking?.frame !== f;
      const state = on ? 'shown' : parked ? 'parked' : 'loading';
      if (f.el.dataset.frame !== state) f.el.dataset.frame = state;
      const inactive = f !== onScreen || f !== current;
      if (f.el.inert !== inactive) f.el.inert = inactive;
      if (!inactive) f.el.removeAttribute('aria-hidden');
      else if (!f.el.hasAttribute('aria-hidden')) f.el.setAttribute('aria-hidden', 'true');
    }
    const waiting = !!current && current !== onScreen;
    wait.hidden = !waiting;
    wait.classList.toggle('alone', waiting && !onScreen);
    if (waiting) {
      const name = `Opening ${X.nameOf(current.box)}…`;
      const label = wait.lastElementChild;
      if (label.textContent !== name) label.textContent = name;
    }
  }
  /** At most KEEP frames: the least recently opened go first; the route's and the one on screen are always kept. */
  function evict() {
    if (frames.size <= KEEP) return;
    const old = [...frames.values()].filter((f) => f !== current && f !== onScreen).sort((a, b) => a.used - b.used);
    while (frames.size > KEEP && old.length) {
      const f = old.shift();
      if (waking?.frame === f) waking = null;
      f.el.remove();
      frames.delete(f.box);
    }
  }
  /** PEP 0031 (search): open a track on a page of its site (`page` as the route names it: '' its default, 'landing', a
   *  path) at a place in that page (`frame`, the page's own hash: the dashboard's #spec, #node=spec:S2.11). The route
   *  moves as a click on the row moves it; the frame is sent to the place at once, so the page's own hash lands. */
  X.openAt = (id, page, frame) => {
    const t = byId.get(id);
    if (!t) return false;
    VT.go(VT.boxPage.hashOf(id, page || ''));
    // the box's own frame (kept or new, §8.1) is sent to the hit's page and place, so a box already open moves there
    // too. WHY explicit: the route alone shows a kept frame as it was left. (Written against go(t, …) before frames were
    // kept, this sent nothing: a search hit in a kept box opened the box on its old page.)
    const f = frames.get(id) || make(t);
    const path = wanted(t, { page });
    go(f, t, path, { keep: frame ? { search: '', hash: frame } : null, implicit: implicitDefault(t, page, path) });
    f.used = ++clock;
    present();
    evict();
    return true;
  };
  /** The page of the open box's site the route names: its default page (site_default: the dashboard when it has one). */
  const defaultPage = (t, f) => t.site_default ||
    ((f ?? frames.get(t.id))?.resolvedDefault?.catalog === siteRevision(t) ? 'dashboard/' : '');
  const wanted = (t, r) => VT.boxPage.pathOf(r && r.page, defaultPage(t));
  const implicitDefault = (t, page, path) => !page && t.site_build?.kind === 'package' &&
    (!path || (path === 'dashboard/' && !!t.site_overview));
  const sameRevision = (f, revision) => f.v === revision ||
    (f.resolvedDefault?.catalog === revision && f.v === f.resolvedDefault.key);
  const onWantedPage = (f, path, implicit) => f.onPage?.path === path && (path !== '' || f.implicit === implicit);
  X.treeReady = ({ ready }) => {
    const frame = current;
    if (!frame || hintRead || pulledForward) return;
    const build = byId.get(frame.box)?.site_build;
    const hint = ready.find(item => item?.id === frame.box && item.head === build?.head && /^[a-f0-9]{40}$/.test(item.token));
    if (!hint) return;
    const generation = frame.gen, address = location.hash;
    const key = `${generation}/${hint.head}/${hint.token}`;
    const pending = () => {
      const actual = VT.parseRoute(), applied = VT.route, track = byId.get(frame.box);
      return !document.hidden && !dragging() && current === frame && frame.gen === generation && location.hash === address &&
        actual?.name === 'track' && actual.id === frame.box && !actual.page &&
        applied?.name === 'track' && applied.id === frame.box && !applied.page &&
        frame.implicit && !frame.v && track?.site_build?.kind === 'package' && track.site_build.head === hint.head &&
        !siteRevision(track) && track.site_build.phase !== 'failed';
    };
    if (!pending() || frame.readyHint === key) return;
    hintRead = Promise.resolve(reading).then(() => {
      // WHY wait for the in-flight read: it may have requested the catalog before this generation was ready.
      if (!pending() || pulledForward) return;
      frame.readyHint = key;
      pulledForward = true;
      return poll(pending);
    }).finally(() => { hintRead = null; });
  };
  X.keptSwitch = (from, route) => {
    if (pane.hidden || !current || current !== onScreen || current.box !== from || !current.ready || dragging()) return null;
    const t = byId.get(route.id), f = frames.get(route.id);
    if (!t || !f?.ready) return null;
    const path = wanted(t, route);
    if (!onWantedPage(f, path, implicitDefault(t, route.page, path)) || !sameRevision(f, siteRevision(t))) return null;
    return () => {
      // The mounted shell skips sync(). Consume the press here so a later switch can park this frame normally.
      waking = null;
      current = f;
      f.used = ++clock;
      present();
    };
  };
  /** PEP 0028 §8.2: a box's frame starts loading on the press of a link that opens it (a sidebar row, a row on Home),
   *  not on the click that follows, so its site loads while the button is down. An already-ready frame needs only its
   *  renderer woken up when it is on the page the link names. The native click still decides whether it is shown. */
  function prepare(id, page, link) {
    const t = byId.get(id);
    if (!t || !X.active()) return;
    const path = wanted(t, { page });
    const implicit = implicitDefault(t, page, path);
    const held = frames.get(id);
    if (held) {
      if (!pane.hidden && held !== current && held !== onScreen && held.ready && onWantedPage(held, path, implicit) &&
          sameRevision(held, siteRevision(t)) && !link.hasAttribute('target') && !link.hasAttribute('download')) {
        waking = { frame: held, link, from: location.hash };
        present();
      }
      return;
    }
    const f = make(t);
    go(f, t, path, { implicit });
    f.used = ++clock;
    present();
    evict();
  }
  function parkWaking() {
    if (!waking) return;
    waking = null;
    present();
  }
  X.parkWaking = parkWaking;
  // WHY mousedown, not pointerdown: the same press for a mouse or a trackpad. Headless Tree owns drag and drop.
  document.addEventListener('mousedown', (ev) => {
    parkWaking();
    if (ev.button !== 0 || ev.ctrlKey || ev.metaKey || ev.shiftKey || ev.altKey || !ev.target || !ev.target.closest) return;
    const a = ev.target.closest('a[href^="#/track/"]');
    // a row's own controls (its ··· menu, its fold) open no page
    if (!a || ev.target.closest('[data-act]') !== a.closest('[data-act]')) return;
    const r = VT.routeOf(a.getAttribute('href'));
    if (r && r.name === 'track' && X.has(r.id)) prepare(r.id, r.page, a);
  }, true);
  document.addEventListener('mouseup', () => {
    const released = waking;
    if (!released) return;
    // Let the browser run the release's click and its native fragment update before treating it as canceled.
    requestAnimationFrame(() => { if (waking === released && location.hash !== released.link.hash) parkWaking(); });
  }, true);
  document.addEventListener('pointerout', (ev) => {
    if (waking?.link.contains(ev.target) && !waking.link.contains(ev.relatedTarget)) parkWaking();
  }, true);
  document.addEventListener('pointercancel', parkWaking, true);
  document.addEventListener('dragstart', parkWaking, true);
  window.addEventListener('blur', parkWaking);
  function sync() {
    const r = VT.route;
    const t = r && r.name === 'track' ? byId.get(r.id) : null;
    const main = document.querySelector('#vt-home > main.main');
    const wakeEnded = waking && (waking.from !== location.hash || !waking.link.isConnected);
    if (wakeEnded) waking = null;
    // a box row is a link, and drags only where Headless Tree reads it
    document.querySelectorAll('[data-box-section] a[role="treeitem"]').forEach((a) => { a.draggable = false; });
    mountTree();
    if (!t || !X.active() || !main) {
      // every kept frame parks with the pane (display: none renders nothing), and none is the route's; a box opened
      // from here next starts on the pane's own colours, never on the page of a box left before
      if (current || onScreen || wakeEnded) { current = null; onScreen = null; present(); }
      pane.hidden = true;
      return;
    }
    const path = wanted(t, r);
    const implicit = implicitDefault(t, r.page, path);
    const f = frames.get(t.id) || make(t);
    if (!onWantedPage(f, path, implicit)) go(f, t, path, { implicit });
    f.used = ++clock;
    if (current !== f || wakeEnded) { current = f; present(); }
    evict();
    const m = main.getBoundingClientRect();
    const bar = main.querySelector('.topbar');
    const top = bar && bar.offsetParent && bar.getBoundingClientRect().height ? bar.getBoundingClientRect().bottom : Math.max(0, m.top);
    Object.assign(pane.style, { left: `${Math.round(m.left)}px`, top: `${Math.round(top)}px`, width: `${Math.round(m.width)}px`, height: `${Math.round(window.innerHeight - top)}px` });
    pane.hidden = false;
  }
  /** S1.4: a kept box's site changed on disk: its frame reloads in place, shown or not, on the page the reader left it on
   *  (its tab kept), so a box opened again is current; a box whose first build just landed moves from "building" to
   *  the page its track opens on. A box gone from the tree loses its frame. */
  function live(was) {
    const before = new Map((was ? was.tracks : []).map((t) => [t.id, t]));
    for (const f of [...frames.values()]) {
      const t = byId.get(f.box);
      if (!t) {
        if (waking?.frame === f) waking = null;
        if (f !== current) { f.el.remove(); frames.delete(f.box); }
        continue;
      }
      const v = siteRevision(t);
      if (sameRevision(f, v)) continue;
      // WHY a parked frame waits for a build: vt serve keeps 16 sites built (PEP 0028 §3), so a new box's build can remove
      // a kept box's; reloading it then would ask for that build again and remove the next one's, round the kept boxes
      if (f !== current && !v) continue;
      const r = VT.route;
      const at = f.onPage?.path || '';
      const old = before.get(f.box);
      const onRoute = f === current && r?.name === 'track' && r.id === f.box;
      const explicitLanding = at === '' && !f.implicit && old?.site_build?.kind === 'package';
      const page = onRoute ? r.page : explicitLanding ? VT.boxPage.LANDING :
        VT.boxPage.pageOf(at, old ? defaultPage(old, f) : '');
      const path = wanted(t, { page });
      go(f, t, path, { version: v, keep: at === path ? f.onPage : null, implicit: implicitDefault(t, page, path) });
    }
    present();
  }
  /** The frame host says where the box's page went (a link in the box's own site, Back, a tab): the address follows,
   *  in place (replaceState: the frame's own navigation is the one history entry, and the frame is not moved again). */
  window.addEventListener('message', (ev) => {
    if (ev.origin !== boxOrigin()) return;
    let f = null;
    for (const x of frames.values()) if (ev.source === x.el.contentWindow) { f = x; break; }
    if (!f) return;
    const m = ev.data;
    if (m?.vt === 'box-work' && f === current && f === onScreen) {
      const change = m.change || {};
      const reply = (result, error) => ev.source.postMessage({ vt: 'box-work-result', id: m.id, result, error }, ev.origin);
      const verbs = { claim: 'Claim', release: 'Release', done: 'Mark done' };
      if (!Object.hasOwn(verbs, change.action) || typeof change.idea !== 'string' || change.idea.length > 128) {
        reply(null, 'Invalid idea action'); return;
      }
      // WHY the owner confirms here: box pages can run their own scripts on a separate origin, and never receive
      // the host token or the ability to perform a mutation silently. The target comes from the selected host frame.
      if (!window.confirm(`${verbs[change.action]} ${change.idea} in ${X.nameOf(f.box)}?`)) {
        reply(null, 'Canceled'); return;
      }
      VT.B.act('boxwork', { action: change.action, idea: change.idea, owner: change.owner, ref: change.ref, track: f.box })
        .then((answer) => answer.ok ? reply(answer.body) : reply(null, answer.body?.error || `HTTP ${answer.status}`),
              (error) => reply(null, error.message));
      return;
    }
    if (!m || m.vt !== 'box-frame' || typeof m.href !== 'string') return;
    const here = VT.boxPage.at(m.href);
    // WHY the generation: the same WindowProxy lives across wrapper navigations, including late reports.
    if (!here || here.box !== f.box || m.generation !== String(f.gen)) return;
    if (f.resolvingDefault) {
      f.resolvingDefault = false;
      const key = here.path === 'dashboard/' && VT.boxPage.defaultKeyOf(m.href);
      if (key) {
        // WHY this generation only: the server resolved the bare open before a catalog poll. Its canonical doc
        // determines the bare hash and lets the first poll confirm the build without navigating a warm frame again.
        f.resolvedDefault = { catalog: f.v, key };
        f.v = key;
        f.implicit = false;
      }
    }
    f.onPage = here;
    f.el.dataset.page = here.path;
    // §8.3: has its page drawn itself (a host that does not say is taken at its word: drawn)
    const ready = m.ready !== false;
    if (ready !== f.ready) { f.ready = ready; present(); }
    const r = VT.route, t = byId.get(here.box);
    if (f !== current || !t || !r || r.name !== 'track' || r.id !== here.box) return;
    const query = (location.hash.split('?')[1]) || '';
    const page = here.path === '' && r.page === VT.boxPage.LANDING ? r.page : VT.boxPage.pageOf(here.path, defaultPage(t, f));
    const hash = VT.boxPage.hashOf(here.box, page, query);
    if (hash === location.hash) return;
    // WHY read the address too: a user can choose a new route before its queued hashchange updates VT.route.
    const requested = VT.parseRoute();
    if (requested.name !== r.name || requested.id !== r.id || requested.page !== r.page) return;
    try { history.replaceState(history.state, '', `${location.pathname}${location.search}${hash}`); } catch (e) { return; }
    VT.route = VT.parseRoute();
  });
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
  setInterval(() => {
    // WHY consume the next slot: the hint advances an ordinary conditional read without adding a poll.
    if (pulledForward) pulledForward = false;
    else poll();
  }, POLL_MS);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) poll(); });
})();
