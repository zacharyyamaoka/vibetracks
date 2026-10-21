/* Vibe Tracks home · sidebar (B2): always on, in Claude Code's visual language (Zach, Oct 9: "I don't want to
   relearn a new sidebar"): Claude's row height, type, hover and selected fills, muted group headers with the caret
   on hover, the same status dots (amber waits on you, grey blinking works, blue is new since you looked, a hollow
   ring is idle, a warning glyph is an error) and the account button bottom-left.
   NOT Claude's grouping key: Claude groups chats by the repo folder they started in; this groups TRACKS by project,
   a project being a name plus 1..N folders (the Codex model, Zach Oct 6), so each header says how many folders.
   Collapse a project by clicking its header; the arrow beside it opens the project page.
   r3 (Zach, Oct 9: "Other sessions should not be collapsed … like in claude"): a session no track's rule matches is
   its own row, a dot and its title like Claude's, under its project after the tracks (quieter: agents are detail),
   or under "Other" when no project lists its folder. No account chip anywhere.
   Notion rows (Zach, Oct 16: "on hover the chevron shows as a button … instead of an icon we show the status thing";
   Sources/Images/Pasted image 20261016112636.png): a tree row leads with its status dot, and on hover or focus that same
   slot shows the chevron that folds it; the title opens, the chevron folds, never the other way round; `···` on the right
   holds the row's actions. Every row can be unfolded, like a Notion page (a track with nothing below says so). Three
   project models over the same document, switched live by a temporary drop-down (VT.SIDE_VARIANTS): v1 every row is a
   track (a project is a top-level row), v2 projects are quiet section headers, v3 is v1 plus a "Needs you" shelf. */
(function () {
  'use strict';
  const VT = window.VT;
  const esc = VT.esc;

  // ------------------------------------------------------------------ the three project models (Oct 16 prototype)
  // WHY a temporary switch on the page and not a URL flag Zach edits (his rule: a variant under review switches live in
  // the app, bottom-right, and remembers the choice). ?sidebar=v2 also selects one, for checks that open a URL.
  VT.SIDE_VARIANTS = { v1: 'Every row is a track', v2: 'Projects are sections', v3: 'V1 + a Needs-you shelf' };
  const VARIANT_KEY = 'vt-home-sidebar-variant';
  function readVariant() {
    let v = null;
    try {
      const asked = new URLSearchParams(location.search).get('sidebar');
      if (asked && VT.SIDE_VARIANTS[asked]) { v = asked; localStorage.setItem(VARIANT_KEY, v); }
      else v = localStorage.getItem(VARIANT_KEY);
    } catch (e) { v = null; }
    return VT.SIDE_VARIANTS[v] ? v : 'v1';
  }
  VT.sideVariant = readVariant();
  VT.setSideVariant = (v) => {
    if (!VT.SIDE_VARIANTS[v]) return;
    VT.sideVariant = v;
    try { localStorage.setItem(VARIANT_KEY, v); } catch (e) { /* private window: this page load only */ }
    VT.pop = null;
    VT.render();
  };

  function row(o) {
    const cls = ['srow', o.cls || '', o.sel ? 'sel' : ''].join(' ').trim();
    const attrs = `class="${cls}"${o.testid ? ` data-testid="${o.testid}"` : ''}${o.extra || ''}${o.title ? ` title="${esc(o.title)}"` : ''}`;
    const inner = `${o.lead}<span class="t">${o.text}</span>${o.meta ? `<span class="meta">${o.meta}</span>` : ''}`;
    return o.href ? `<a ${attrs} href="${esc(o.href)}">${inner}</a>` : `<button ${attrs}${o.act ? ` data-act="${o.act}"` : ''}${o.id ? ` data-id="${esc(o.id)}"` : ''}>${inner}</button>`;
  }
  const lead = (k) => `<span class="sd lead">${VT.ui.icon({ name: k })}</span>`;

  /** Where a session row goes: the first link its adapter gave (open[], where the bundle grants open_links), like
   *  Claude's sidebar opens a chat; without one, the project page that lists it. The page names no agent. */
  const firstLink = (s) => (VT.B && VT.B.can('open_links') ? (Array.isArray(s.open) ? s.open : []).find((o) => o && o.href) : null);
  function sessionHref(s, p) {
    const o = firstLink(s);
    return (o && o.href) || (p ? `#/project/${encodeURIComponent(p.id)}` : '#/');
  }
  /** `depth` steps the rows in under a project row (v1, v3); 0 or left out: flush, as under a header. */
  function sessionRows(list, p, cls, depth) {
    const rank = { needs_you: 0, error: 1, working: 2 };
    const ind = depth ? ` style="--depth:${depth}"` : '';
    if (depth) cls = `${cls} sind`;
    const at = (s) => Math.max(s.last_action ? Date.parse(s.last_action.ts) : 0, s.remote && s.remote.last_event_ts ? Date.parse(s.remote.last_event_ts) : 0);
    return list.slice().sort((a, b) => (rank[a.state.word] ?? 3) - (rank[b.state.word] ?? 3) || at(b) - at(a)).map((s) => {
      const title = s.title || s.branch || String(s.id).slice(String(s.id).indexOf(':') + 1).slice(0, 8);
      const host = s.remote ? `<span class="host" title="on ${esc(s.remote.host)}, as of ${esc(VT.ago(s.remote.as_of))}">${esc(s.remote.host)}</span>` : '';
      const where = s.remote ? `on ${s.remote.host} · as of ${VT.ago(s.remote.as_of)}` : (s.live ? `live · ${s.status || 'unknown status'}` : 'ended');
      const web = /^https?:/i.test((firstLink(s) || {}).href || '');
      return row({ href: sessionHref(s, p), cls, testid: 'vt-side-session', extra: `${ind} data-session-id="${esc(s.id)}"${web ? ' target="_blank" rel="noopener"' : ''}`,
        title: `${title} · ${VT.WORD[s.state.word] || s.state.word} · ${where} · no track rule matches${s.cwd ? ' · ' + s.cwd : ''}`,
        lead: VT.ui.statusDot({ kind: VT.sessionDot(s) }), text: esc(title), meta: host });
    }).join('');
  }

  // ------------------------------------------------------------------ nested tracks (docs/peps/0005, VT-024)
  // A track's `tree` (compose.nest) names its checked parent; a refused one (unknown id, a cycle) is null there, so
  // it is simply a root here. Shared by the sidebar, views.js and track.js.
  /** The tree over a project's flat track list: roots, each track's kids, its whole subtree. A track is shown when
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
  /** The dot a tree row wears: always the track's OWN derived state. Only a group (a parent with nothing of its own,
   *  so no state to show) wears its subtree's worst dot, on its folder glyph. */
  // WHY (docs/peps/0005, "Nested tracks"): a dot is derived, never claimed, and the acceptance contract (home_b2.py)
  // holds every dot to its own track's state; a worse state below rides on a separate pip (VT.treeRoll).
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
  /** The leading slot: the status dot (plus the roll-up pip when a sub-track is worse), or for a group (a parent with
   *  nothing of its own) the folder glyph wearing its subtree's dot as a badge, so a group's title lines up with every
   *  other row's (Storybook's folder rows). `tree` is optional: without it a parent's project tree is built on demand. */
  VT.treeLead = (t, dot, tree) => {
    if (t.tree && t.tree.group) {
      return `<span class="sd tgroup" data-dot="${dot}" data-testid="vt-tree-folder" title="A group: no KPIs or work of its own">${VT.ui.icon({ name: 'folder' })}<span class="badge">${VT.ui.statusDot({ kind: dot })}</span></span>`;
    }
    return VT.withPip(VT.ui.statusDot({ kind: dot }), VT.treeRoll(t, tree));
  };

  // ------------------------------------------------------------------ Notion's row (Zach, Oct 16)
  /** Whether a tree row is unfolded. A parent starts open and remembers being folded (props.folded: VT.S.tree, by track
   *  id; props.collapsed: VT.S.side, by project id); a row with nothing below starts folded and remembers being opened
   *  (props.opened: VT.S.leaf), the way every Notion page can be unfolded. */
  VT.nodeOpen = (kind, id, kids, ui) => (kind === 'project' ? !ui.collapsed[id] : kids ? !ui.folded[id] : !!ui.opened[id]);
  VT.setNodeOpen = (kind, id, kids, open) => {
    if (kind === 'project') { if (open) delete VT.S.side[id]; else VT.S.side[id] = true; }
    else if (kids) VT.treeFold(id, !open);
    else { const s = VT.S.leaf || (VT.S.leaf = {}); if (open) s[id] = true; else delete s[id]; }
  };
  const viewerFolds = () => ({ collapsed: VT.S.side || {}, folded: VT.S.tree || {}, opened: VT.S.leaf || {} });

  /** The leading slot: the row's status dot; on hover or keyboard focus the SAME slot (same x, same y) shows the chevron
   *  that folds or unfolds the row. The chevron is its own target and never follows the row's link. `fold` null: the row
   *  cannot fold right now (it is being renamed). */
  // WHY one slot and not a caret after the name (Zach, Oct 16: on the project page "it became hard to click to open vs
  // click to fold/unfold. I think Notion has the solution here: on hover the chevron shows as a button"): the fold
  // target is always at the row's left edge, and the title is always the open target.
  function leadSlot(lead, fold) {
    if (!fold) return `<span class="lead-slot">${lead}</span>`;
    const what = fold.kids ? `${fold.kids} ${fold.noun}${fold.kids === 1 ? '' : 's'}` : fold.name;
    const label = `${fold.open ? 'Fold' : 'Unfold'} ${what}`;
    return `<span class="lead-slot">${lead}<span class="lchev${fold.open ? ' open' : ''}" role="button" tabindex="-1" data-act="treefold" data-kind="${fold.kind}"`
      + ` data-id="${esc(fold.id)}" data-kids="${fold.kids}" data-testid="vt-tree-toggle" aria-label="${esc(label)}" title="${esc(label)} (← →)">${VT.ui.icon({ name: 'caret' })}</span></span>`;
  }
  /** `···`: the row's actions, shown on hover (Notion's). Only what works today is in it (rowMenu). */
  const more = (kind, id, name) => `<span class="more" role="button" tabindex="-1" data-pop data-act="rowmenu" data-kind="${kind}" data-id="${esc(id)}"`
    + ` data-node="${esc(kind + ':' + id)}" data-testid="vt-side-more" aria-haspopup="menu" aria-label="${esc('More for ' + name)}" title="Rename, open, copy its path">${VT.ui.icon({ name: 'dots' })}</span>`;
  /** What an unfolded row with nothing below says (Notion's "No pages inside"), one step in. */
  const emptyLine = (text, depth) => `<div class="srow empty sub" role="none" style="--depth:${depth}" data-testid="vt-side-nothing"><span class="lead-slot"></span><span class="t">${esc(text)}</span></div>`;

  function trackRow(t, r, depth, nkids, open, tree, doc, ui) {
    const off = ui.off || 0;    // levels above the track tree: 1 under a project row (v1, v3), 0 under a header (v2)
    const own = tree.kept(t);
    const dot = VT.treeDot(t, tree);
    const roll = nkids && t.rollup ? t.rollup : null;
    // WHY the counts roll up only while folded: open, each sub-track shows its own right below; the dot always rolls up
    const folded = !!roll && !open;
    const members = [t].concat(folded ? tree.all(t) : []);
    const n = VT.liveCount(t);
    const ages = members.filter((x) => x.state.word === 'needs_you').map((x) => VT.needAge(x, doc)).filter((x) => x != null);
    const age = dot === 'awaiting' && ages.length ? VT.ui.ageBadge({ seconds: Math.max(...ages) }) : '';
    const up = t.tree && t.tree.parent ? `track:${t.tree.parent}` : off ? `project:${ui.pid}` : '';
    const tree_ = ` role="treeitem" aria-level="${depth + off + 1}" aria-expanded="${open ? 'true' : 'false'}" style="--depth:${depth + off}"`
      + ` data-depth="${depth}" data-node="${esc('track:' + t.id)}" data-up="${esc(up)}" data-kids="${nkids}"`
      + ` data-parent="${esc((t.tree && t.tree.parent) || '')}" data-own-dot="${VT.trackDot(t, tree.seenAt)}"`
      + `${roll ? ` data-rollup="${esc(roll.word)}"` : ''}${t.tree && t.tree.group ? ' data-group="1"' : ''}`;
    if (VT.isRenaming('track', t.id, 'side')) {
      return `<div class="srow tnode nrow sel editing" data-testid="vt-side-track" data-track-id="${esc(t.id)}" data-dot="${dot}"${tree_}>${leadSlot(VT.treeLead(t, dot, tree), null)}${VT.rnInput()}</div>`;
    }
    const sel = r.name === 'track' && r.id === t.id;
    const title = (nkids ? `${VT.WORD[(roll || {}).word] || VT.WORD[t.state.word]} across ${VT.treeWhy(t, tree)} · own state ${VT.dotTitle(t)}` : VT.dotTitle(t))
      + (n ? ` · ${n} live session${n === 1 ? '' : 's'}${folded ? ' in this subtree' : ''}` : '') + ' · double-click to rename';
    const fold = { kind: 'track', id: t.id, kids: nkids, open, noun: 'sub-track', name: t.title };
    // WHY the full title on the text itself (truthful rendering): the row ellipsizes a long title, the text keeps it
    return `<a class="srow tnode nrow${sel ? ' sel' : ''}${own ? '' : ' muted'}${ui.menu === 'track:' + t.id ? ' menu-open' : ''}" data-testid="vt-side-track" href="#/track/${encodeURIComponent(t.id)}" data-track-id="${esc(t.id)}" data-dot="${dot}" data-rename="track:${encodeURIComponent(t.id)}:side"${tree_} title="${esc(title)}">`
      + `${leadSlot(VT.treeLead(t, dot, tree), fold)}<span class="t" title="${esc(t.title)}">${esc(t.title)}</span>`
      + `<span class="meta">${age}${n ? `<span class="n" title="${n} live session${n === 1 ? '' : 's'}${folded ? ' across this track and its sub-tracks' : ''}">${n}</span>` : ''}</span>${more('track', t.id, t.title)}</a>`;
  }

  /** A project's track rows, depth-first; an unfolded row with nothing below says so. `ui.off` and `ui.pid` place them. */
  function trackRows(p, r, ui, tree) {
    let h = '';
    const walk = (t, depth) => {
      const kids = tree.kids(t);
      const open = VT.nodeOpen('track', t.id, kids.length, ui);
      h += trackRow(t, r, depth, kids.length, open, tree, ui.doc, ui);
      if (open && kids.length) kids.forEach((k) => walk(k, depth + 1));
      else if (open) h += emptyLine('No sub-tracks', depth + ui.off + 1);
    };
    tree.roots.forEach((t) => walk(t, 0));
    return h;
  }

  /** v2 · a project is a quiet section header (Notion's "Teamspaces" / "Private"): a muted label that folds its tracks
   *  on click, its chevron after the name on hover, `···` for the rest; no dot and no roll-up (Zach, Oct 16: "a project
   *  though more generally is just a grouping of tracks … that doesn't roll up itself per se"). */
  function projectSection(p, r, ui) {
    const closed = !!ui.collapsed[p.id];
    const roots = p.roots || [];
    const live = p.sessions_live || 0;
    // WHY the folder count moved into the tooltip (Zach, Oct 16: "it says 3 folders but I don't see any folders? …
    // confusing"): a project's folders only say where its sessions are found; that is hover detail.
    const where = roots.length ? `${roots.length} folder${roots.length === 1 ? '' : 's'}: ${roots.map((x) => x.path).join(', ')}` : 'no descriptor';
    // WHY both divs close here: the rename branch once left .sgh-row open, so the project's whole tree was laid out
    // inside the 26 px header row, on top of the rename box (Zach's 2026-10-16 screenshot, Pasted image 20261016074518).
    const head = VT.isRenaming('project', p.id, 'side')
      ? `<div class="sgh-row"><div class="sgh editing" data-testid="vt-side-project" data-project-id="${esc(p.id)}">${VT.rnInput()}</div></div>`
      : `<div class="sgh-row${ui.menu === 'project:' + p.id ? ' menu-open' : ''}"><button class="sgh" data-act="sidefold" data-id="${esc(p.id)}" aria-expanded="${closed ? 'false' : 'true'}" data-testid="vt-side-project" data-project-id="${esc(p.id)}" data-rename="project:${encodeURIComponent(p.id)}:side" title="${esc(`${p.name} · ${where} · click to ${closed ? 'expand' : 'collapse'}, double-click to rename`)}">`
      + `<span class="nm">${esc(p.name)}</span><span class="caret ${closed ? '' : 'open'}">${VT.ui.icon({ name: 'caret' })}</span></button>${more('project', p.id, p.name)}</div>`;
    if (closed) return `<div class="sgroup closed" data-project="${esc(p.id)}">${head}</div>`;
    let h = trackRows(p, r, Object.assign({}, ui, { off: 0, pid: p.id }), VT.treeOf(below(p), VT.ACTIVE, ui.seenAt));
    // WHY role=tree (docs/peps/0005, "Nested tracks": a tree with disclosure, the way Storybook's sidebar does it): the
    // rows carry aria-level and aria-expanded, and ←/→ fold and unfold the focused row (keydown below).
    if (h) h = `<div class="stree" role="tree" aria-label="${esc(p.name)} tracks" data-testid="vt-side-tree">${h}</div>`;
    h += sessionRows(p.sessions_unpinned || [], p, 'loose');
    if (!h) h = `<div class="srow empty"><span class="sd"></span><span class="t">No active tracks · ${live} live</span></div>`;
    return `<div class="sgroup" data-project="${esc(p.id)}">${head}${h}</div>`;
  }

  /** A project's tracks below its own row: a project IS its top-level track (PEP 0008), so its row is that track and
   *  the tree under it is everything else in its subtree. */
  const below = (p) => p.tracks.filter((t) => t !== p.track);
  /** A project's dot in v1: its top-level track's OWN dot, with vt state's roll-up as the pip (never a walk here). */
  function projectRoll(p, seenAt) {
    const t = p.track;
    return { dot: VT.trackDot(t, seenAt), from: t, n: below(p).length, roll: VT.treeRoll(t, null) };
  }

  /** v1 · every row is a track (Zach, Oct 16: "unify … to basically just have a Track … perhaps we call the top level
   *  tracks 'projects'"): a project is a top-level tree row with a track's anatomy, a little heavier. Its title opens the
   *  project page, its chevron folds it. View only: projects stay descriptors in workspace/projects/. */
  function projectRow(p, r, ui) {
    const open = !ui.collapsed[p.id];
    const tree = VT.treeOf(below(p), VT.ACTIVE, ui.seenAt);
    const roll = projectRoll(p, ui.seenAt);
    const kids = tree.roots.length;
    const item = ` role="treeitem" aria-level="1" aria-expanded="${open ? 'true' : 'false'}" style="--depth:0" data-node="${esc('project:' + p.id)}" data-up=""`
      + ` data-kids="${kids}" data-dot="${roll.dot}" data-own-dot="${roll.dot}"${p.track.rollup ? ` data-rollup="${esc(p.track.rollup.word)}"` : ''} data-testid="vt-side-project" data-project-id="${esc(p.id)}" data-track-id="${esc(p.id)}"`;
    const leadDot = VT.withPip(VT.ui.statusDot({ kind: roll.dot }), roll.roll);
    let head;
    if (VT.isRenaming('project', p.id, 'side') || VT.isRenaming('track', p.id, 'side')) {
      head = `<div class="srow tnode nrow prow sel editing"${item}>${leadSlot(leadDot, null)}${VT.rnInput()}</div>`;
    } else {
      const why = `${VT.dotTitle(p.track)}${roll.roll ? ` · ${VT.pipTitle(roll.roll)}` : ''}`;
      const sel = (r.name === 'project' || r.name === 'track') && r.id === p.id;
      // WHY rename as a track: a project is its top-level track, renamed through act/set like any other (rename.js)
      head = `<a class="srow tnode nrow prow${sel ? ' sel' : ''}${ui.menu === 'project:' + p.id ? ' menu-open' : ''}" href="#/project/${encodeURIComponent(p.id)}" data-rename="track:${encodeURIComponent(p.id)}:side"${item}`
        + ` title="${esc(`${p.name} · ${why} · click to open the project page${VT.canRename() ? ', double-click to rename' : ''}`)}">`
        + `${leadSlot(leadDot, { kind: 'project', id: p.id, kids, open, noun: 'track', name: p.name })}`
        + `<span class="t nm" title="${esc(p.name)}">${esc(p.name)}</span>${more('project', p.id, p.name)}</a>`;
    }
    let body = '';
    if (open) {
      body = trackRows(p, r, Object.assign({}, ui, { off: 1, pid: p.id }), tree);
      if (!kids) body += emptyLine('No sub-tracks', 1);
    }
    const loose = open ? sessionRows(p.sessions_unpinned || [], p, 'loose', 1) : '';
    return `<div class="sgroup v1${open ? '' : ' closed'}" data-project="${esc(p.id)}"><div class="stree" role="tree" aria-label="${esc(p.name)}" data-testid="vt-side-tree">${head}${body}</div>${loose}</div>`;
  }

  /** v3 · a Notion-Favorites-style shelf on top: only the tracks whose derived state needs Zach, oldest wait first, so
   *  the first glance answers "what needs me". Each row opens its track; the tree below is v1's. */
  function needsShelf(d, r, ui) {
    const list = VT.B.viewsOf(d).filter((t) => VT.ACTIVE(t) && VT.trackDot(t, ui.seenAt) === 'awaiting')
      .map((t) => ({ t, p: { name: (VT.B.ancestorsIn(d, t.id)[0] || t).title }, age: VT.needAge(t) }));
    list.sort((a, b) => (b.age ?? -1) - (a.age ?? -1));
    const rows = list.map(({ t, p, age }) => row({ href: `#/track/${encodeURIComponent(t.id)}`, sel: r.name === 'track' && r.id === t.id, cls: 'shelf',
      testid: 'vt-side-shelf-row', extra: ` data-shelf-id="${esc(t.id)}"`, title: `${t.title} · ${p.name} · ${VT.dotTitle(t)}`,
      lead: `<span class="lead-slot">${VT.ui.statusDot({ kind: 'awaiting' })}</span>`, text: esc(t.title), meta: VT.ui.ageBadge({ seconds: age }) })).join('');
    return `<nav class="shelf-sec" aria-label="Needs you" data-testid="vt-side-shelf"><div class="slabel">Needs you${list.length ? `<span class="fc">${list.length}</span>` : ''}</div>`
      + `${rows || '<div class="srow empty sub"><span class="lead-slot"></span><span class="t">Nothing needs you</span></div>'}</nav>`;
  }

  /**
   * @typedef {Object} SidebarProps
   * @property {Object|null} doc     state.json (vt-state/1): its tracks, a top-level one being a project; null while it is
   *   read (Home only)
   * @property {{name: string, id?: string|null}} route the open page: its row is selected
   * @property {number|null} [width] the viewer's dragged width, px (VT.S.sideW; null: Claude's 288). The handle reports
   *   it; the host applies it as --side-w on #vt-home (VT.applySideWidth), so a drag never waits for a render
   * @property {Object<string, boolean>} [collapsed] folded project groups by project id, "__other" for Other (VT.S.side)
   * @property {Object<string, boolean>} [folded]    folded tree rows by track id (VT.S.tree)
   * @property {Object<string, boolean>} [opened]    unfolded rows with nothing below, by track id (VT.S.leaf): they say so
   * @property {function(string): (number|null)} [seenAt] when this viewer last opened a track (VT.seenAt when left out)
   * @property {'v1'|'v2'|'v3'} [variant] the project model (VT.SIDE_VARIANTS); v1 when left out or unknown
   * @property {string|null} [menu]  the row whose `···` menu is open, "track:<id>" or "project:<id>" (it keeps its hover look)
   */
  /** Claude Desktop's sidebar, copied: Home, Review with its count and oldest age, each project's tracks as a tree with
   *  their status dots, sessions no track claims, Other, the account button. A row being renamed reads VT.editing
   *  (rename.js), the one piece of page state left inside.
   *  @param {SidebarProps} props */
  VT.ui.sidebar = ({ doc: d = null, route: r = { name: 'home' }, width = null, collapsed = {}, folded = {}, opened = {}, seenAt, variant = 'v1', menu = null } = {}) => {
    const v = VT.SIDE_VARIANTS[variant] ? variant : 'v1';
    const ui = { doc: d, collapsed: collapsed || {}, folded: folded || {}, opened: opened || {}, seenAt, menu, variant: v };
    const w = VT.clampSide(width || VT.SIDE.def);
    // WHY a handle on the edge and not a splitter control (Zach, Oct 9: "I should be able to resize the side bar"):
    // Claude Desktop's own sidebar resizes by dragging its right edge; double-click puts it back.
    let h = `<aside class="side" data-testid="vt-home-sidebar" data-variant="${v}" aria-label="Navigation"><div class="side-resize" data-testid="vt-side-resize" role="separator" aria-orientation="vertical" aria-label="Resize the sidebar" aria-valuemin="${VT.SIDE.min}" aria-valuemax="${VT.SIDE.max}" aria-valuenow="${w}" tabindex="0" title="Drag to resize · double-click to reset"></div><nav class="side-top">`;
    h += row({ href: '#/', sel: r.name === 'home', testid: 'vt-side-home', lead: lead('home'), text: 'Home' });
    if (d) {
      // WHY no count on Review: state.json carries no total across tracks (PEP 0011 §2.6) and the page sums none (P6);
      // each track's own waiting count is on its row.
      h += row({ href: '#/review', sel: r.name === 'review', testid: 'vt-side-review', lead: lead('review'), text: 'Review',
        title: 'Everything waiting on you, track by track' });
    }
    // WHY only with edit: a new track is a note the writer host writes (vt new); the dialog prints that command
    if (VT.B && VT.B.can('edit')) h += row({ act: 'pop', id: 'newproject', testid: 'vt-side-newproject', lead: lead('plus'), text: 'New project' });
    h += '</nav><div class="side-list">';
    if (d) {
      if (v === 'v3') h += needsShelf(d, r, ui);
      for (const p of VT.B.projectsOf(d)) h += v === 'v2' ? projectSection(p, r, ui) : projectRow(p, r, ui);
      const other = typeof d.other_sessions === 'number' ? d.other_sessions : 0;
      if (other) {
        // "Other sessions" (PEP 0011 §2.4, step 9): sessions no track's rules join, a count only, never listed.
        h += `<div class="sgroup" data-group="other"><div class="srow empty" data-testid="vt-side-other" title="sessions no track's rules join: a local count, never listed or exported"><span class="lead-slot"></span><span class="t">Other sessions</span><span class="meta"><span class="fc">${other}</span></span></div></div>`;
      }
    }
    h += '</div>';
    h += `<div class="side-foot"><button class="acct" data-act="pop" data-id="acct" data-testid="vt-home-account" aria-haspopup="menu"><span class="av">Z</span><span class="who">Zach</span>${VT.ui.icon({ name: 'chev', cls: 'chev' })}</button>`
      + `<button class="gear" data-act="pop" data-id="acct" title="Settings" aria-label="Settings">${VT.ui.icon({ name: 'gear' })}</button></div></aside>`;
    return h;
  };

  VT.page('sidebar', {
    render(r) {
      return VT.ui.sidebar({ doc: VT.doc, route: r, width: VT.S.sideW, collapsed: VT.S.side, folded: VT.S.tree || {}, opened: VT.S.leaf || {},
        variant: VT.sideVariant, menu: VT.pop === 'rowmenu' && VT.rowMenu ? VT.rowMenu.key : null });
    },
    overlay(pop) {
      if (pop === 'rowmenu') return rowMenu();
      if (pop === 'acct') return acctMenu();
      if (pop === 'newproject') return newProject();
      if (pop === 'share') return shareDialog();
      return '';
    },
  });

  /** The `···` menu: only actions that work today (rename through the fenced write, the track's Clank dashboard, the
   *  note or descriptor path), nothing else (Zach: hide what is unsupported). Anchored at its button as the page stands:
   *  the overlay is built before a re-render replaces the row, so the 10 s poll keeps it in place. */
  function rowMenu() {
    const m = VT.rowMenu;
    if (!m || !VT.doc) return '';
    const ico = (n) => `<span class="sd">${VT.ui.icon({ name: n })}</span>`;
    const act = (icon, text, attrs) => `<button class="mi" role="menuitem" ${attrs}>${ico(icon)}<span>${text}</span></button>`;
    let items = '';
    // WHY rename only when the bundle grants it, and through act/set: absent, never greyed (docs/VIEWS.md)
    if (m.kind === 'track') {
      const t = VT.findTrack(m.id);
      if (!t) return '';
      if (VT.canRename()) items += act('pencil', 'Rename', 'data-act="rowrename" data-testid="vt-rowmenu-rename"');
      // Sharing (docs/VIEWS.md, "Sharing"): the owner's to see; a share's viewer gets no such item (absent, not greyed)
      if (VT.B && VT.B.owner()) items += act('open', 'Share…', `data-act="share" data-id="${esc(t.id)}" data-testid="vt-rowmenu-share"`);
    } else {
      const p = VT.findProject(m.id);
      if (!p) return '';
      // v2's header folds on click, so the project page is here; in v1 and v3 the row's title opens it
      if (VT.sideVariant === 'v2') items += `<a class="mi" role="menuitem" href="#/project/${encodeURIComponent(p.id)}" data-testid="vt-rowmenu-open">${ico('open')}<span>Open project page</span></a>`;
      if (VT.canRename()) items += act('pencil', 'Rename', 'data-act="rowrename" data-testid="vt-rowmenu-rename"');
    }
    if (!items) items = '<div class="mi faint">Nothing to do here yet</div>';
    const anchor = document.querySelector(`[data-testid="vt-side-more"][data-node="${CSS.escape(m.key)}"]`);
    const b = anchor ? anchor.getBoundingClientRect() : { left: m.left, bottom: m.bottom };
    const w = 220;
    const left = Math.max(8, Math.min(window.innerWidth - w - 8, b.left));
    const top = Math.max(8, Math.min(b.bottom + 4, window.innerHeight - 132));
    return `<div class="menu rowmenu" data-pop data-testid="vt-side-rowmenu" role="menu" aria-label="Actions" style="left:${left}px;top:${top}px;width:${w}px">${items}</div>`;
  }

  function acctMenu() {
    const d = VT.doc, t = VT.S.theme;
    const seg = (k, l) => `<button class="${t === k ? 'on' : ''}" data-act="theme" data-id="${k}" aria-pressed="${t === k}">${l}</button>`;
    return `<div class="menu acctmenu" data-pop data-testid="vt-home-settings" role="menu">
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

  // ------------------------------------------------------------------ New project (a top-level track, PEP 0008)
  // WHY print and not write: a note is written by its space's writer host only (PEP 0011 §5), through `vt new` (lane F);
  // vt serve's writes are records, and a new note is never one of them. The dialog shows the command and copies it.
  const NP = { name: '', folders: [], draft: '' };
  function slug(s) { return s.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 63) || 'project'; }
  /** The spaces this bundle was computed from (state.json inputs), the home space first when it names one. */
  function spaces() {
    const list = [...new Set(((VT.doc && VT.doc.inputs) || []).map((x) => x.space).filter(Boolean))];
    return list.length ? list : ['<space>'];
  }
  function descriptorText() {
    const name = NP.name.trim();
    const space = NP.space || spaces()[0];
    return `vt new ${space} ${slug(name || 'project')} --title ${JSON.stringify(name || 'New project')}\n`;
  }
  function newProject() {
    const name = NP.name.trim();
    const ok = !!name;
    const space = NP.space || spaces()[0];
    return `<div class="dialog-scrim"><div class="dialog" data-pop data-testid="vt-newproject" role="dialog" aria-label="New project">
      <div class="dh"><b>New project</b><button class="btn icon ghost" data-act="pop" data-id="newproject" aria-label="Close">${VT.ui.icon({ name: 'x' })}</button></div>
      <p class="dsub">A project is a top-level track: a note in a space. Its id is the file name and never changes; a rename changes its title only.</p>
      <label class="fl">Name<input data-np="name" value="${esc(NP.name)}" placeholder="What the project is called" autocomplete="off"></label>
      <div class="fl">Space</div>
      <div class="folders">${spaces().map((s) => `<button class="frow${s === space ? ' on' : ''}" data-act="npspace" data-id="${esc(s)}" aria-pressed="${s === space}">${VT.ui.icon({ name: 'folder' })}<span class="ell">${esc(s)}</span></button>`).join('')}</div>
      <div class="fl">Command <span class="faint">· run it on the space's writer machine</span></div>
      <pre class="desc" data-testid="vt-newproject-descriptor">${esc(descriptorText())}</pre>
      <p class="dnote">${ok ? '' : '<span class="warnword">Give it a name.</span> '}Nothing is written from here: the writer host writes notes. Copy the command, or ask an agent to run it (an agent's note is a proposal you accept).</p>
      <div class="dfoot"><button class="btn" data-act="pop" data-id="newproject">Cancel</button><button class="btn primary" data-act="copy" data-what="the vt new command" data-text="${esc(descriptorText())}" ${ok ? '' : 'disabled'}>${VT.ui.icon({ name: 'copy' })}Copy command</button></div>
    </div></div>`;
  }
  document.addEventListener('input', (ev) => {
    const k = ev.target.dataset && ev.target.dataset.np;
    if (!k) return;
    if (k === 'name') NP.name = ev.target.value;
    const pre = document.querySelector('[data-testid="vt-newproject-descriptor"]');
    if (pre) pre.textContent = descriptorText();
  });
  Object.assign(VT.actions, {
    // WHY skip a click with detail > 1: the second click of a double-click (a rename, rename.js) must not fold back.
    sidefold(el, ev) { if (ev && ev.detail > 1) return false; const id = el.dataset.id; VT.S.side[id] = !VT.S.side[id]; },
    // The chevron sits inside the row's link: fold without following it. A Rows-view chevron (views.js) carries no
    // data-kids and folds a parent track, as it always did.
    treefold(el, ev) {
      if (ev) ev.preventDefault();
      if (ev && ev.detail > 1) return false;
      const kind = el.dataset.kind || 'track', id = el.dataset.id, kids = el.dataset.kids == null ? 1 : +el.dataset.kids;
      VT.setNodeOpen(kind, id, kids, !VT.nodeOpen(kind, id, kids, viewerFolds()));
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
    npspace(el) { NP.space = el.dataset.id; },
    /** Opens the Share dialog for a track (its ··· menu, or the track page's Share button). */
    share(el) { VT.shareFor = el.dataset.id; VT.pop = 'share'; },
  });
  // ------------------------------------------------------------------ the tree's keys (WAI-ARIA tree view pattern)
  // ← folds an open row, else moves to its parent; → unfolds a folded row, else moves to its first sub-row; ↑ ↓ move;
  // Enter follows the row's own link (it opens, never folds); the context-menu key (or Shift+F10) opens its `···`.
  // A row is a track or, in v1 and v3, a project: data-node says which ("track:<id>", "project:<id>").
  const NODE = '[data-testid="vt-home-sidebar"] [role="treeitem"][data-node]';
  const sideItem = (node) => document.querySelector(`[data-testid="vt-home-sidebar"] [role="treeitem"][data-node="${CSS.escape(node)}"]`);
  let treeFocus = null;   // the tree row that had focus, put back after a re-render replaced it (the 10 s poll)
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
      const [kind, ...rest] = node.split(':');
      VT.setNodeOpen(kind, rest.join(':'), +item.dataset.kids || 0, !fold);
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
  // An "Open in Clank" in a row menu opens a new tab: close the menu behind it.
  document.addEventListener('click', (ev) => {
    if (VT.pop === 'rowmenu' && ev.target.closest && ev.target.closest('[data-testid="vt-side-rowmenu"] a[target]')) setTimeout(() => { VT.pop = null; VT.render(); }, 0);
  });

  // ------------------------------------------------------------------ the variant switch (temporary, bottom-right)
  // WHY outside #vt-home: the 10 s poll replaces everything inside it, and an open <select> would close under the
  // cursor. Bottom-right, stacked above the Stable/Preview chip, which owns that corner (docs/peps/0004); the two are
  // measured apart (tests/browser/home_sidebar_notion.py).
  if (homeRoot) {
    const box = document.createElement('div');
    box.className = 'vt-variant';
    box.dataset.testid = 'vt-side-variant';
    box.title = 'Temporary: three sidebar prototypes over the same data (Oct 16). Remembered in this browser.';
    box.innerHTML = `<label><span>Sidebar</span><select data-testid="vt-side-variant-select" aria-label="Sidebar prototype">${Object.entries(VT.SIDE_VARIANTS)
      .map(([k, name]) => `<option value="${k}"${k === VT.sideVariant ? ' selected' : ''}>${k.toUpperCase()} · ${esc(name)}</option>`).join('')}</select></label>`;
    box.querySelector('select').addEventListener('change', (ev) => VT.setSideVariant(ev.target.value));
    document.body.appendChild(box);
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
