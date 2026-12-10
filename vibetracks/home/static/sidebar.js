/* Vibe Tracks home · sidebar (B2): always on, in Claude Code's visual language (Zach, Oct 9: "I don't want to
   relearn a new sidebar"): Claude's row height, type, hover and selected fills, the same status dots (amber waits on
   you, grey blinking works, blue is new since you looked, a hollow ring is idle, a warning glyph is an error) and the
   account button bottom-left.
   NOT Claude's grouping key: Claude groups chats by the repo folder they started in; this is ONE TREE OF TRACKS, a
   top-level track at the first level and its sub-tracks under it (vibe-parent, any depth). A row's title opens the
   track's page; its chevron folds its sub-tracks.
   WHY one kind of row (Zach, Oct 25: "lets just have one concept. that of a track. tracks can have children tracks.
   that is all that is needed to know"; PEP 0011 §14): a top-level track is a row like any other, never a heavier
   "project" row with a page of its own, and "New track" makes a top-level track or a sub-track (vt new --parent).
   Obsidian + Claude rows (Zach, Nov 25, superseding Oct 16's hover chevron; ruler v4, PEP 0004 of vibetracks_agent): a
   tree row with sub-tracks leads with its fold chevron, always shown (Obsidian's file explorer); its status sits at the
   row's right end (Claude's sidebar), where `···` takes its place on hover; the title opens, the chevron folds, never the
   other way round. A row with nothing below is simply a row: an empty leading slot, no chevron, no "nothing inside"
   line (Oct 25).
   Sessions no track's rules join are a count only ("Other sessions", PEP 0011 §2.4), never listed. No account chip.
   WHY one model and no switch: Zach picked the tree, V1, from the Oct 16 prototype; V2 (section headers) and V3 (V1
   plus a "Needs you" shelf) and the bottom-right drop-down that switched them were cut at the bar (PEP 0011 §10.4,
   P8: one view per pick; docs/VIEWS.md, "Sidebar"). */
(function () {
  'use strict';
  const VT = window.VT;
  const esc = VT.esc;

  function row(o) {
    const cls = ['srow', o.cls || '', o.sel ? 'sel' : ''].join(' ').trim();
    const attrs = `class="${cls}"${o.testid ? ` data-testid="${o.testid}"` : ''}${o.extra || ''}${o.title ? ` title="${esc(o.title)}"` : ''}`;
    const inner = `${o.lead}<span class="t">${o.text}</span>${o.meta ? `<span class="meta">${o.meta}</span>` : ''}`;
    return o.href ? `<a ${attrs} href="${esc(o.href)}">${inner}</a>` : `<button ${attrs}${o.act ? ` data-act="${o.act}"` : ''}${o.id ? ` data-id="${esc(o.id)}"` : ''}>${inner}</button>`;
  }
  const lead = (k) => `<span class="sd lead">${VT.ui.icon({ name: k })}</span>`;

  // ------------------------------------------------------------------ nested tracks (docs/peps/0005, VT-024)
  // A track's `tree` (compose.nest) names its checked parent; a refused one (unknown id, a cycle) is null there, so
  // it is simply a root here. Shared by the sidebar, views.js and track.js.
  /** The tree over a flat track list: roots, each track's kids, its whole subtree. A track is shown when
   *  keep(t) holds or a descendant is shown (an archived parent still holds its active children, muted). `seenAt`
   *  (optional, VT.trackDot's) rides along so every dot the tree derives reads the same viewer's "seen" times. */
  VT.treeOf = (list, keep, seenAt) => {
    const byId = new Map(list.map((t) => [t.id, t]));
    const children = new Map(list.map((t) => [t.id, []]));
    const roots = [];
    for (const t of list) {
      const parent = t.tree && t.tree.parent && byId.get(t.tree.parent);
      if (parent && parent !== t) children.get(parent.id).push(t); else roots.push(t);
    }
    const memo = new Map();
    const shown = (t) => {
      if (memo.has(t.id)) return memo.get(t.id);
      memo.set(t.id, false);                       // a guard only: the backend has already broken every cycle
      const v = !keep || !!keep(t) || children.get(t.id).some(shown);
      memo.set(t.id, v);
      return v;
    };
    const below = (t, seen) => children.get(t.id).flatMap((k) => (seen.has(k.id) ? [] : (seen.add(k.id), [k, ...below(k, seen)])));
    return { roots: roots.filter(shown), kids: (t) => (children.get(t.id) || []).filter(shown), all: (t) => below(t, new Set([t.id])),
      kept: (t) => !keep || !!keep(t), count: (t) => (children.get(t.id) || []).length, seenAt };
  };
  const tstate = () => VT.S.tree || (VT.S.tree = {});
  /** Folded rows, per viewer (VT.S is saved to localStorage), so a fold survives the 10 s poll and a reload. */
  VT.treeClosed = (id) => !!tstate()[id];
  VT.treeFold = (id, closed) => { if (closed) tstate()[id] = true; else delete tstate()[id]; };
  const DOTRANK = { awaiting: 0, error: 1, running: 2, asof: 3, ready: 4, idle: 5, done: 6 };
  /** A track's OWN dot in a tree (the Board's and Cards' cards, the track page's sub-track rows). Only a group (a parent
   *  with nothing of its own, so no state to show) wears its subtree's worst dot, on its folder glyph. The sidebar's and
   *  the Home's rows with sub-tracks lead with their subtree instead (VT.subtree, V-11). */
  // WHY (docs/peps/0005, "Nested tracks"): a dot is derived, never claimed; a card keeps its own track's state (the Board
  // places it in that column), and a worse state below rides on a separate pip (VT.treeRoll).
  VT.treeDot = (t, tree) => {
    const seen = tree && tree.seenAt;
    if (!(t.tree && t.tree.group)) return VT.trackDot(t, seen);
    const members = tree.all(t);
    return members.length ? members.map((x) => VT.trackDot(x, seen)).sort((a, b) => (DOTRANK[a] ?? 9) - (DOTRANK[b] ?? 9))[0] : VT.trackDot(t, seen);
  };
  /** The dot a roll-up word wears (vt state's rollup.word over the subtree). */
  const ROLLDOT = { needs_you: 'awaiting', error: 'error', working: 'running' };
  /** The roll-up pip: set when vt state's roll-up of a parent's subtree (state.json rollup.word) is MORE severe than
   *  the parent's own dot. `{dot, word, counts}`; null means no pip.
   *  WHY vt state's word and never a walk over the children here: the browser computes no state word (P6); the roll-up
   *  is computed once, in state.json, and the page only draws it. */
  VT.treeRoll = (t, tree) => {
    if (!t || !t.rollup || (t.tree && t.tree.group)) return null;
    const dot = ROLLDOT[t.rollup.word] || 'idle';
    const own = VT.trackDot(t, tree && tree.seenAt);
    return (DOTRANK[dot] ?? 9) < (DOTRANK[own] ?? 9) ? { dot, word: t.rollup.word, counts: t.rollup.counts || {} } : null;
  };
  // ------------------------------------------------------------------ a row with sub-tracks reads its subtree first (V-11)
  // WHY (the fix round's needs_zach #3, default applied; display only and reversible): a company's top-level row read
  // "Stale" while vt state's roll-up of its subtree read needs_you, and another read "no activity in 7 d" beside a child
  // marked "moving · just now". A Home or sidebar row whose track has children leads with state.json's rollup (its word, its
  // waiting, its subtree's activity); the track's OWN word moves to the tooltip. Every field is vt state's rollup
  // (contract F), never a walk over the children here (P6). The Board and Cards keep a card in its own state's column.
  /** The subtree a row with children shows (state.json's rollup, renamed), or null for a leaf or a bundle with none. */
  VT.subtree = (t) => {
    const r = t && t.rollup;
    if (!r || !r.word || !((t.children || []).length)) return null;
    const has = (k) => Object.prototype.hasOwnProperty.call(r, k);
    return { word: r.word, counts: r.counts || {}, waiting: r.waiting || null,
      // undefined: a bundle written before contract F (no subtree activity); null: nothing ingested (not observed)
      worked_s_24h: has('worked_s_24h') ? r.worked_s_24h : undefined, worked_s_7d: has('worked_s_7d') ? r.worked_s_7d : undefined,
      live: has('live') ? r.live : undefined, last_activity: has('last_activity') ? r.last_activity : undefined };
  };
  /** The dot a subtree's word wears (Claude's meanings, as VT.trackDot gives a track's own). */
  const SUBDOT = { needs_you: 'awaiting', error: 'error', working: 'running', done: 'done', archived: 'done' };
  VT.subtreeDot = (sub) => SUBDOT[sub.word] || 'idle';
  /** The row's dot: its subtree's when it has children (V-11), else its own (VT.treeDot). */
  VT.rowDot = (t, tree) => { const sub = VT.subtree(t); return sub && !(t.tree && t.tree.group) ? VT.subtreeDot(sub) : VT.treeDot(t, tree); };
  /** "Needs you across 4 sub-tracks (1 needs you, 2 stale, 1 idle) · own state: Stale: …": a subtree row's tooltip. */
  VT.subtreeTitle = (t) => {
    const sub = VT.subtree(t);
    if (!sub) return VT.dotTitle(t);
    const counts = countsText(sub.counts);
    return `${VT.WORD[sub.word] || sub.word} across its subtree${counts ? ` (${counts})` : ''} · own state: ${VT.dotTitle(t)}`;
  };
  /** A subtree row's state cell props (VT.ui.stateWord): the rollup word, its waiting count, the own word on hover. */
  VT.subtreeStateProps = (t) => {
    const sub = VT.subtree(t);
    const w = sub.waiting;
    return { word: sub.word, why: VT.subtreeTitle(t), dot: VT.subtreeDot(sub), needCount: w ? w.count : null, noCount: !w,
      waitingSeconds: null, href: '#/review' };
  };
  const countsText = (counts) => Object.entries(counts || {}).filter(([, n]) => n).map(([w, n]) => `${n} ${(VT.WORD[w] || w).toLowerCase()}`).join(', ');
  VT.pipTitle = (roll) => `Sub-tracks: ${VT.WORD[roll.word] || roll.word}${countsText(roll.counts) ? ` (${countsText(roll.counts)})` : ''}`;
  /** Puts the pip inside the first status dot of `html` (a VT.sd or a VT.stateWord), at its lower right. The pip is a
   *  <b>, not a .sd, so the dot stays the row's one dot. */
  VT.withPip = (html, roll) => {
    if (!roll) return html;
    const label = esc(VT.pipTitle(roll));
    const pip = `<b class="pip ${roll.dot}" data-testid="vt-tree-pip" data-pip="${roll.dot}" role="img" title="${label}" aria-label="${label}"></b>`;
    return html.replace(/(<span class="sd [^"]*"[^>]*>(?:<i><\/i>|<svg.*?<\/svg>))(<\/span>)/, `$1${pip}$2`);
  };
  /** The words for a parent's roll-up: how many sub-tracks, and which one sets its state. */
  VT.treeWhy = (t, tree) => {
    const all = tree ? tree.all(t) : [], roll = t.rollup || {};
    const counts = countsText(roll.counts);
    return `${all.length} sub-track${all.length === 1 ? '' : 's'}${roll.word ? ` · subtree ${VT.WORD[roll.word] || roll.word}${counts ? ` (${counts})` : ''}` : ''}`;
  };
  /** A tree row's status: the status dot (plus the roll-up pip when a sub-track is worse), or for a group (a parent with
   *  nothing of its own) the folder glyph wearing its subtree's dot as a badge (Storybook's folder rows). The sidebar
   *  draws it at the row's right end (trackRow's tail). `tree` is optional: it only says when this viewer last looked
   *  (seenAt). */
  VT.treeLead = (t, dot, tree) => {
    if (t.tree && t.tree.group) {
      return `<span class="sd tgroup" data-dot="${dot}" data-testid="vt-tree-folder" title="A group: no KPIs or work of its own">${VT.ui.icon({ name: 'folder' })}<span class="badge">${VT.ui.statusDot({ kind: dot })}</span></span>`;
    }
    return VT.withPip(VT.ui.statusDot({ kind: dot }), VT.treeRoll(t, tree));
  };

  // ------------------------------------------------------------------ Notion's row (Zach, Oct 16)
  /** Whether a tree row is unfolded: a row with sub-tracks starts open and remembers being folded (props.folded:
   *  VT.S.tree, by track id), at any level, the top one included; a row with nothing below has nothing to unfold.
   *  WHY no unfolding of a leaf any more (Zach, Oct 25: "Drop the 'No sub-tracks' placeholder rows, so a leaf track is
   *  simply a row"; PEP 0011 §14). */
  VT.nodeOpen = (id, kids, ui) => (kids ? !(ui.folded || {})[id] : false);
  VT.setNodeOpen = (id, kids, open) => { if (kids) VT.treeFold(id, !open); };
  const viewerFolds = () => ({ folded: VT.S.tree || {} });

  /** The leading slot: a row with sub-tracks shows its fold chevron here, always (▸ folded, ▾ open); a leaf leaves the
   *  slot empty, so titles at one depth line up. The chevron is its own target and never follows the row's link. `fold`
   *  null: a leaf. `fold.inert`: the row cannot fold right now (it is being renamed), so the glyph stays and does nothing. */
  // WHY the chevron always shows, left (Zach, Daily Note - Nov 25 2026, # Issues with vibe tracks: "Its not clear from
  // the outside what has things where you can fold ... one option here is to swithc to like obisdan we show the vheron
  // on the left side ... and then on the right now we put the status icon"; his image: Obsidian's file explorer). It
  // supersedes the Oct 16 / Nov 25-morning hover chevron in the dot's slot (S2.9 of ruler v3): hidden until hover, a
  // reader could not tell which rows fold. The fold target stays at the row's left edge and the title stays the open
  // target (Oct 16: "it became hard to click to open vs click to fold/unfold").
  function leadSlot(fold) {
    if (!fold) return '<span class="lead-slot"></span>';
    if (fold.inert) return `<span class="lead-slot"><span class="lchev inert${fold.open ? ' open' : ''}" aria-hidden="true">${VT.ui.icon({ name: 'caret' })}</span></span>`;
    const what = fold.kids ? `${fold.kids} ${fold.noun}${fold.kids === 1 ? '' : 's'}` : fold.name;
    const label = `${fold.open ? 'Fold' : 'Unfold'} ${what}`;
    return `<span class="lead-slot"><span class="lchev${fold.open ? ' open' : ''}" role="button" tabindex="-1" data-act="treefold" data-kind="${fold.kind}"`
      + ` data-id="${esc(fold.id)}" data-kids="${fold.kids}" data-testid="vt-tree-toggle" aria-label="${esc(label)}" title="${esc(label)} (← →)">${VT.ui.icon({ name: 'caret' })}</span></span>`;
  }
  /** `···`: the row's actions, shown on hover (Notion's). Only what works today is in it (rowMenu). */
  const more = (kind, id, name) => `<span class="more" role="button" tabindex="-1" data-pop data-act="rowmenu" data-kind="${kind}" data-id="${esc(id)}"`
    + ` data-node="${esc(kind + ':' + id)}" data-testid="vt-side-more" aria-haspopup="menu" aria-label="${esc('More for ' + name)}" title="Rename, share, a new sub-track">${VT.ui.icon({ name: 'dots' })}</span>`;
  /** The row's right end: its status (the dot, the dot with its roll-up pip, a group's folder, a paused row's glyph) at
   *  rest, and `···` in the same place on hover, focus or with its menu open, as Claude's sidebar does. `moreHtml` ''
   *  for a row with no actions (being renamed). */
  const tail = (status, moreHtml) => `<span class="tail" data-testid="vt-side-status">${status}${moreHtml}</span>`;

  /** PEP 0025: a box's roll-up as vt serve computed it (tree.json `rollup`): the pip when a sub-track is worse (waits on
   *  you, or is broken), with the words that name it; null for no pip. */
  VT.boxPip = (roll) => (roll && roll.worse ? { dot: roll.worse === 'needs_you' ? 'awaiting' : 'error', word: roll.worse,
    counts: roll.worse === 'needs_you' ? { blocked: roll.blocked || 0 } : {} } : null);
  /** A box row's hover: its own state, then its subtree (how many, the worse one) and the agents working across it. */
  const boxTitle = (t, roll) => {
    const pip = VT.boxPip(roll);
    const below = roll.below ? ` · ${roll.below} sub-track${roll.below === 1 ? '' : 's'}${pip ? (roll.worse === 'needs_you' ? `, ${roll.blocked || 0} blocked below` : ', one broken below') : ''}` : '';
    const agents = roll.agents ? ` · ${roll.agents} agent${roll.agents === 1 ? '' : 's'} working${roll.below ? ' across it and its sub-tracks' : ''}` : '';
    return `${VT.dotTitle(t)}${below}${agents}`;
  };

  function trackRow(t, r, depth, nkids, open, tree, doc, ui) {
    const own = tree.kept(t);
    // PEP 0025: a box row is its OWN state plus a pip when a sub-track is worse, and the agents working across its subtree
    // (S3.4: "its own state, plus a pip"), all vt serve's; a note track's parent keeps V-11 below
    const boxRoll = t.box && t.box.rollup ? t.box.rollup : null;
    // a row with sub-tracks wears its subtree's dot (V-11), its own state in the title
    const sub = nkids && !boxRoll ? VT.subtree(t) : null;
    const dot = sub ? VT.subtreeDot(sub) : VT.treeDot(t, tree);
    const roll = nkids && t.rollup ? t.rollup : null;
    // WHY the counts roll up only while folded: open, each sub-track shows its own right below; the dot always rolls up
    const folded = !!roll && !open;
    const members = [t].concat(folded ? tree.all(t) : []);
    // WHY vt state's numbers only (round 3, P6): a folded row stands for its subtree, so it reads rollup.live; an open
    // one reads its own; unknown (null) says so, never 0 or nothing
    const n = boxRoll ? (boxRoll.agents || null) : folded ? VT.subtreeLive(t) : VT.liveCount(t);
    const unseen = VT.B.notIngested(t) || (!VT.B.owner() && !(t.summary && t.summary.sessions));
    const unknown = n == null && !unseen && !boxRoll;
    const liveWhy = unknown ? (folded ? 'live unknown across this subtree' : VT.B.liveWhy(t) || 'live unknown') : '';
    const ages = members.filter((x) => x.state.word === 'needs_you').map((x) => VT.needAge(x, doc)).filter((x) => x != null);
    const age = dot === 'awaiting' && ages.length ? VT.ui.ageBadge({ seconds: Math.max(...ages) }) : '';
    const up = t.tree && t.tree.parent ? `track:${t.tree.parent}` : '';
    // WAI-ARIA tree view: aria-expanded only on a row that has rows under it; a leaf is simply a row (Oct 25)
    const tree_ = ` role="treeitem" aria-level="${depth + 1}"${nkids ? ` aria-expanded="${open ? 'true' : 'false'}"` : ''} style="--depth:${depth}"`
      + ` data-depth="${depth}" data-node="${esc('track:' + t.id)}" data-up="${esc(up)}" data-kids="${nkids}"`
      + ` data-parent="${esc((t.tree && t.tree.parent) || '')}" data-own-dot="${VT.trackDot(t, tree.seenAt)}"`
      + `${roll ? ` data-rollup="${esc(roll.word)}"` : ''}${t.tree && t.tree.group ? ' data-group="1"' : ''}`;
    // the lead: the subtree's dot alone (V-11: the subtree IS the row's primary state, so no pip repeats it), else the
    // own dot with vt state's roll-up pip
    const leadHtml = sub ? VT.ui.statusDot({ kind: dot }) : boxRoll ? VT.withPip(VT.ui.statusDot({ kind: dot }), VT.boxPip(boxRoll)) : VT.treeLead(t, dot, tree);
    if (VT.isRenaming('track', t.id, 'side')) {
      return `<div class="srow tnode nrow sel editing" data-testid="vt-side-track" data-track-id="${esc(t.id)}" data-dot="${dot}"${tree_}>${leadSlot(nkids ? { inert: true, open } : null)}${VT.rnInput()}${tail(leadHtml, '')}</div>`;
    }
    const sel = r.name === 'track' && r.id === t.id;
    const title = boxRoll ? boxTitle(t, boxRoll)
      : (nkids ? `${VT.WORD[(roll || {}).word] || VT.WORD[t.state.word]} across ${VT.treeWhy(t, tree)} · own state ${VT.dotTitle(t)}` : VT.dotTitle(t))
      + (n ? ` · ${n} live session${n === 1 ? '' : 's'}${folded ? ' in this subtree' : ''}` : unknown ? ` · ${liveWhy}` : '') + ' · double-click to rename';
    const count = boxRoll ? (n ? `<span class="n" data-agents="${n}" title="${n} agent${n === 1 ? '' : 's'} working${boxRoll.below ? ' across this track and its sub-tracks' : ''}">${n}</span>` : '')
      : n ? `<span class="n" data-live="${n}" title="${n} live session${n === 1 ? '' : 's'}${folded ? ' across this track and its sub-tracks' : ''}">${n}</span>`
        : unknown ? `<span class="n unk" data-live="unknown" title="${esc(liveWhy)}">?</span>` : '';
    const fold = nkids ? { kind: 'track', id: t.id, kids: nkids, open, noun: 'sub-track', name: t.title } : null;
    // PEP 0027 §3: a paused box wears the pause glyph in its status's place (the row's right end) and a muted title; its
    // hover says who paused it
    const paused = t.box && t.box.paused && VT.boxes && VT.boxes.pausedLead ? t.box.paused : null;
    // WHY the full title on the text itself (truthful rendering): the row ellipsizes a long title, the text keeps it
    return `<a class="srow tnode nrow${sel ? ' sel' : ''}${own ? '' : ' muted'}${ui.menu === 'track:' + t.id ? ' menu-open' : ''}" data-testid="vt-side-track" href="#/track/${encodeURIComponent(t.id)}" data-track-id="${esc(t.id)}" data-dot="${dot}"${t.box ? '' : ` data-rename="track:${encodeURIComponent(t.id)}:side"`}${tree_}${paused ? ' data-paused="1"' : ''} title="${esc(paused ? `${VT.boxes.pausedWhy(paused)} · ${title}` : title)}">`
      + `${leadSlot(fold)}<span class="t${paused ? ' paused' : ''}" title="${esc(t.title)}">${esc(t.title)}</span>`
      + `<span class="meta">${age}${count}</span>${tail(paused ? VT.boxes.pausedLead(paused) : leadHtml, more('track', t.id, t.title))}</a>`;
  }

  /** Every track as one tree, depth-first: a top-level track at level 1, its sub-tracks one level deeper each, an
   *  unfolded row's sub-tracks right under it. A done or archived track is left out unless something under it is not
   *  (VT.ACTIVE, as every level reads it). */
  function trackRows(r, ui, tree) {
    let h = '';
    const walk = (t, depth) => {
      const kids = tree.kids(t);
      const open = VT.nodeOpen(t.id, kids.length, ui);
      h += trackRow(t, r, depth, kids.length, open, tree, ui.doc, ui);
      if (open) kids.forEach((k) => walk(k, depth + 1));
    };
    tree.roots.forEach((t) => walk(t, 0));
    return h;
  }

  /**
   * @typedef {Object} SidebarProps
   * @property {Object|null} doc     state.json (vt-state/1): its tracks, each with its parent and children; null while
   *   it is read (Home only)
   * @property {{name: string, id?: string|null}} route the open page: its row is selected
   * @property {number|null} [width] the viewer's dragged width, px (VT.S.sideW; null: Claude's 288). The handle reports
   *   it; the host applies it as --side-w on #vt-home (VT.applySideWidth), so a drag never waits for a render
   * @property {Object<string, boolean>} [folded]    folded rows by track id, at any level (VT.S.tree)
   * @property {function(string): (number|null)} [seenAt] when this viewer last opened a track (VT.seenAt when left out)
   * @property {string|null} [menu]  the row whose `···` menu is open, "track:<id>" (it keeps its hover look)
   */
  /** Claude Desktop's sidebar, copied: Home, Review, New track, then every track as one tree with its status dots (a
   *  top-level track first, its sub-tracks under it), the count of sessions no track claims, the account button. A row
   *  being renamed reads VT.editing (rename.js), the one piece of page state left inside.
   *  @param {SidebarProps} props */
  VT.ui.sidebar = ({ doc: d = null, route: r = { name: 'home' }, width = null, folded = {}, seenAt, menu = null } = {}) => {
    const ui = { doc: d, folded: folded || {}, seenAt, menu };
    const w = VT.clampSide(width || VT.SIDE.def);
    // WHY a handle on the edge and not a splitter control (Zach, Oct 9: "I should be able to resize the side bar"):
    // Claude Desktop's own sidebar resizes by dragging its right edge; double-click puts it back.
    let h = `<aside class="side" data-testid="vt-home-sidebar" aria-label="Navigation"><div class="side-resize" data-testid="vt-side-resize" role="separator" aria-orientation="vertical" aria-label="Resize the sidebar" aria-valuemin="${VT.SIDE.min}" aria-valuemax="${VT.SIDE.max}" aria-valuenow="${w}" tabindex="0" title="Drag to resize · double-click to reset"></div><nav class="side-top">`;
    h += row({ href: '#/', sel: r.name === 'home', testid: 'vt-side-home', lead: lead('home'), text: 'Home' });
    if (d) {
      // PEP 0034: the release register, directly under Home (Zach, Dec 10). Its count is the releases there are (state.json's
      // releases.items, read from the notes by vt state), the newest per sub-assembly one hover away; nothing is counted from words here
      const rel = (d.releases && d.releases.items) || [];
      const latest = rel.filter((x) => x.latest).length;
      h += row({ href: '#/releases', sel: r.name === 'releases', testid: 'vt-side-releases', lead: lead('releases'), text: 'Releases',
        meta: rel.length ? `<span class="fc" data-testid="vt-side-releases-n">${rel.length}</span>` : '',
        title: rel.length ? `${rel.length} release${rel.length === 1 ? '' : 's'}; ${latest} latest, one per sub-assembly` : 'The release register: one note per release of a stable sub-assembly' });
      // WHY no count on Review: state.json carries no total across tracks (PEP 0011 §2.6) and the page sums none (P6);
      // each track's own waiting count is on its row.
      h += row({ href: '#/review', sel: r.name === 'review', testid: 'vt-side-review', lead: lead('review'), text: 'Review',
        title: 'Everything waiting on you, track by track' });
      // PEP 0016: the issue tracker. WHY a count here when Review has none: vt state counts the open issues itself
      // (state.json's issues.counts), so the page shows a number it did not compute
      const ic = d.issues && d.issues.counts;
      // PEP 0025: with boxes listed, Feedback is every box's notes, and its count is vt serve's sum of their open ones
      const boxed = VT.boxes && VT.boxes.active() ? VT.boxes.feedbackOpen() : null;
      const open = boxed != null ? boxed : ic && ic.open;
      // PEP 0018: labelled Feedback, the general frame (issues stay one kind of it); #/issues still opens it
      h += row({ href: '#/feedback', sel: r.name === 'issues', testid: 'vt-side-issues', lead: lead('feedback'), text: 'Feedback',
        meta: open ? `<span class="fc" data-testid="vt-side-issues-open">${open}</span>` : '',
        title: boxed != null ? `${boxed} open feedback note${boxed === 1 ? '' : 's'} across the boxes` : ic ? `${ic.solved} of ${ic.total} solved; ${ic.open} open` : 'Feedback: yours, and from reality (bugs, failures, stale producers)' });
    }
    // WHY only with edit: a new track is a note the writer host writes (vt new); the dialog prints that command.
    // WHY "New track" (Zach, Oct 25: "one concept. that of a track"): it makes a top-level track or, under a parent, a
    // sub-track; the parent is chosen in the dialog, or by a row's ··· "New sub-track…".
    if (VT.B && VT.B.can('edit')) h += row({ act: 'newtrack', id: '', testid: 'vt-side-newtrack', lead: lead('plus'), text: 'New track' });
    // PEP 0031: Claude's "Search  Ctrl+K" row, below New track (Claude's order: New, then Search); Ctrl+K, Ctrl+O, Ctrl+P open it too (search.js)
    if (VT.search) h += row({ act: 'search', id: '', testid: 'vt-side-search', lead: lead('search'), text: 'Search', title: 'Search tracks, pages and the boxes\' files (Ctrl+K, Ctrl+O, Ctrl+P)', meta: `<span class="kbd-hint">${VT.search.HINT}</span>` });
    h += '</nav><div class="side-list">';
    // PEP 0024: when Vibe Tracks' own tree file lists a box, the sidebar lists the boxes (Pinned, the tree, the named
    // sections; boxes.js), with this file's own row; with none it is the tree of notes below, as before
    if (d && VT.boxes && VT.boxes.active()) h += VT.boxes.rows(r, ui, trackRow);
    else if (d) {
      // one tree, one kind of row: every track, a top-level track at the first level (PEP 0011 §14)
      const tree = VT.treeOf(VT.B.viewsOf(d), VT.ACTIVE, seenAt);
      const rows = trackRows(r, ui, tree);
      // WHY a header (S2.2): Claude's list is headed (Recents, Pinned), 13 px --group-font, --group-pt above; style hook .sgh only
      if (rows) h += `<div class="sgh" data-testid="vt-side-tracks-header">Tracks</div>`;
      if (rows) h += `<div class="stree" role="tree" aria-label="Tracks" data-testid="vt-side-tree">${rows}</div>`;
      const other = typeof d.other_sessions === 'number' ? d.other_sessions : 0;
      if (other) {
        // "Other sessions" (PEP 0011 §2.4, step 9): sessions no track's rules join, a count only, never listed.
        h += `<div class="sgroup" data-group="other"><div class="srow empty" data-testid="vt-side-other" title="sessions no track's rules join: a local count, never listed or exported"><span class="lead-slot"></span><span class="t">Other sessions</span><span class="meta"><span class="fc">${other}</span></span></div></div>`;
      }
    }
    h += '</div>';
    // WHY no fallback name (Zach, 2026-10-28): the button names only someone who signed in (online, the account; on a
    // machine, sync.json's user). Signed out it is a generic person and "Sign in", never the repo owner's name.
    const local = VT.ui.syncAccount ? VT.ui.syncAccount() : null;
    const name = VT.B.personLabel(local ? local.email.split('@')[0] : null);
    const face = name ? `<span class="av">${esc(name.slice(0, 1).toUpperCase())}</span><span class="who">${esc(name)}</span>`
      : `<span class="av anon">${VT.ui.icon({ name: 'user' })}</span><span class="who" data-signed-out>Sign in</span>`;
    h += `<div class="side-foot"><button class="acct" data-act="pop" data-id="acct" data-testid="vt-home-account" aria-haspopup="menu">${face}${VT.ui.icon({ name: 'chev', cls: 'chev' })}</button>`
      + `<button class="gear" data-act="pop" data-id="acct" title="Settings" aria-label="Settings">${VT.ui.icon({ name: 'gear' })}</button></div></aside>`;
    return h;
  };

  VT.page('sidebar', {
    render(r) {
      return VT.ui.sidebar({ doc: VT.doc, route: r, width: VT.S.sideW, folded: VT.S.tree || {},
        menu: VT.pop === 'rowmenu' && VT.rowMenu ? VT.rowMenu.key : null });
    },
    overlay(pop) {
      const boxed = VT.boxes && VT.boxes.overlay ? VT.boxes.overlay(pop) : null;   // PEP 0024: a box's menus and dialogs
      if (boxed != null) return boxed;
      if (pop === 'rowmenu') return rowMenu();
      if (pop === 'acct') return acctMenu();
      if (pop === 'newtrack') return newTrack();
      if (pop === 'share') return shareDialog();
      return '';
    },
  });

  /** The `···` menu: only actions that work today (Rename through the fenced write, the owner's Share…), nothing else
   *  (Zach: hide what is unsupported). Anchored at its button as the page stands:
   *  the overlay is built before a re-render replaces the row, so the 10 s poll keeps it in place. */
  function rowMenu() {
    const m = VT.rowMenu;
    if (!m || !VT.doc) return '';
    if (VT.boxes && VT.boxes.has(m.id)) return VT.boxes.menu(m);   // PEP 0024: a box's ··· writes the tree file
    const ico = (n) => `<span class="sd">${VT.ui.icon({ name: n })}</span>`;
    const act = (icon, text, attrs) => `<button class="mi" role="menuitem" ${attrs}>${ico(icon)}<span>${text}</span></button>`;
    let items = '';
    // WHY rename only when the bundle grants it, and through act/set: absent, never greyed (docs/VIEWS.md)
    const t = m.kind === 'track' ? VT.findTrack(m.id) : null;
    if (!t) return '';
    if (VT.canRename()) items += act('pencil', 'Rename', 'data-act="rowrename" data-testid="vt-rowmenu-rename"');
    // a sub-track under this one: the New track dialog with this track as its parent (vt new --parent), where the
    // bundle grants edit, as the sidebar's own "New track" (absent, never greyed)
    if (VT.B && VT.B.can('edit')) items += act('plus', 'New sub-track…', `data-act="newtrack" data-parent="${esc(t.id)}" data-testid="vt-rowmenu-newsub"`);
    // Sharing (docs/VIEWS.md, "Sharing"): the owner's to see on their machine; a share's viewer, and the owner's view
    // online, get no such item (absent, not greyed)
    if (VT.B && VT.B.onMachine()) items += act('open', 'Share…', `data-act="share" data-id="${esc(t.id)}" data-testid="vt-rowmenu-share"`);
    if (!items) items = '<div class="mi faint">Nothing to do here yet</div>';
    const anchor = document.querySelector(`[data-testid="vt-side-more"][data-node="${CSS.escape(m.key)}"]`);
    // a right-click opens it at the pointer, the ··· under its button
    const b = m.at ? { left: m.at.x, bottom: m.at.y - 4 } : anchor ? anchor.getBoundingClientRect() : { left: m.left, bottom: m.bottom };
    const w = 220;
    const left = Math.max(8, Math.min(window.innerWidth - w - 8, b.left));
    const top = Math.max(8, Math.min(b.bottom + 4, window.innerHeight - 132));
    return `<div class="menu rowmenu" data-pop data-testid="vt-side-rowmenu" role="menu" aria-label="Actions" style="left:${left}px;top:${top}px;width:${w}px">${items}</div>`;
  }

  function acctMenu() {
    const d = VT.doc, t = VT.S.theme;
    const seg = (k, l) => `<button class="${t === k ? 'on' : ''}" data-act="theme" data-id="${k}" aria-pressed="${t === k}">${l}</button>`;
    return `<div class="menu acctmenu" data-pop data-testid="vt-home-settings" role="menu">
      ${VT.ui.syncSection ? VT.ui.syncSection() : ''}
      ${machines(d)}${adapters(d)}${sharing()}
      <div class="mh">Settings</div>
      <div class="mi"><span class="sd">${VT.ui.icon({ name: 'sun' })}</span><span>Theme</span><span class="seg r">${seg('system', 'System')}${seg('light', 'Light')}${seg('dark', 'Dark')}</span></div>
      <div class="sep"></div>
      <div class="mh">Keys</div>
      <div class="mi keys"><span><kbd>1</kbd>–<kbd>4</kbd> home views · <kbd>K</kbd> KPI cards / rows · <kbd>Esc</kbd> close</span></div>
    </div>`;
  }

  /** The machines the bundle was computed from, each "as of" its own newest input (bundle.json as_of): never "live". */
  function machines() {
    const list = ((VT.B && VT.B.bundle && VT.B.bundle.as_of) || []).filter((x) => x && x.name);
    if (!list.length) return '';
    const rows = list.map((x, i) => `<div class="mi" data-testid="vt-machine" data-host="${esc(x.name)}">${VT.ui.statusDot({ kind: i === 0 ? 'ready' : 'idle' })}<span class="ell">${esc(x.name)}</span><span class="r">${x.as_of ? 'as of ' + esc(VT.ago(x.as_of)) : 'never'}</span></div>`).join('');
    return `<div class="mh">Machines</div>${rows}<div class="sep"></div>`;
  }
  /** The agent adapters each machine ran (state.json inputs[].adapters), owner bundle only. */
  function adapters(d) {
    const seen = new Map();
    for (const input of (d && d.inputs) || []) {
      for (const a of input.adapters || []) seen.set(`${input.host_name || input.host}:${a.name}`, { host: input.host_name || input.host, a });
    }
    if (!seen.size) return '';
    const rows = [...seen.values()].map(({ host, a }) => `<div class="mi" data-testid="vt-adapter">${VT.ui.statusDot({ kind: a.ok ? 'ready' : 'error' })}<span class="ell" title="${esc(a.problem || (a.sees_all ? 'sees every session of its agent' : 'does not see every session: liveness reads unknown'))}">${esc(a.name)}</span><span class="r">${esc(host)}</span></div>`).join('');
    return `<div class="mh">Agent adapters</div>${rows}<div class="sep"></div>`;
  }

  // ------------------------------------------------------------------ Sharing (view-only in v1, PEP 0011 §4, N5)
  const AUDIENCE = (a) => (a && a.public ? 'Public' : a && a.emails ? `${a.emails.length} ${a.emails.length === 1 ? 'person' : 'people'}` : a && a.domains ? a.domains.join(', ') : 'nobody');
  const VIEW_AS = (a) => (a && a.public ? 'the public' : a && a.domains ? 'the company' : a && a.emails && a.emails.length === 1 ? 'that person' : 'those people');
  const INCLUDE = { sessions: 'sessions', needs: 'needs', memory: 'memory', claims: 'claims', evidence: 'evidence', readme: 'README', tabs: 'tabs', reports: 'reports' };
  const includeText = (inc) => Object.entries(INCLUDE).map(([k, l]) => {
    const v = (inc || {})[k];
    return v === true ? l : v === false ? `no ${l}` : `${l} ${v}`;
  }).join(' · ');
  /**
   * @typedef {Object} SharePanelProps
   * @property {{id: string, title: string}} track
   * @property {Object[]|null} shares the shares that cover it (vt serve's shares.json, `covers` worked out there); null
   *   while the list is read
   * @property {string[]} [problems] what vt serve could not read among the share files
   * @property {string|null} [error]  why the list could not be read
   */
  /** Which shares cover a track, each with its audience and include levels, and "View as" (the command that renders that
   *  export locally, `vt serve --as <share>`). View-only in v1: nothing here changes a share; a share is one file in its
   *  space, shares/<id>.yaml, written on the writer machine. @param {SharePanelProps} props */
  VT.ui.sharePanel = ({ track, shares = null, problems = [], error = null } = {}) => {
    let body;
    if (error) body = `<div class="banner">The share list could not be read: ${esc(error)}</div>`;
    else if (!shares) body = '<p class="faint">Reading the shares…</p>';
    else if (!shares.length) body = '<div class="empty-state" data-testid="vt-share-none">No share covers this track: only your own machines show it.</div>';
    else body = shares.map((x) => `<div class="shr" data-testid="vt-share-row" data-share-id="${esc(x.id)}" data-space="${esc(x.space)}">
        <div class="shh"><b>${esc(x.title || x.id)}</b><code>${esc(x.space)}/${esc(x.id)}</code><span class="pg-tag aud ${x.audience && x.audience.public ? 'pub' : ''}" data-testid="vt-share-audience">${esc(AUDIENCE(x.audience))}</span></div>
        ${x.audience && (x.audience.emails || x.audience.domains) ? `<div class="shl faint">${esc((x.audience.emails || x.audience.domains).join(', '))}</div>` : ''}
        <div class="shl"><span class="faint">Carries</span> ${esc(includeText(x.include))}</div>
        <div class="shl"><span class="faint">Covers this track</span> ${(x.tracks || []).includes(track.id) ? 'by name' : 'under a named track (subtree)'} · ${esc((x.covers || []).length)} track${(x.covers || []).length === 1 ? '' : 's'} in all${x.expires ? ` · expires ${esc(x.expires)}` : ''} · ${x.export ? 'its export is written' : 'not exported yet'}</div>
        <div class="shv">View as ${esc(VIEW_AS(x.audience))}: <button class="btn small" data-act="copy" data-what="the View as command" data-text="${esc(x.command)}" data-testid="vt-share-viewas">${VT.ui.icon({ name: 'copy' })}${esc(x.command)}</button></div></div>`).join('');
    const probs = (problems || []).length ? `<div class="pg-note" data-testid="vt-share-problems">${(problems || []).map(esc).join('<br>')}</div>` : '';
    return `<div class="sharep" data-testid="vt-share-panel" data-track-id="${esc(track.id)}"><p class="dsub">View-only: a share shows an export of the tracks it lists to you, named people, a company domain or the public. Editing by other people waits for per-person keys.</p>${body}${probs}</div>`;
  };
  function shareDialog() {
    const t = VT.findTrack(VT.shareFor);
    if (!t) return '';
    const e = VT.B.shares();
    return `<div class="dialog-scrim"><div class="dialog" data-pop data-testid="vt-share" role="dialog" aria-label="${esc('Share ' + t.title)}">
      <div class="dh"><b>Share · ${esc(t.title)}</b><button class="btn icon ghost" data-act="pop" data-id="share" aria-label="Close">${VT.ui.icon({ name: 'x' })}</button></div>
      ${VT.ui.sharePanel({ track: { id: t.id, title: t.title }, shares: VT.B.sharesOf(t.id), problems: e && e.data ? e.data.problems : [], error: e ? e.error : null })}
      <div class="dfoot"><button class="btn" data-act="pop" data-id="share">Close</button></div></div></div>`;
  }
  /** Settings' Sharing section: every share, its audience, how many tracks it carries, and View as. */
  function sharing() {
    const e = VT.B && VT.B.shares();
    if (!e || !e.data || !e.data.shares.length) return '';
    const rows = e.data.shares.map((x) => `<div class="mi" data-testid="vt-settings-share" data-share-id="${esc(x.id)}"><span class="sd">${VT.ui.icon({ name: 'open' })}</span><span class="ell" title="${esc(includeText(x.include))}">${esc(x.title || x.id)} <span class="faint">· ${esc(AUDIENCE(x.audience))} · ${esc((x.covers || []).length)} tracks</span></span><button class="r btn small ghost" data-act="copy" data-what="the View as command" data-text="${esc(x.command)}" title="${esc(x.command)}">View as</button></div>`).join('');
    return `<div class="mh">Sharing <span class="faint">· view-only</span></div>${rows}<div class="sep"></div>`;
  }

  // ------------------------------------------------------------------ New track: top-level, or a sub-track of a parent
  // WHY print and not write: a note is written by its space's writer host only (PEP 0011 §5), through `vt new` (lane F);
  // vt serve's writes are records, and a new note is never one of them. The dialog shows the command and copies it.
  // WHY "Under" (Zach, Oct 25: "one concept. that of a track. tracks can have children tracks"; PEP 0011 §14): a track
  // is made where it sits in the tree, so the command carries --parent, and a parent fixes the space (vt-track-1: a
  // parent is in the same space).
  const NT = { name: '', space: null, parent: '', dir: '', from: '', publish: false, public: false };
  function slug(s) { return s.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 63) || 'track'; }
  /** The spaces this bundle was computed from (state.json inputs), the home space first when it names one. */
  function spaces() {
    const list = [...new Set(((VT.doc && VT.doc.inputs) || []).map((x) => x.space).filter(Boolean))];
    return list.length ? list : ['<space>'];
  }
  /** The tracks a new one can sit under, in the sidebar's tree order, each with its depth for the indent. */
  function parentsList() {
    const boxed = VT.boxes && VT.boxes.active();
    const tree = VT.treeOf(boxed ? VT.boxes.tracks() : VT.tracks(), boxed ? null : VT.ACTIVE);
    const out = [];
    const walk = (t, depth) => { out.push({ t, depth }); tree.kids(t).forEach((k) => walk(k, depth + 1)); };
    tree.roots.forEach((t) => walk(t, 0));
    return out;
  }
  const parentTrack = () => (NT.parent ? VT.findTrack(NT.parent) || (VT.boxes && VT.boxes.track(NT.parent)) : null);
  const spaceOf = () => { const p = parentTrack(); return p && p.space ? p.space : NT.space || spaces()[0]; };
  function commandText() {
    const name = NT.name.trim(), p = parentTrack();
    return `vt new ${spaceOf()} ${slug(name || 'track')} --title ${JSON.stringify(name || 'New track')}${p ? ` --parent ${p.id}` : ''}\n`;
  }
  function newTrack() {
    // PEP 0026: where the tree lists boxes, a new track is a new box (`vt new "<title>"`, boxes.js), and the dialog runs
    // it; with no box listed the sidebar is the tree of notes, and New track still writes the note's command
    if (VT.boxes && VT.boxes.active() && VT.boxes.newDialog) return VT.boxes.newDialog(NT, parentsList());
    const ok = !!NT.name.trim(), p = parentTrack(), many = spaces().length > 1, space = spaceOf();
    const options = [`<option value=""${p ? '' : ' selected'}>Nothing: a top-level track</option>`]
      .concat(parentsList().map(({ t, depth }) => `<option value="${esc(t.id)}"${p && p.id === t.id ? ' selected' : ''}>${' '.repeat(depth)}${esc(t.title)}${many && t.space ? ` (${esc(t.space)})` : ''}</option>`)).join('');
    const where = p ? `<p class="dnote" data-testid="vt-newtrack-space">In <b>${esc(space)}</b>, the space of ${esc(p.title)}: a sub-track sits in its parent's space.</p>`
      : `<div class="fl">Space</div>
      <div class="folders">${spaces().map((s) => `<button class="frow${s === space ? ' on' : ''}" data-act="ntspace" data-id="${esc(s)}" aria-pressed="${s === space}">${VT.ui.icon({ name: 'folder' })}<span class="ell">${esc(s)}</span></button>`).join('')}</div>`;
    return `<div class="dialog-scrim"><div class="dialog" data-pop data-testid="vt-newtrack" role="dialog" aria-label="New track">
      <div class="dh"><b>${p ? `New sub-track of ${esc(p.title)}` : 'New track'}</b><button class="btn icon ghost" data-act="pop" data-id="newtrack" aria-label="Close">${VT.ui.icon({ name: 'x' })}</button></div>
      <p class="dsub">A track is a note in a space, and a track can have sub-tracks. Its id is the file name and never changes; a rename changes its title only.</p>
      <label class="fl">Name<input data-nt="name" data-testid="vt-newtrack-name" value="${esc(NT.name)}" placeholder="What the track is called" autocomplete="off"></label>
      <label class="fl">Under<select data-nt="parent" data-testid="vt-newtrack-parent">${options}</select></label>
      ${where}
      <div class="fl">Command <span class="faint">· run it on the space's writer machine</span></div>
      <pre class="desc" data-testid="vt-newtrack-command">${esc(commandText())}</pre>
      <p class="dnote"><span class="warnword" data-testid="vt-newtrack-noname"${ok ? ' hidden' : ''}>Give it a name. </span>Nothing is written from here: the writer host writes notes. Copy the command, or ask an agent to run it (its track is written at once, marked as added by an agent).</p>
      ${VT.boxes && VT.boxes.addBlock ? VT.boxes.addBlock(NT) : ''}
      <div class="dfoot"><button class="btn" data-act="pop" data-id="newtrack">Cancel</button><button class="btn primary" data-act="copy" data-what="the vt new command" data-text="${esc(commandText())}" data-testid="vt-newtrack-copy" ${ok ? '' : 'disabled'}>${VT.ui.icon({ name: 'copy' })}Copy command</button></div>
    </div></div>`;
  }
  /** Typing the name updates the command and the Copy button in place (no re-render takes the input from under the
   *  cursor); choosing the parent re-renders the dialog, whose title and space follow it. */
  document.addEventListener('input', (ev) => {
    const field = ev.target.dataset && ev.target.dataset.nt;
    const boxed = VT.boxes && VT.boxes.active() && VT.boxes.syncNew;
    if (field === 'dir' && boxed) { NT.dir = ev.target.value; VT.boxes.syncNew(NT); return; }
    if (field !== 'name') return;
    NT.name = ev.target.value;
    if (boxed) { VT.boxes.syncNew(NT); return; }
    const text = commandText();
    const pre = document.querySelector('[data-testid="vt-newtrack-command"]');
    if (pre) pre.textContent = text;
    const copy = document.querySelector('[data-testid="vt-newtrack-copy"]');
    if (copy) { copy.dataset.text = text; copy.disabled = !NT.name.trim(); }
    const nameless = document.querySelector('[data-testid="vt-newtrack-noname"]');
    if (nameless) nameless.hidden = !!NT.name.trim();
  });
  document.addEventListener('change', (ev) => {
    const field = ev.target.dataset && ev.target.dataset.nt;
    if (field === 'publish' || field === 'public') {
      NT[field] = !!ev.target.checked;
      if (!NT.publish) NT.public = false;
      VT.render();
      return;
    }
    if (field !== 'parent') return;
    NT.parent = ev.target.value;
    VT.render();
  });
  Object.assign(VT.actions, {
    // The chevron sits inside the row's link: fold without following it. A Rows-view chevron (views.js) carries no
    // data-kids and folds a parent track, as it always did.
    treefold(el, ev) {
      if (ev) ev.preventDefault();
      if (ev && ev.detail > 1) return false;
      const id = el.dataset.id, kids = el.dataset.kids == null ? 1 : +el.dataset.kids;
      VT.setNodeOpen(id, kids, !VT.nodeOpen(id, kids, viewerFolds()));
    },
    rowmenu(el, ev) {
      if (ev) ev.preventDefault();
      const key = `${el.dataset.kind}:${el.dataset.id}`;
      if (VT.pop === 'rowmenu' && VT.rowMenu && VT.rowMenu.key === key) { VT.pop = null; return; }
      const b = el.getBoundingClientRect();
      VT.rowMenu = { key, kind: el.dataset.kind, id: el.dataset.id, left: b.left, bottom: b.bottom };
      VT.pop = 'rowmenu';
    },
    rowrename() { const m = VT.rowMenu; VT.pop = null; if (!m) return; VT.startRename(m.kind, m.id, 'side'); return false; },
    rowcopy(el) { VT.pop = null; VT.copy(el.dataset.text, el.dataset.what); },
    theme(el) { VT.S.theme = el.dataset.id; VT.applyTheme(); },
    /** Opens New track: the sidebar's button makes a top-level track; a row's ··· "New sub-track…" names its parent. */
    newtrack(el) {
      NT.parent = (el.dataset && el.dataset.parent) || '';
      // PEP 0027: a box's ··· Fork opens this dialog with its source (`vt new --from`) and a name; New track, with none
      const from = (el.dataset && el.dataset.from) || '';
      if (from || NT.from) NT.name = from ? el.dataset.name || '' : '';
      NT.from = from;
      // WHY Publish starts off each time (PEP 0026): local-only is the default, and a push reaches other people
      Object.assign(NT, { publish: false, public: false });
      VT.pop = 'newtrack';
    },
    ntspace(el) { NT.space = el.dataset.id; },
    /** Opens the Share dialog for a track (its ··· menu, or the track page's Share button). */
    share(el) { VT.shareFor = el.dataset.id; VT.pop = 'share'; },
  });
  // ------------------------------------------------------------------ the tree's keys (WAI-ARIA tree view pattern)
  // ← folds an open row, else moves to its parent; → unfolds a folded row, else moves to its first sub-row; ↑ ↓ move;
  // Enter follows the row's own link (it opens, never folds); the context-menu key (or Shift+F10) opens its `···`.
  // Every row is a track: data-node is "track:<id>".
  const NODE = '[data-testid="vt-home-sidebar"] [role="treeitem"][data-node]';
  const sideItem = (node) => document.querySelector(`[data-testid="vt-home-sidebar"] [role="treeitem"][data-node="${CSS.escape(node)}"]`);
  let treeFocus = null;   // the tree row that had focus, put back after a re-render replaced it (the 10 s poll)
  // WHY (Zach, 2026-10-30): "When I right click the sidebar, I should get the same drop down menu that I would get if I
  // click the 3 dots", as Claude's sidebar does. A row with no ··· keeps the browser's own menu, and so does a row being
  // renamed (its text field needs Paste).
  document.addEventListener('contextmenu', (ev) => {
    const item = ev.target && ev.target.closest && ev.target.closest(NODE);
    if (!item || item.classList.contains('editing')) return;
    const dots = item.querySelector('[data-act="rowmenu"]');
    if (!dots) return;
    ev.preventDefault();
    VT.pop = null;      // a second right-click moves the menu; rowmenu() alone would toggle it shut
    VT.actions.rowmenu(dots);
    VT.rowMenu.at = { x: ev.clientX, y: ev.clientY };
    VT.render();
  });
  document.addEventListener('keydown', (ev) => {
    const item = ev.target && ev.target.closest && ev.target.closest(NODE);
    if (!item || ev.metaKey || ev.ctrlKey || ev.altKey || item.classList.contains('editing')) return;
    const node = item.dataset.node, expanded = item.getAttribute('aria-expanded');
    if (ev.key === 'ContextMenu' || (ev.shiftKey && ev.key === 'F10')) {
      const dots = item.querySelector('[data-act="rowmenu"]');
      if (!dots) return;
      ev.preventDefault();
      VT.actions.rowmenu(dots);
      VT.render();
      return;
    }
    const items = [...item.closest('[role="tree"]').querySelectorAll('[role="treeitem"]')];
    const at = items.indexOf(item), level = +item.getAttribute('aria-level');
    let fold = null, move = null;
    if (ev.key === 'ArrowLeft') { if (expanded === 'true') fold = true; else move = item.dataset.up ? sideItem(item.dataset.up) : null; }
    else if (ev.key === 'ArrowRight') {
      if (expanded === 'false') fold = false;
      else if (expanded === 'true' && items[at + 1] && +items[at + 1].getAttribute('aria-level') > level) move = items[at + 1];
    }
    else if (ev.key === 'ArrowDown') move = items[at + 1];
    else if (ev.key === 'ArrowUp') move = items[at - 1];
    else return;
    ev.preventDefault();
    if (fold !== null) {
      VT.setNodeOpen(node.split(':').slice(1).join(':'), +item.dataset.kids || 0, !fold);
      VT.save();
      VT.render();
      move = sideItem(node);
    }
    if (move) { treeFocus = move.dataset.node; move.focus(); }
  });
  document.addEventListener('focusin', (ev) => {
    const item = ev.target && ev.target.closest && ev.target.closest(NODE);
    treeFocus = item ? item.dataset.node : null;
  });
  document.addEventListener('pointerdown', (ev) => { if (!(ev.target.closest && ev.target.closest('[role="treeitem"]'))) treeFocus = null; });
  const homeRoot = document.getElementById('vt-home');
  if (homeRoot && window.MutationObserver) {
    new MutationObserver(() => {
      if (!treeFocus || (document.activeElement && document.activeElement !== document.body)) return;
      const el = sideItem(treeFocus);
      if (el) el.focus({ preventScroll: true });
    }).observe(homeRoot, { childList: true });
  }

  // ------------------------------------------------------------------ the open track's row is revealed (Obsidian's auto-reveal)
  // WHY (Zach, 2026-11-27): "Now that I have so many vibetrack agents I basically am using search to find them all …
  // Definitely I like the idea of when you open up a new thing, the side bar should scroll there automatically." His
  // sidebar is far taller than the window (71 boxes, five deep), so a deep agent opened from Ctrl+K stayed folded away
  // or below the fold. As Obsidian's file explorer reveals the file it opens: on a route to a track, every fold above its
  // row opens (the rows above it and the section holding it, kept as ordinary folds), then the sidebar's own list
  // scrolls so the row is fully in view: not at all when it already is, centred when it was wholly out of view, at once.
  // Only on the route change (app.js): a re-render (the 10 s poll, a push) never scrolls or unfolds again, so a scroll
  // or a fold made by hand afterwards stays. It never moves the focus or the page's own scroll, and a track the sidebar
  // does not list (Show filters) is left alone: no filter flips.
  let revealing = null;   // the track a route opened whose row is still to be revealed (its data may not be read yet)
  /** The folds above a track's sidebar row: {rows: the track ids above it (VT.S.tree), heads: the box section keys it
   *  sits under (VT.S.boxFold)}; null when the sidebar does not list it; undefined while what it lists is not read. */
  function foldsAbove(id) {
    if (!VT.doc || (VT.boxes && !VT.boxes.answered())) return undefined;
    if (VT.boxes && VT.boxes.active()) return VT.boxes.foldsAbove(id);
    // the tree of notes, as trackRows draws it (VT.treeOf's parent rule)
    const list = VT.B.viewsOf(VT.doc), tree = VT.treeOf(list, VT.ACTIVE);
    const byId = new Map(list.map((t) => [t.id, t]));
    const up = (t) => { const p = t.tree && t.tree.parent && byId.get(t.tree.parent); return p && p !== t ? p : null; };
    const t = byId.get(id);
    if (!t || !(up(t) ? tree.kids(up(t)) : tree.roots).includes(t)) return null;
    const rows = [];
    for (let p = up(t), seen = new Set([t.id]); p && !seen.has(p.id); p = up(p)) { seen.add(p.id); rows.push(p.id); }
    return { rows, heads: [] };
  }
  VT.sideReveal = {
    /** app.js, on every route: a track that was not the open one is to be revealed; any other page drops it. */
    open(previous, next) {
      if (!next || next.name !== 'track' || !next.id) revealing = null;
      else if (!previous || previous.name !== 'track' || previous.id !== next.id) revealing = next.id;
    },
    /** Whether a fold must open first: then the page is drawn again, never kept as it is (app.js's kept box switch). */
    blocked() {
      const f = revealing ? foldsAbove(revealing) : null;
      return !!f && (f.rows.some((id) => VT.treeClosed(id)) || f.heads.some((k) => !!(VT.S.boxFold || {})[k]));
    },
    /** Before the sidebar is drawn: opens the folds above the row. True when this draw lists it, so show() follows. */
    prepare() {
      if (!revealing) return false;
      const f = foldsAbove(revealing);
      if (f === undefined) return false;                    // not read yet: a later draw reveals it
      if (f === null) { revealing = null; return false; }   // not listed: nothing opens, nothing scrolls
      let changed = false;
      for (const id of f.rows) if (VT.treeClosed(id)) { VT.treeFold(id, false); changed = true; }
      if (f.heads.some((k) => (VT.S.boxFold || {})[k])) {
        VT.S.boxFold = Object.assign({}, VT.S.boxFold);
        for (const k of f.heads) delete VT.S.boxFold[k];
        changed = true;
      }
      if (changed) VT.save();
      return true;
    },
    /** After the sidebar is drawn: scrolls its own list (never the page, never scrollIntoView) to the row, once. */
    show() {
      const id = revealing;
      revealing = null;
      const list = document.querySelector('#vt-home > aside.side .side-list');
      const row = id && list ? list.querySelector(`[data-testid="vt-side-track"][data-track-id="${CSS.escape(id)}"]`) : null;
      if (!row) return;
      const l = list.getBoundingClientRect(), r = row.getBoundingClientRect();
      if (r.top >= l.top - 0.5 && r.bottom <= l.bottom + 0.5) return;                      // in view: nothing moves
      if (r.bottom <= l.top || r.top >= l.bottom) list.scrollTop += Math.round((r.top + r.bottom - l.top - l.bottom) / 2);
      else if (r.top < l.top) list.scrollTop -= Math.ceil(l.top - r.top);                  // partly in view: the nearest edge
      else list.scrollTop += Math.ceil(r.bottom - l.bottom);
    },
  };
  // a scroll or a press in the list by hand, before the data a reveal waits for was read, wins over that reveal
  for (const type of ['wheel', 'pointerdown']) {
    document.addEventListener(type, (ev) => {
      if (revealing && ev.target && ev.target.closest && ev.target.closest('#vt-home > aside.side .side-list')) revealing = null;
    }, { capture: true, passive: true });
  }

  // ------------------------------------------------------------------ resize (drag the right edge, like Claude)
  // Document-level listeners: the poll re-renders the sidebar every 10 s, so a drag never depends on the handle element
  // it started on; the width lives on #vt-home (--side-w), which re-renders keep.
  let drag = null;
  const handleOf = (ev) => ev.target && ev.target.closest && ev.target.closest('[data-testid="vt-side-resize"]');
  function setWidth(w, persist) {
    VT.S.sideW = VT.clampSide(w);
    VT.applySideWidth();
    const handle = document.querySelector('[data-testid="vt-side-resize"]');
    if (handle) handle.setAttribute('aria-valuenow', String(VT.S.sideW));
    if (persist) VT.save();
  }
  document.addEventListener('pointerdown', (ev) => {
    if (ev.button !== 0 || !handleOf(ev)) return;
    const side = document.querySelector('[data-testid="vt-home-sidebar"]');
    drag = { x: ev.clientX, w: side ? side.getBoundingClientRect().width : VT.SIDE.def };
    document.documentElement.classList.add('vt-resizing');
    ev.preventDefault();
  });
  document.addEventListener('pointermove', (ev) => { if (drag) setWidth(drag.w + ev.clientX - drag.x, false); });
  const end = () => {
    if (!drag) return;
    drag = null;
    document.documentElement.classList.remove('vt-resizing');
    VT.save();
  };
  document.addEventListener('pointerup', end);
  document.addEventListener('pointercancel', end);
  document.addEventListener('dblclick', (ev) => {
    if (!handleOf(ev)) return;
    VT.S.sideW = null;
    VT.applySideWidth();
    VT.save();
    ev.preventDefault();
  });
  document.addEventListener('keydown', (ev) => {
    if (!handleOf(ev) || (ev.key !== 'ArrowLeft' && ev.key !== 'ArrowRight')) return;
    setWidth((VT.S.sideW || VT.SIDE.def) + (ev.key === 'ArrowRight' ? 16 : -16), true);
    ev.preventDefault();
    ev.stopImmediatePropagation();
  });
})();
