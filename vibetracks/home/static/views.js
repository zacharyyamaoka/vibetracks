/* Vibe Tracks home · Home (B2): the accepted Linear initiatives table (Oct 6 mock, B1), restyled to Claude's tokens,
   over ONE document (GET doc) in four views: 1 Rows (project -> track, and the track's live sessions when Display
   says so), 2 Table (a flat ledger), 3 Board (state x project swimlanes, round 2's "respects each project"), 4 Cards
   (one card per project). Keys 1-4 and the Display popover switch views (r3: no second switcher in the toolbar);
   the last view, grouping, ordering and columns are remembered per viewer.
   WHY tracks first, agents as detail (Zach, Oct 9: "Agents work on tracks"; "vibe tracks doesn't care about the
   different agent accounts"): a track row carries its agent count; sessions are off by default and never wear an
   account chip; sessions on no track live in the sidebar, not here.
   Every column of every row sits on ONE grid template so they align at every depth (Zach, Oct 6; measured by
   tests/browser/home_b2.py). A track row opens the track page; "Needs you" opens Review filtered to that track. */
(function () {
  'use strict';
  const VT = window.VT;
  const esc = VT.esc;
  const S = VT.S;

  // ------------------------------------------------------------------ cells
  function progressCell(t) {
    const p = t.progress;
    if (p.value == null) return `<span class="unk" title="${esc(p.unknown || '')}">${esc(p.unknown || 'unknown')}</span>`;
    const of = p.of != null ? p.of : null;
    const frac = of ? Math.max(0, Math.min(1, p.value / of)) : null;
    const text = of != null ? `${VT.num(p.value)} / ${VT.num(of)}` : `${VT.num(p.value)}${p.unit ? ' ' + p.unit : ''}`;
    return `<span class="prog" title="${esc((p.label || '') + (p.iteration ? ' · ' + p.iteration : '') + (p.source ? ' · ' + p.source : ''))}">${frac != null ? `<span class="meter"><b style="width:${Math.round(frac * 100)}%"></b></span>` : ''}<span class="num">${esc(text)}</span></span>`;
  }
  function workCell(item, isTrack) {
    const w = item.worked || {}, last = item.last_action;
    const loop = isTrack && item.last_loop_write ? ` · producer write ${VT.ago(item.last_loop_write.ts)}` : isTrack ? ' · no producer write' : '';
    const why = isTrack && item.answer && item.answer.moving && item.answer.moving.why ? ` · ${item.answer.moving.why}` : '';
    const title = `worked ${VT.dur(w.h24_s)} in 24 h, ${VT.dur(w.d7_s)} in 7 d (gaps up to 15 min between agent beats, overlap counted once)${loop}${why}`;
    return `<span class="wk" title="${esc(title)}"><span>${w.h24_s ? 'worked ' + VT.dur(w.h24_s) : w.h24_s === 0 ? 'no work today' : 'worked unknown'}</span><small>${last ? 'last activity ' + VT.ago(last.ts) : 'no activity in 7 d'}</small></span>`;
  }
  const COLS = [['target', 'Target'], ['health', 'Health'], ['prog', 'Progress'], ['state', 'State'], ['agents', 'Agents'], ['work', 'Worked · last action']];
  const WIDTH = { target: '64px', health: '94px', prog: '118px', state: '160px', agents: '122px', work: '144px' };
  /** The agents on a track now, as state.json counts them (sessions.live, .working): the rows are the track file's. */
  function agentsText(live, working) {
    if (live == null) return 'agents unknown';
    if (!live) return 'no agents';
    return `${live} agent${live === 1 ? '' : 's'}${working ? ` · ${working} working` : ''}`;
  }
  function agentsCell(t) {
    const live = t.sessions_live, working = t.sessions_working;
    const title = live ? `${live} live session${live === 1 ? '' : 's'} joined this track (the Agents tab lists them)` : 'no live session joined this track';
    return `<a class="agn${live ? '' : ' none'}" data-testid="vt-home-agents" href="#/track/${encodeURIComponent(t.id)}?tab=agents" title="${esc(title)}">${esc(agentsText(live, working))}</a>`;
  }
  // WHY four templates (r3: at 1280 px the grid overflowed, at 1100 px the page scrolled sideways): as the page's own
  // width shrinks (the window, or a wider sidebar), the lowest-priority columns drop out, Target and Worked first, then
  // Health and Progress, and the remaining tracks keep one template so every column stays aligned. home.css picks the
  // template by a container query on main, not the window, because the sidebar's width is Zach's to drag.
  const DROPS = { mid: ['target', 'work'], narrow: ['target', 'work', 'health', 'prog'] };
  const template = (name, drop) => `${name} ` + COLS.filter(([k]) => S.props[k] && !drop.includes(k)).map(([k]) => WIDTH[k]).join(' ');
  const colStyle = () => `--cols: ${template('minmax(220px,1fr)', [])}; --cols-mid: ${template('minmax(200px,1fr)', DROPS.mid)}; `
    + `--cols-narrow: ${template('minmax(180px,1fr)', DROPS.narrow)}`;
  const cells = (o) => COLS.filter(([k]) => S.props[k]).map(([k]) => `<div class="c-${k}">${o[k] || ''}</div>`).join('');
  function indent(depth) {
    if (!depth) return '';
    let s = `<span class="ind" style="width:calc(var(--ind) * ${depth})">`;
    for (let i = 0; i < depth; i++) s += `<i class="${i === depth - 1 ? 'el' : ''}" style="left:calc(var(--ind) * ${i + 0.5} - 1px)"></i>`;
    return s + '</span>';
  }
  function visible(t) {
    if (S.tabset === 'active') return VT.ACTIVE(t);
    if (S.tabset === 'done') return !VT.ACTIVE(t);
    return true;
  }
  function sorted(list) {
    const out = list.slice();
    const lastTs = (t) => (t.last_action ? Date.parse(t.last_action.ts) : 0);
    if (S.order === 'attention') out.sort((a, b) => VT.RANK[a.state.word] - VT.RANK[b.state.word] || (VT.needAge(b) || 0) - (VT.needAge(a) || 0) || (a.priority || 999) - (b.priority || 999));
    else if (S.order === 'recent') out.sort((a, b) => lastTs(b) - lastTs(a));
    else out.sort((a, b) => a.title.localeCompare(b.title));
    return out;
  }
  /** The sessions under a track row (Display: "Show sessions under tracks", off by default): its file's sessions. */
  function kids(t) {
    if (!S.subs) return [];
    const doc = VT.B.track(t.id).data;
    const recent = (s) => (s.last_action && VT.secondsSince(s.last_action.ts) < 86400) || (s.remote && s.remote.last_event_ts && VT.secondsSince(s.remote.last_event_ts) < 86400);
    return ((doc && doc.sessions) || []).map(VT.B.session).filter((s) => s.live || (s.remote && s.remote.current) || (S.ended && recent(s)));
  }
  function sessionRow(s, depth, trackId) {
    const title = s.title || String(s.id).slice(String(s.id).indexOf(':') + 1).slice(0, 8);
    const join = s.join.by ? `matched by ${s.join.by}: ${s.join.value}` : (s.projects && s.projects.length ? `in this project's folders · no track rule matches` : 'no track rule matches');
    // WHY no account chip: which Claude account runs an agent is agent detail (the track page's Agents tab).
    const remote = s.remote;
    const status = remote ? VT.remoteTitle(s) : s.live ? 'live · ' + (s.status || 'unknown status') + (s.waiting_for ? ' (' + s.waiting_for + ')' : '') : 'ended (no live process)';
    const where = remote ? `<span class="hostchip" title="${esc(VT.remoteTitle(s))}">${esc(remote.host)}</span>` : '';
    const state = remote
      ? `<span class="stw ${s.state.word}" title="${esc(status)}">${VT.WORD[s.state.word] || s.state.word}&nbsp;<small class="asof">· ${esc(VT.asOf(s))}</small></span>`
      : `<span class="stw ${s.state.word}" title="${esc(status)}">${VT.WORD[s.state.word] || s.state.word}${s.live && s.status && s.status !== (VT.WORD[s.state.word] || '').toLowerCase() ? ' · ' + esc(s.status) : ''}</span>`;
    const work = remote
      ? `<span class="wk" title="${esc(status)}"><span>on ${esc(remote.host)}</span><small>${remote.last_event_ts ? 'last event ' + VT.ago(remote.last_event_ts) : 'no event time'}</small></span>`
      : workCell(s, false);
    return `<div class="tr sess${remote ? ' remote' : ''}" data-testid="vt-home-session" data-session-id="${esc(s.id)}" data-track="${esc(trackId || '')}"${remote ? ` data-host="${esc(remote.host)}"` : ''}>
      <div class="nm">${indent(depth)}${VT.ui.statusDot({ kind: VT.sessionDot(s), title: status })}
        <span class="t2" style="flex:1"><span class="t" title="${esc(title + ' · ' + (s.branch || 'no branch') + ' · ' + (s.cwd || '') + ' · ' + (s.account || 'unknown account'))}">${where}${esc(title)}</span><small title="${esc(join)}">${esc(join)}${s.subagent_files ? ' · ' + s.subagent_files + ' subagent file' + (s.subagent_files > 1 ? 's' : '') : ''}</small></span><span class="opens">${VT.openPrimary(s)}</span></div>
      ${cells({ state, work })}</div>`;
  }
  /** A track row; with sub-tracks (nest.n) its chevron folds them (VT.treeFold, shared with the sidebar) and its
   *  why line leads with the subtree's roll-up. */
  function trackRow(t, depth, nest) {
    const ks = kids(t);
    const subs = nest ? nest.n : 0;
    const open = subs ? !VT.treeClosed(t.id) : ks.length && !S.collapsed['t:' + t.id];
    const href = `#/track/${encodeURIComponent(t.id)}`;
    const roll = subs && t.rollup ? t.rollup : null;
    const why = roll ? `${VT.treeWhy(t, nest.tree)} · ${t.tree && t.tree.group ? 'a group' : t.state.why}` : t.state.why;
    const chev = subs ? `<button class="chev ${open ? '' : 'closed'}" data-act="treefold" data-id="${esc(t.id)}" data-testid="vt-tree-toggle" aria-expanded="${open ? 'true' : 'false'}" aria-label="${open ? 'Fold' : 'Unfold'} ${subs} sub-track${subs === 1 ? '' : 's'}">${VT.ui.icon({ name: 'chev' })}</button>`
      : ks.length ? `<button class="chev ${open ? '' : 'closed'}" data-act="fold" data-id="t:${esc(t.id)}" aria-label="Show sessions">${VT.ui.icon({ name: 'chev' })}</button>` : '<span class="chev-sp"></span>';
    const muted = !VT.ACTIVE(t) || (nest && !nest.kept);
    let h = `<div class="tr ${muted ? 'muted' : ''}" id="row-${esc(t.id)}" data-testid="vt-home-track" data-track-id="${esc(t.id)}" data-state="${esc(t.state.word)}"${roll ? ` data-rollup="${esc(roll.word)}" data-dot="${VT.treeDot(t, nest.tree)}"` : ''} data-depth="${depth}" data-act="track" data-id="${esc(t.id)}">
      <div class="nm">${indent(depth)}${chev}
        <span class="t2"><span class="tl"><a class="t" href="${href}" title="Open the ${esc(t.title)} track page">${esc(t.title)}</a>${t.tree && t.tree.group ? `<span class="tfold" data-testid="vt-tree-folder" title="A group: no KPIs or work of its own">${VT.ui.icon({ name: 'folder' })}</span>` : ''}${VT.hostChips(t)}</span><small title="${esc(why)}">${esc(why)}</small></span></div>
      ${cells({ target: t.target ? `<span class="num" title="from the note's vibe-target">${esc(VT.fmtDate(t.target))}</span>` : '<span class="faint" title="no target written in the note">—</span>',
        health: VT.ui.health({ color: t.health.color }), prog: progressCell(t), state: roll ? VT.withPip(VT.ui.stateWord(VT.stateProps(t)), VT.treeRoll(t, nest.tree)) : VT.ui.stateWord(VT.stateProps(t)), agents: agentsCell(t), work: workCell(t, true) })}</div>`;
    if (open) for (const s of ks) h += sessionRow(s, depth + 1, t.id);
    return h;
  }
  /** Rows for a flat track list drawn as its tree (docs/peps/0005): siblings in the chosen order, children under their
   *  parent one indent deeper, a folded parent hiding its whole subtree. */
  function nested(list, depth) {
    const tree = VT.treeOf(list, visible);
    const walk = (t, d) => {
      const subs = sorted(tree.kids(t));
      let h = trackRow(t, d, { n: subs.length, tree, kept: tree.kept(t) });
      if (subs.length && !VT.treeClosed(t.id)) for (const k of subs) h += walk(k, d + 1);
      return h;
    };
    return sorted(tree.roots).map((t) => walk(t, depth)).join('');
  }
  /** Board and Cards show top-level tracks only: each wears its subtree's state and a sub-track count. */
  function tops(list) {
    const tree = VT.treeOf(list, visible);
    return tree.roots.map((t) => ({ t, n: tree.all(t).length, tree }));
  }
  /** The Board places every visible track, sub-tracks too, in ITS OWN state's column (home_b2.py's contract: a card sits
   *  in its track's derived state); a parent's worse subtree rides on its card's pip, a sub-track's card names its parent. */
  // WHY not by the subtree's worst state: that put a parent in a column its own state is not in, and left sub-tracks off the board.
  function everyTrack(list) {
    const tree = VT.treeOf(list, visible);
    return list.filter((t) => tree.kept(t)).map((t) => ({ t, n: tree.all(t).length, tree }));
  }
  const parentChip = (x) => {
    const parent = x.t.tree && x.t.tree.parent ? VT.findTrack(x.t.tree.parent) : null;
    return parent ? `<span class="subn" data-testid="vt-parent-chip" title="a sub-track of ${esc(parent.title)}">in ${esc(parent.title)}</span>` : '';
  };
  const topWord = (x) => (x.n && x.t.rollup ? x.t.rollup.word : x.t.state.word);
  const subChip = (x) => (x.n ? `<span class="subn" data-testid="vt-subtrack-chip" title="${esc(VT.treeWhy(x.t, x.tree))}">${x.n} sub-track${x.n === 1 ? '' : 's'}</span>` : '');
  /** A project's row heading its lane or card: the top-level track's OWN state and its roll-up (vt state's), never a
   *  tally made here (P6: the browser computes no state word or count; PEP 0011 §2.6: no totals across tracks). */
  const projectState = (p) => {
    const t = p.track;
    return t ? VT.withPip(VT.ui.stateWord(Object.assign(VT.stateProps(t), { plain: true })), VT.treeRoll(t, null)) : '';
  };
  function tree() {
    let h = `<div class="tree" data-testid="vt-home-tree" style="${colStyle()}"><div class="thead"><div>Name</div>${COLS.filter(([k]) => S.props[k]).map(([k, l]) => `<div class="c-${k}">${l}</div>`).join('')}</div>`;
    const all = VT.tracks().filter(visible);
    // WHY "Project" is the tree itself (PEP 0008: a project is a top-level track): its row is the top-level track's own
    // row, with vt state's roll-up on its dot, and its tracks nest under it. The old project row summed its tracks.
    if (S.view === 'table' || S.group === 'none' || S.group === 'project') {
      h += nested(VT.tracks(), 0);
    } else if (S.group === 'health' || S.group === 'state') {
      const key = S.group;
      const groups = key === 'health' ? ['red', 'yellow', 'green', 'none'] : Object.keys(VT.RANK);
      for (const g of groups) {
        const list = all.filter((t) => (key === 'health' ? t.health.color : t.state.word) === g);
        if (!list.length) continue;
        h += `<div class="tr proj" style="cursor:default"><div class="nm">${key === 'health' ? VT.ui.health({ color: g }) : `<span class="stw ${g}">${VT.WORD[g]}</span>`}<span class="faint">${list.length}</span></div>${cells({})}</div>` + sorted(list).map((t) => trackRow(t, 1)).join('');
      }
    }
    if (!all.length) h += `<div class="tr" style="cursor:default"><div class="nm faint">No ${S.tabset === 'done' ? 'done or archived' : ''} tracks.</div></div>`;
    return h + '</div>';
  }

  // ------------------------------------------------------------------ board: state x project swimlanes
  function card(x) {
    const t = x.t, p = t.progress, n = VT.liveCount(t);
    const dot = VT.treeDot(t, x.tree);
    const prog = p.value != null ? `<span class="num">${esc(p.of != null ? `${VT.num(p.value)} / ${VT.num(p.of)}` : `${VT.num(p.value)}${p.unit ? ' ' + p.unit : ''}`)}</span>` : `<span class="unk">${esc(p.unknown || 'unknown')}</span>`;
    return `<a class="card" href="#/track/${encodeURIComponent(t.id)}" data-testid="vt-home-card" data-track-id="${esc(t.id)}" data-state="${esc(t.state.word)}"${x.n ? ` data-rollup="${esc(topWord(x))}"` : ''} data-dot="${dot}" title="${esc(x.n ? VT.treeWhy(t, x.tree) + ' · ' + t.state.why : t.state.why)}">
      <div class="ct">${VT.treeLead(t, dot, x.tree)}<span class="ell">${esc(t.title)}</span></div>
      <div class="cw">${esc(t.state.why)}</div>
      <div class="cm"><span class="prog">${prog}</span><span class="cmr">${subChip(x)}${parentChip(x)}${t.state.word === 'needs_you' ? VT.ui.ageBadge({ seconds: VT.needAge(t) }) : ''}${n ? `<span class="n" title="${n} live session${n === 1 ? '' : 's'}">${VT.ui.icon({ name: 'terminal' })}${n}</span>` : ''}</span></div></a>`;
  }
  const pico = (p, sm) => `<span class="pico${sm ? ' sm' : ''}" style="background:var(--ink-3)">${esc((p.name || '?')[0].toUpperCase())}</span>`;
  function board() {
    const cols = ['needs_you', 'error', 'stale', 'working', 'idle', 'paused'].concat(S.tabset === 'active' ? [] : ['done', 'archived']);
    const all = VT.B.projects();
    const projects = all.filter((p) => p.tracks.some(visible));
    let h = `<div class="board" data-testid="vt-home-board" style="--bcols:${cols.length}"><div class="bh corner"></div>`;
    const top = all.flatMap((p) => everyTrack(p.tracks));
    for (const c of cols) {
      const count = top.filter((x) => x.t.state.word === c).length;
      h += `<div class="bh" data-col="${c}"><span class="stw ${c}">${VT.ui.statusDot({ kind: c === 'needs_you' ? 'awaiting' : c === 'error' ? 'error' : c === 'working' ? 'running' : c === 'done' || c === 'archived' ? 'done' : 'idle' })}${VT.WORD[c]}</span><span class="faint">${count}</span></div>`;
    }
    for (const p of projects) {
      const live = p.sessions_live;
      h += `<div class="lane" data-testid="vt-home-lane" data-project-id="${esc(p.id)}"><a href="#/project/${encodeURIComponent(p.id)}" class="lname">${pico(p, true)}<span class="ell">${esc(p.name)}</span></a><small>${live == null ? 'live unknown' : `${live} live`}</small></div>`;
      for (const c of cols) {
        const mine = everyTrack(p.tracks).filter((x) => x.t.state.word === c);
        h += `<div class="cell" data-col="${c}">${sorted(mine.map((x) => x.t)).map((t) => card(mine.find((x) => x.t === t))).join('')}</div>`;
      }
    }
    if (!projects.length) h += `<div class="cell empty" style="grid-column:1/-1">No tracks.</div>`;
    return h + '</div>';
  }
  function cardList(p) {
    const top = tops(p.tracks);
    return sorted(top.map((x) => x.t)).map((t) => {
      const x = top.find((y) => y.t === t), dot = VT.treeDot(t, x.tree);
      return `<a class="li" href="#/track/${encodeURIComponent(t.id)}" data-testid="vt-home-card" data-track-id="${esc(t.id)}" data-dot="${dot}"${x.n ? ` data-rollup="${esc(topWord(x))}"` : ''}>${VT.treeLead(t, dot, x.tree)}<span class="ell">${esc(t.title)}${subChip(x)}</span>${VT.ui.health({ color: t.health.color })}<span class="lis">${VT.ui.stateWord(Object.assign(VT.stateProps(t), { plain: true }))}</span></a>`;
    }).join('');
  }
  function cards() {
    return `<div class="pcards" data-testid="vt-home-cards">${VT.B.projects().map((p) => { const list = sorted(p.tracks.filter(visible)); if (!list.length) return '';
      const live = p.sessions_live;
      return `<div class="pcard"><h3>${pico(p)}<a class="ell" href="#/project/${encodeURIComponent(p.id)}">${esc(p.name)}</a><span class="faint num">${esc(VT.fmtDate(p.target))}</span></h3>
        <div class="psub">${live == null ? 'live unknown' : `${live} live`} · ${projectState(p)}</div>
        ${cardList(p)}</div>`; }).join('')}</div>`;
  }
  /** The line under the title: how fresh the bundle is, always (PEP 0011 §6, "Freshness is always shown"), and the
   *  sessions on no track (a local count only, never in an export). No totals across tracks (§2.6). */
  function summary() {
    const parts = [`<span data-testid="vt-home-freshness">${esc(VT.B.freshness())}</span>`];
    const other = VT.doc.other_sessions;
    if (typeof other === 'number' && other) parts.push(`<span data-testid="vt-home-other" title="sessions no track's rules join: counted, never listed">${other} other session${other === 1 ? '' : 's'}</span>`);
    return parts.join(' · ');
  }
  function displayPop() {
    const GROUPS = [['project', 'Project'], ['health', 'Health'], ['state', 'State'], ['none', 'No grouping']];
    const ORDERS = [['attention', 'Needs you first'], ['recent', 'Last action'], ['name', 'Name']];
    const sel = (k, opts) => `<button class="sel" data-act="cycle" data-id="${k}">${opts.find((o) => o[0] === S[k])[1]}${VT.ui.icon({ name: 'chev' })}</button>`;
    const tog = (k, l) => `<div class="row"><span>${l}</span><button class="tog ${S[k] ? 'on' : ''}" data-act="toggle" data-id="${k}" aria-label="${l}" aria-pressed="${S[k] ? 'true' : 'false'}"></button></div>`;
    return `<div class="pop displaypop" data-pop data-testid="vt-home-display">
      <div class="views">${[['rows', 'Rows', 1], ['table', 'Table', 2], ['board', 'Board', 3], ['cards', 'Cards', 4]].map(([k, l, n]) => `<button class="${S.view === k ? 'on' : ''}" data-act="view" data-id="${k}" data-testid="vt-view-${k}">${VT.ui.icon({ name: k })}<span>${l}</span><kbd>${n}</kbd></button>`).join('')}</div>
      <div class="row"><span>${VT.ui.icon({ name: 'rows' })} Grouping</span>${sel('group', GROUPS)}</div>
      <div class="row"><span>${VT.ui.icon({ name: 'display' })} Ordering</span>${sel('order', ORDERS)}</div>
      <hr>${tog('subs', 'Show sessions under tracks')}${tog('ended', 'Include sessions ended in the last 24 h')}
      <hr><div class="lab">Display properties</div>
      <div class="props">${COLS.map(([k, l]) => `<button class="${S.props[k] ? 'on' : ''}" data-act="prop" data-id="${k}">${l}</button>`).join('')}</div></div>`;
  }
  VT.page('home', {
    title: () => 'Tracks',
    render(r) {
      const d = VT.doc, b = VT.B.bundle || {};
      const body = S.view === 'board' ? board() : S.view === 'cards' ? cards() : tree();
      const fresh = VT.fetchedAt ? `<span class="fresh" title="bundle generated ${esc(b.generated_at || 'unknown')}">read ${VT.ago(new Date(VT.fetchedAt).toISOString())}</span>` : '';
      const problems = Array.isArray(d.problems) ? d.problems : [];
      return `<div class="page wide" data-testid="vt-home-page" data-view="${esc(S.view)}"><div class="crumb">Home</div><h1>Tracks</h1><p class="sub">${summary()}</p>
        ${VT.error ? `<div class="banner">Last refresh failed (${esc(VT.error)}); showing the bundle read ${esc(VT.ago(new Date(VT.fetchedAt).toISOString()))}.</div>` : ''}
        <div class="bar">${[['active', 'Active'], ['done', 'Done'], ['all', 'All tracks']].map(([k, l]) => `<button class="pill ${S.tabset === k ? 'on' : ''}" data-act="tabset" data-id="${k}">${l}</button>`).join('')}
          <span class="spacer"></span>${fresh}<button class="btn icon" data-act="refresh" title="Refresh now" aria-label="Refresh">${VT.ui.icon({ name: 'refresh' })}</button><button class="btn ${VT.pop === 'display' ? 'on' : ''}" data-act="pop" data-id="display" data-testid="vt-home-display-button">${VT.ui.icon({ name: 'display' })}Display</button></div>
        ${body}
        <div class="foot" data-testid="vt-home-foot">Computed by vt state from the spaces' files, never from what an agent says; this page only shows it · bundle generated ${esc(b.generated_at || 'unknown')}${b.vt ? ` by vt ${esc(b.vt)}` : ''}${problems.length ? ` · ${problems.length} problem${problems.length > 1 ? 's' : ''}: ${esc(problems.map((p) => (typeof p === 'string' ? p : JSON.stringify(p))).join('; '))}` : ''}</div></div>`;
    },
    popover(pop) { return pop === 'display' ? displayPop() : ''; },
    key(ev) {
      if (/^[1-4]$/.test(ev.key)) { S.view = ['rows', 'table', 'board', 'cards'][+ev.key - 1]; return true; }
      return false;
    },
  });

  Object.assign(VT.actions, {
    track(el, ev) {
      if (ev.target.closest('a,button')) return false;
      VT.go('#/track/' + encodeURIComponent(el.dataset.id)); return false;
    },
    fold(el) { S.collapsed[el.dataset.id] = !S.collapsed[el.dataset.id]; },
    view(el) { S.view = el.dataset.id; },
    cycle(el) {
      const id = el.dataset.id;
      const L = id === 'group' ? ['project', 'health', 'state', 'none'] : ['attention', 'recent', 'name'];
      S[id] = L[(L.indexOf(S[id]) + 1) % L.length];
    },
    toggle(el) { S[el.dataset.id] = !S[el.dataset.id]; },
    prop(el) { S.props[el.dataset.id] = S.props[el.dataset.id] ? 0 : 1; },
    tabset(el) { S.tabset = el.dataset.id; },
  });
})();
