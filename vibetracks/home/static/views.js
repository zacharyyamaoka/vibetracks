/* Vibe Tracks home · Home: the Linear ledger (Oct 6 mock, B1) over state.json, in four views behind Display: 1 Rows
   (the tree of tracks, a top-level track first and its sub-tracks under it, and a track's live sessions when Display
   says so), 2 Table (a flat ledger), 3 Board (state x top-level track swimlanes), 4 Cards (one card per top-level
   track; the first view to cut if P8 wants fewer). Keys 1-4 and the Display popover switch views; the last view,
   grouping, ordering and columns are remembered per viewer. One concept, a track (PEP 0011 §14): a top-level track
   is a track with no parent, never a second kind of thing.
   THE FINAL SET (docs/VIEWS.md, "Home"): every row answers PEP 0010's one question in three parts, each read from the
   bundle and never worked out here (P6): MOVING (the 7-day spin strip: agent time per day from the track file's
   worked_daily, plus its last producer write), IMPROVING (the headline and its 7-day change, or vt state's reason
   there is none, e.g. "no measurement in 7 d"), WAITING (its own waiting count). The decisions strip on top (the Oct 9
   V1 default) lists the tracks waiting on you, each with its own count and its first ask, and opens Review.
   WHY tracks first, agents as detail (Zach, Oct 9: "Agents work on tracks"): a track row carries its agent count;
   sessions are off by default and never wear an account chip.
   Every column of every row sits on ONE grid template so they align at every depth (Zach, Oct 6). A track row opens
   the track page; "Waiting" opens Review filtered to that track. */
(function () {
  'use strict';
  const VT = window.VT;
  const esc = VT.esc;
  const S = VT.S;

  // ------------------------------------------------------------------ the 7-day spin strip (Oct 9 V2's default)
  // WHY a day's bar is full at 8 h (a working day of agent time) and not at the week's busiest day: a scale of its own
  // per row would make a quiet track's 5 minutes look like a busy one's 8 hours; the exact time is on each day's hover.
  const SPIN_FULL_S = 8 * 3600;
  /**
   * @typedef {Object} SpinStripProps
   * @property {{date: string, s: number}[]|null} days the track file's worked_daily: agent seconds per UTC day, oldest
   *   first (vt state's 15-minute gap rule); null while the file is read (drawn as empty days, never as zeros)
   * @property {string|null} [lastWrite] state.json's last_producer_write: a mark over its day when inside the strip
   * @property {boolean} [observed=true] false: vt state could observe nothing for the track (no join rules and no
   *   producer): a dashed rule, never seven empty days
   */
  /** Moving, at a glance: one bar per day for the last 7 days of agent time, and a mark on the day a producer last wrote.
   *  @param {SpinStripProps} props */
  VT.ui.spinStrip = ({ days, lastWrite = null, observed = true } = {}) => {
    const W = 9, G = 3, H = 22, TOP = 5, n = 7;
    const width = n * W + (n - 1) * G;
    if (!observed) return `<svg class="spin none" data-testid="vt-spin" data-state="unobserved" width="${width}" height="${H}" viewBox="0 0 ${width} ${H}" role="img" aria-label="nothing observed for this track"><line x1="0" x2="${width}" y1="${H - 4}" y2="${H - 4}"/></svg>`;
    const list = Array.isArray(days) ? days.slice(-n) : null;
    const writeDay = lastWrite ? String(lastWrite).slice(0, 10) : null;
    let body = '';
    for (let i = 0; i < n; i++) {
      const x = i * (W + G);
      const d = list ? list[i - (n - list.length)] : null;
      if (!d) { body += `<rect class="spin-cell" x="${x}" y="${TOP}" width="${W}" height="${H - TOP}" rx="2"/>`; continue; }
      // WHY a square-root height: agent days run from minutes to hours, and on a straight scale 20 minutes is one pixel
      const frac = Math.sqrt(Math.min(1, (d.s || 0) / SPIN_FULL_S));
      const h = d.s > 0 ? Math.max(2, frac * (H - TOP)) : 1;
      const label = `${d.date}: ${d.s ? VT.dur(d.s) + ' of agent time' : 'no agent time'}${writeDay === d.date ? ' \u00b7 a producer wrote' : ''}`;
      body += `<g data-day="${esc(d.date)}" data-s="${esc(d.s || 0)}"><title>${esc(label)}</title><rect class="spin-cell" x="${x}" y="${TOP}" width="${W}" height="${H - TOP}" rx="2"/>`
        + `<rect class="spin-bar${d.s ? '' : ' zero'}" x="${x}" y="${(H - h).toFixed(1)}" width="${W}" height="${h.toFixed(1)}" rx="1.5"/>`
        + `${writeDay === d.date ? `<path class="spin-write" data-testid="vt-spin-write" d="M${x + W / 2} 0l2.5 2.5-2.5 2.5-2.5-2.5z"/>` : ''}</g>`;
    }
    const label = list ? 'agent time per day, the last 7 days' : 'reading the track file';
    return `<svg class="spin" data-testid="vt-spin" data-state="${list ? 'ready' : 'reading'}" width="${width}" height="${H}" viewBox="0 0 ${width} ${H}" role="img" aria-label="${label}">${body}</svg>`;
  };

  // ------------------------------------------------------------------ cells
  /** Whether a track's summary leaves its session counts out because this bundle is a share that drops them
   *  (include sessions: none, PEP 0011 §4): its fields then read "not in this share", never "unknown". */
  const notShared = (t) => !VT.B.owner() && !(t.summary && t.summary.sessions);
  /** MOVING: the 7-day spin strip (VT.ui.spinStrip) over the track file's worked_daily, and one line of vt state's. A
   *  row with sub-tracks says its subtree's activity (V-11: state.json's rollup worked_s_24h and last_activity). */
  function movingCell(t, sub) {
    const mv = (t.answer && t.answer.moving) || {};
    const f = t.box ? null : VT.B.track(t.id).data;   // a box has no track file (PEP 0024: its own page has its activity)
    const strip = VT.ui.spinStrip({ days: f ? f.worked_daily || [] : null, lastWrite: t.last_producer_write || null, observed: mv.word != null });
    // WHY "agents not ingested" (V-10, contract F): with state.json's inputs [] no agent event was read on this machine,
    // so "no activity in 7 d" would claim a quiet week nobody observed
    const ingested = VT.B.notIngested(t) ? false : VT.B.ingested();
    const subtree = sub && (sub.worked_s_24h !== undefined || sub.last_activity !== undefined);
    const w24 = subtree ? sub.worked_s_24h : mv.worked_s_24h, last = subtree ? sub.last_activity : mv.last_activity;
    let line;
    if (!subtree && mv.word == null) line = '<span class="unk">not observed</span>';
    else if (w24) line = `${esc(VT.dur(w24))} in 24 h`;
    else if (last) line = `${subtree ? 'subtree · ' : `${mv.word === 'moving' ? 'moving' : 'still'} · `}${esc(VT.ago(last))}`;
    else line = ingested === false ? '<span class="unk">agents not ingested</span>' : 'no activity in 7 d';
    const why = subtree ? `this track and its sub-tracks: ${w24 == null ? 'agent time not observed' : VT.dur(w24) + ' of agent time'} in 24 h${last ? `, last activity ${VT.ago(last)}` : ''} (vt state's rollup)` : (mv.why || 'vt state could observe nothing for this track');
    return `<span class="mv" data-testid="vt-home-moving" data-word="${esc(mv.word == null ? 'unknown' : mv.word)}"${subtree ? ' data-subtree="1"' : ''} title="${esc(why)}">${strip}<small>${line}</small></span>`;
  }
  /** IMPROVING: the headline (vt state's) and its 7-day change, coloured by vt state's word; else its reason. The value
   *  is printed as the tiles print it (VT.fmtKpi with the headline's format, V-12), never raw. */
  function improvingCell(t) {
    const im = (t.answer && t.answer.improving) || {}, h = t.headline;
    if (!h) return `<span class="im" data-testid="vt-home-improving" data-word="none"><span class="unk" title="${esc(im.why || '')}">${esc(im.why || 'no headline KPI')}</span></span>`;
    const where = h.track ? VT.findTrack(h.track) : null;
    const kpi = { format: h.format || null };
    const value = h.value == null ? '<span class="unk">not measured</span>' : `<b class="num" title="${esc(String(h.value))}">${esc(VT.fmtKpi(h.value, kpi))}</b>${h.unit && h.format !== 'percent' ? `<span class="faint"> ${esc(h.unit)}</span>` : ''}`;
    const change = im.word && h.delta_7d != null ? `<span class="chg ${esc(im.word)}">${esc(h.delta_7d === 0 ? '±0' : VT.signedKpi(h.delta_7d, kpi))} · 7 d</span>` : `<span class="unk">${esc(im.why || 'no change known')}</span>`;
    const title = `${h.title || h.kpi}${h.track ? ` (read in ${where ? where.title : h.track})` : ''} · ${im.why || ''}`;
    return `<span class="im" data-testid="vt-home-improving" data-word="${esc(im.word || 'none')}" title="${esc(title)}"><span class="imv">${value}</span><small>${change}</small></span>`;
  }
  /** WAITING: vt state's own count for this track, its blocking part and the oldest wait; one click to its Review. A
   *  row with sub-tracks says its subtree's (V-11: state.json's rollup.waiting), one click to Review. */
  function waitingCell(t, sub) {
    if (sub && sub.waiting) {
      const sw = sub.waiting;
      if (!sw.count) return '<span class="faint" data-testid="vt-home-waiting" data-count="0" data-subtree="1" title="nothing waiting on you in this subtree (vt state\'s rollup)">—</span>';
      return `<a class="wt" data-testid="vt-home-waiting" data-count="${esc(sw.count)}" data-subtree="1" href="#/review" title="waiting on you across this track and its sub-tracks (vt state's rollup) · open Review"><span><b>${esc(sw.count)}</b> waiting</span><small>${sw.blocking ? `<span class="warnword">${esc(sw.blocking)} blocking</span> ` : ''}<span class="faint">subtree</span></small></a>`;
    }
    const w = (t.answer && t.answer.waiting) || {};
    if (!w.count) return `<span class="faint" data-testid="vt-home-waiting" data-count="0" title="${esc(w.why || 'nothing waiting on you')}">—</span>`;
    const age = VT.ui.ageBadge({ seconds: VT.secondsSince(w.oldest) });
    return `<a class="wt" data-testid="vt-home-waiting" data-count="${esc(w.count)}" href="#/review?track=${encodeURIComponent(t.id)}" title="${esc((w.why || '') + ' · open Review')}"><span><b>${esc(w.count)}</b> waiting</span><small>${w.blocking ? `<span class="warnword">${esc(w.blocking)} blocking</span> ` : ''}${age}</small></a>`;
  }
  /** The three answers' cells, as a Home row draws them: a track page's Sub-tracks table draws its rows with these
   *  (track.js), so a sub-track reads there exactly as on the Home (PEP 0011 §14: one concept, one way to read it). */
  VT.homeCells = { moving: (t, sub) => movingCell(t, sub), improving: (t) => improvingCell(t), waiting: (t, sub) => waitingCell(t, sub) };
  const COLS = [['moving', 'Moving · 7 d'], ['improving', 'Improving'], ['waiting', 'Waiting'], ['state', 'State'], ['agents', 'Agents'], ['target', 'Due'], ['health', 'Health']];
  const WIDTH = { moving: '118px', improving: '150px', waiting: '112px', state: '150px', agents: '112px', target: '60px', health: '94px' };
  /** The agents on a track now, as state.json counts them (sessions.live, .working): the rows are the track file's. */
  // WHY four words (V-10; polish W-10, K-07): nothing ingested here is "not ingested", a live file past its ttl is "live
  // unknown" (vt state's why in the tooltip), and only a known 0 is "no agents": unknown is never idle and never 0
  function agentsText(t) {
    // PEP 0024: a box's agents are its own agents/ folder's, read by vt serve (status: working)
    if (t.box) return t.box.agents_working ? `${t.box.agents_working} working` : 'none working';
    const live = t.sessions_live, working = t.sessions_working;
    if (live == null && notShared(t)) return 'not in this share';
    if (VT.B.notIngested(t)) return 'not ingested';
    if (live == null) return 'live unknown';
    if (!live) return 'no agents';
    return `${live} agent${live === 1 ? '' : 's'}${working ? ` · ${working} working` : ''}`;
  }
  function agentsCell(t) {
    const live = t.sessions_live;
    const why = (t.summary && t.summary.sessions && t.summary.sessions.why) || null;
    const title = t.box ? "the box's own agents/ folder: its notes that say status: working"
      : live == null && notShared(t) ? 'this share leaves agent sessions out'
      : VT.B.notIngested(t) ? why || `no agent events ingested on ${VT.B.machine()} yet (vt serve or vt tick ingests)`
        : live == null ? VT.B.liveWhy(t)
          : live ? `${live} live session${live === 1 ? '' : 's'} joined this track (the Agents tab lists them)` : 'no live session joined this track';
    return `<a class="agn${live ? '' : ' none'}" data-testid="vt-home-agents" href="#/track/${encodeURIComponent(t.id)}?tab=agents" title="${esc(title)}">${esc(agentsText(t))}</a>`;
  }
  /** A session row's work: its own worked time (the track file's) and last activity. */
  function workCell(item) {
    const w = item.worked || {}, last = item.last_action;
    const title = `worked ${VT.dur(w.h24_s)} in 24 h (gaps up to 15 min between agent beats, overlap counted once)`;
    // a share's session rows that carry no worked time: the share left it out (V-12), never "unknown"
    const none = !VT.B.owner() ? 'not in this share' : 'worked unknown';
    return `<span class="wk" title="${esc(title)}"><span>${w.h24_s ? 'worked ' + VT.dur(w.h24_s) : w.h24_s === 0 ? 'no work today' : none}</span><small>${last ? 'last activity ' + VT.ago(last.ts) : 'no activity in 7 d'}</small></span>`;
  }
  /** The due date, from the destination vt state computed (vibe-target, else the gates' or descendants' due). */
  const dueCell = (t) => (t.target ? `<span class="num" title="the destination's due date">${esc(VT.fmtDate(t.target))}</span>` : '<span class="faint" title="no due date">—</span>');
  // WHY four templates (r3: at 1280 px the grid overflowed, at 1100 px the page scrolled sideways): as the page's own
  // width shrinks (the window, or a wider sidebar), the lowest-priority columns drop out, Due and Health first, then
  // Agents and the spin strip, and the remaining tracks keep one template so every column stays aligned. home.css picks the
  // template by a container query on main, not the window, because the sidebar's width is Zach's to drag.
  const DROPS = { mid: ['target', 'health'], narrow: ['target', 'health', 'agents'], compact: ['target', 'health', 'agents', 'moving'] };
  const template = (name, drop) => `${name} ` + COLS.filter(([k]) => S.props[k] && !drop.includes(k)).map(([k]) => WIDTH[k]).join(' ');
  const colStyle = () => `--cols: ${template('minmax(220px,1fr)', [])}; --cols-mid: ${template('minmax(200px,1fr)', DROPS.mid)}; `
    + `--cols-narrow: ${template('minmax(180px,1fr)', DROPS.narrow)}; --cols-compact: ${template('minmax(160px,1fr)', DROPS.compact)}`;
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
    // a row's word is the one it shows: its subtree's when it has sub-tracks (V-11), else its own
    const word = (t) => { const sub = VT.subtree(t); return sub ? sub.word : t.state.word; };
    if (S.order === 'attention') out.sort((a, b) => (VT.RANK[word(a)] ?? 9) - (VT.RANK[word(b)] ?? 9) || (VT.needAge(b) || 0) - (VT.needAge(a) || 0) || (a.priority || 999) - (b.priority || 999));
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
  function sessionRow(s, depth, trackId, byId) {
    // its own title; an untitled subagent "subagent of <its parent>", never its parent's id (VT.sessionName, round 3)
    const title = VT.sessionName(s, byId);
    const join = s.join.by ? `matched by ${s.join.by}: ${s.join.value}` : 'no track rule matches';
    // WHY no account chip: which Claude account runs an agent is agent detail (the track page's Agents tab).
    const remote = s.remote;
    const status = remote ? VT.remoteTitle(s) : VT.liveTitle(s);
    const where = remote ? `<span class="hostchip" title="${esc(VT.remoteTitle(s))}">${esc(remote.host)}</span>` : '';
    const state = remote
      ? `<span class="stw ${s.state.word}" title="${esc(status)}">${VT.WORD[s.state.word] || s.state.word}&nbsp;<small class="asof">· ${esc(VT.asOf(s))}</small></span>`
      : `<span class="stw ${s.state.word}" title="${esc(status)}">${VT.WORD[s.state.word] || s.state.word}${s.live && s.status && s.status !== (VT.WORD[s.state.word] || '').toLowerCase() ? ' · ' + esc(s.status) : ''}</span>`;
    const work = remote
      ? `<span class="wk" title="${esc(status)}"><span>on ${esc(remote.host)}</span><small>${remote.last_event_ts ? 'last event ' + VT.ago(remote.last_event_ts) : 'no event time'}</small></span>`
      : workCell(s);
    return `<div class="tr sess${remote ? ' remote' : ''}" data-testid="vt-home-session" data-session-id="${esc(s.id)}" data-track="${esc(trackId || '')}"${remote ? ` data-host="${esc(remote.host)}"` : ''}>
      <div class="nm">${indent(depth)}${VT.ui.statusDot({ kind: VT.sessionDot(s), title: status })}
        <span class="t2" style="flex:1"><span class="t" title="${esc(title + ' · ' + (s.branch || 'no branch') + ' · ' + (s.cwd || '') + ' · ' + (s.account || 'unknown account'))}">${where}${esc(title)}</span><small title="${esc(join)}">${esc(join)}${s.subagent_files ? ' · ' + s.subagent_files + ' subagent file' + (s.subagent_files > 1 ? 's' : '') : ''}</small></span><span class="opens">${VT.openPrimary(s)}</span></div>
      ${cells({ state, moving: work })}</div>`;
  }
  /** A track row; with sub-tracks (nest.n) its chevron folds them (VT.treeFold, shared with the sidebar) and its
   *  why line leads with the subtree's roll-up. */
  function trackRow(t, depth, nest) {
    const ks = kids(t);
    const subs = nest ? nest.n : 0;
    const open = subs ? !VT.treeClosed(t.id) : ks.length && !S.collapsed['t:' + t.id];
    const href = `#/track/${encodeURIComponent(t.id)}`;
    const roll = subs && t.rollup ? t.rollup : null;
    // V-11: a row with sub-tracks leads with its subtree (state.json's rollup); its own word is second, on hover
    const sub = subs ? VT.subtree(t) : null;
    const why = roll ? `${VT.treeWhy(t, nest.tree)} · ${t.tree && t.tree.group ? 'a group' : `own state ${VT.WORD[t.state.word] || t.state.word}: ${t.state.why}`}` : t.state.why;
    const chev = subs ? `<button class="chev ${open ? '' : 'closed'}" data-act="treefold" data-id="${esc(t.id)}" data-testid="vt-tree-toggle" aria-expanded="${open ? 'true' : 'false'}" aria-label="${open ? 'Fold' : 'Unfold'} ${subs} sub-track${subs === 1 ? '' : 's'}">${VT.ui.icon({ name: 'chev' })}</button>`
      : ks.length ? `<button class="chev ${open ? '' : 'closed'}" data-act="fold" data-id="t:${esc(t.id)}" aria-label="Show sessions">${VT.ui.icon({ name: 'chev' })}</button>` : '<span class="chev-sp"></span>';
    const muted = !VT.ACTIVE(t) || (nest && !nest.kept);
    let h = `<div class="tr ${muted ? 'muted' : ''}" id="row-${esc(t.id)}" data-testid="vt-home-track" data-track-id="${esc(t.id)}" data-state="${esc(t.state.word)}"${roll ? ` data-rollup="${esc(roll.word)}" data-dot="${VT.treeDot(t, nest.tree)}"` : ''} data-depth="${depth}" data-act="track" data-id="${esc(t.id)}">
      <div class="nm">${indent(depth)}${chev}
        <span class="t2"><span class="tl"><a class="t" href="${href}" title="Open the ${esc(t.title)} track page">${esc(t.title)}</a>${t.tree && t.tree.group ? `<span class="tfold" data-testid="vt-tree-folder" title="A group: no KPIs or work of its own">${VT.ui.icon({ name: 'folder' })}</span>` : ''}${VT.hostChips(t)}</span><small title="${esc(why)}">${esc(why)}</small></span></div>
      ${cells({ moving: movingCell(t, sub), improving: improvingCell(t), waiting: waitingCell(t, sub), target: dueCell(t), health: VT.ui.health({ color: t.health.color }),
        state: sub ? `<span data-testid="vt-home-subtree-state" data-own="${esc(t.state.word)}">${VT.ui.stateWord(VT.subtreeStateProps(t))}</span>`
          : roll ? VT.withPip(VT.ui.stateWord(VT.stateProps(t)), VT.treeRoll(t, nest.tree)) : VT.ui.stateWord(VT.stateProps(t)), agents: agentsCell(t) })}</div>`;
    if (open) {
      const doc = VT.B.track(t.id).data;
      const byId = new Map(((doc && doc.sessions) || []).map(VT.B.session).map((s) => [s.id, s]));
      for (const s of ks) h += sessionRow(s, depth + 1, t.id, byId);
    }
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
  /** The Board places every visible track, sub-tracks too, in ITS OWN state's column (B2's contract: a card sits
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
  /** A top-level track heading its lane or card: its OWN state and its roll-up (vt state's), never a tally made here
   *  (P6: the browser computes no state word or count; PEP 0011 §2.6: no totals across tracks). */
  const topState = (t) => (t ? VT.withPip(VT.ui.stateWord(Object.assign(VT.stateProps(t), { plain: true })), VT.treeRoll(t, null)) : '');
  /** A top-level track and everything under it, in state.json's order: a lane's or a card's tracks. */
  const treeOf = (t) => [t].concat(VT.B.descendants(t.id));
  function tree() {
    let h = `<div class="tree" data-testid="vt-home-tree" style="${colStyle()}"><div class="thead"><div>Name</div>${COLS.filter(([k]) => S.props[k]).map(([k, l]) => `<div class="c-${k}">${l}</div>`).join('')}</div>`;
    // PEP 0024: the boxes first (the tree Vibe Tracks' own file holds), then the tracks of notes
    const list = VT.boxes && VT.boxes.active() ? VT.boxes.homeTracks().concat(VT.tracks()) : VT.tracks();
    const all = list.filter(visible);
    // WHY "Tree" is the tree itself (PEP 0011 §14: one concept, a track): a top-level track's row is a track's row,
    // with vt state's roll-up on its dot, and its sub-tracks nest under it, at any depth.
    if (S.view === 'table' || S.group === 'none' || S.group === 'tree') {
      h += nested(list, 0);
    } else if (S.group === 'health' || S.group === 'state') {
      const key = S.group;
      const groups = key === 'health' ? ['red', 'yellow', 'green', 'none'] : Object.keys(VT.RANK);
      for (const g of groups) {
        const list = all.filter((t) => (key === 'health' ? t.health.color : t.state.word) === g);
        if (!list.length) continue;
        h += `<div class="tr grp" style="cursor:default"><div class="nm">${key === 'health' ? VT.ui.health({ color: g }) : `<span class="stw ${g}">${VT.WORD[g]}</span>`}<span class="faint">${list.length}</span></div>${cells({})}</div>` + sorted(list).map((t) => trackRow(t, 1)).join('');
      }
    }
    if (!all.length) h += `<div class="tr" style="cursor:default"><div class="nm faint">No ${S.tabset === 'done' ? 'done or archived' : ''} tracks.</div></div>`;
    return h + '</div>';
  }

  // ------------------------------------------------------------------ board: state x top-level track swimlanes
  /** A card's live sessions, as vt state counted them (the track's own: a card sits in its own state's column): the
   *  count when there are some, "?" when vt state could not tell (unknown is never 0), nothing for a known 0. */
  function liveBadge(t) {
    const n = VT.liveCount(t);
    if (n == null) {
      if (notShared(t) || VT.B.notIngested(t)) return '';
      return `<span class="n unk" data-testid="vt-card-live" data-live="unknown" title="${esc(VT.B.liveWhy(t) || 'live unknown')}">${VT.ui.icon({ name: 'terminal' })}?</span>`;
    }
    return n ? `<span class="n" data-testid="vt-card-live" data-live="${n}" title="${n} live session${n === 1 ? '' : 's'}">${VT.ui.icon({ name: 'terminal' })}${n}</span>` : '';
  }
  /** "6 live" or "live unknown" for a row that stands for a top-level track's whole subtree (a Board lane, a Cards
   *  header): vt state's rollup.live (VT.subtreeLive), never the top-level track's own count. */
  const laneLive = (t) => { const n = VT.subtreeLive(t); return n == null ? 'live unknown' : `${n} live`; };
  function card(x) {
    const t = x.t, p = t.progress;
    const dot = VT.treeDot(t, x.tree);
    const prog = p.value != null ? `<span class="num">${esc(p.of != null ? `${VT.num(p.value)} / ${VT.num(p.of)}` : `${VT.num(p.value)}${p.unit ? ' ' + p.unit : ''}`)}</span>` : `<span class="unk">${esc(p.unknown || 'unknown')}</span>`;
    return `<a class="card" href="#/track/${encodeURIComponent(t.id)}" data-testid="vt-home-card" data-track-id="${esc(t.id)}" data-state="${esc(t.state.word)}"${x.n ? ` data-rollup="${esc(topWord(x))}"` : ''} data-dot="${dot}" title="${esc(x.n ? VT.treeWhy(t, x.tree) + ' · ' + t.state.why : t.state.why)}">
      <div class="ct">${VT.treeLead(t, dot, x.tree)}<span class="ell">${esc(t.title)}</span></div>
      <div class="cw">${esc(t.state.why)}</div>
      <div class="cm"><span class="prog">${prog}</span><span class="cmr">${subChip(x)}${parentChip(x)}${t.state.word === 'needs_you' ? VT.ui.ageBadge({ seconds: VT.needAge(t) }) : ''}${liveBadge(t)}</span></div></a>`;
  }
  const pico = (t, sm) => `<span class="pico${sm ? ' sm' : ''}" style="background:var(--ink-3)">${esc((t.title || '?')[0].toUpperCase())}</span>`;
  function board() {
    const cols = ['needs_you', 'error', 'stale', 'working', 'idle', 'paused'].concat(S.tabset === 'active' ? [] : ['done', 'archived']);
    const all = VT.B.tops();
    const lanes = all.filter((t) => treeOf(t).some(visible));
    let h = `<div class="board" data-testid="vt-home-board" style="--bcols:${cols.length}"><div class="bh corner"></div>`;
    const top = all.flatMap((t) => everyTrack(treeOf(t)));
    for (const c of cols) {
      const count = top.filter((x) => x.t.state.word === c).length;
      h += `<div class="bh" data-col="${c}"><span class="stw ${c}">${VT.ui.statusDot({ kind: c === 'needs_you' ? 'awaiting' : c === 'error' ? 'error' : c === 'working' ? 'running' : c === 'done' || c === 'archived' ? 'done' : 'idle' })}${VT.WORD[c]}</span><span class="faint">${count}</span></div>`;
    }
    for (const lane of lanes) {
      // WHY the subtree's count (round 3, bam-robotics): the lane groups the whole subtree, and it printed the
      // top-level track's own "3 live" while vt state's roll-up of the subtree read live unknown
      h += `<div class="lane" data-testid="vt-home-lane" data-track-id="${esc(lane.id)}"><a href="#/track/${encodeURIComponent(lane.id)}" class="lname">${pico(lane, true)}<span class="ell">${esc(lane.title)}</span></a><small title="live sessions across this track and its sub-tracks (vt state's rollup)">${laneLive(lane)}</small></div>`;
      for (const c of cols) {
        const mine = everyTrack(treeOf(lane)).filter((x) => x.t.state.word === c);
        h += `<div class="cell" data-col="${c}">${sorted(mine.map((x) => x.t)).map((t) => card(mine.find((x) => x.t === t))).join('')}</div>`;
      }
    }
    if (!lanes.length) h += `<div class="cell empty" style="grid-column:1/-1">No tracks.</div>`;
    return h + '</div>';
  }
  function cardList(list) {
    const top = tops(list);
    return sorted(top.map((x) => x.t)).map((t) => {
      const x = top.find((y) => y.t === t), dot = VT.treeDot(t, x.tree);
      return `<a class="li" href="#/track/${encodeURIComponent(t.id)}" data-testid="vt-home-card" data-track-id="${esc(t.id)}" data-dot="${dot}"${x.n ? ` data-rollup="${esc(topWord(x))}"` : ''}>${VT.treeLead(t, dot, x.tree)}<span class="ell">${esc(t.title)}${subChip(x)}</span>${VT.ui.health({ color: t.health.color })}<span class="lis">${VT.ui.stateWord(Object.assign(VT.stateProps(t), { plain: true }))}</span></a>`;
    }).join('');
  }
  function cards() {
    return `<div class="pcards" data-testid="vt-home-cards">${VT.B.tops().map((t) => { const all = treeOf(t); if (!all.some(visible)) return '';
      return `<div class="pcard" data-track-id="${esc(t.id)}"><h3>${pico(t)}<a class="ell" href="#/track/${encodeURIComponent(t.id)}">${esc(t.title)}</a><span class="faint num">${esc(VT.fmtDate(t.target))}</span></h3>
        <div class="psub">${laneLive(t)} · ${topState(t)}</div>
        ${cardList(all)}</div>`; }).join('')}</div>`;
  }
  // ------------------------------------------------------------------ the decisions strip (Oct 9 V1's default)
  const WAITING_GROUPS = ['blocking', 'no_default', 'waiting'];
  /** The first thing a track asks: its file's first need in a waiting group (vt state orders them by group, then age). */
  function firstAsk(t) {
    const f = VT.B.track(t.id).data;
    const n = f ? (f.needs || []).find((x) => WAITING_GROUPS.includes(x.group)) : null;
    return n ? { ask: n.ask, group: n.group } : null;
  }
  /**
   * @typedef {Object} DecisionsStripProps
   * @property {{id: string, title: string, top: string|null, count: number, blocking: number, oldest: string|null,
   *   why: string, ask: {ask: string, group: string}|null}[]} rows the tracks waiting on you, each with vt state's OWN
   *   waiting count (answer.waiting) and its first ask from its track file (null while that file is read)
   * @property {number} [max=4] rows shown; the rest are named as "N more tracks", one click to Review
   */
  /** What waits on you, one line per track: its first ask (the one-line question), which track asks (and the top-level
   *  track it sits under, `top`), its own waiting count and how long the oldest has waited. The header opens Review; a
   *  line opens that track's Review.
   *  No total across tracks: vt state computes none (PEP 0011 §2.6) and the page sums none (P6).
   *  @param {DecisionsStripProps} props */
  VT.ui.decisionsStrip = ({ rows = [], max = 4 } = {}) => {
    if (!rows.length) return '';
    const line = (r) => {
      const group = r.ask ? r.ask.group : r.blocking ? 'blocking' : 'waiting';
      const tag = { blocking: 'Blocks work', no_default: 'No default', waiting: 'Waiting' }[group] || 'Waiting';
      return `<a class="dsrow" data-testid="vt-decision" data-track-id="${esc(r.id)}" data-group="${esc(group)}" href="#/review?track=${encodeURIComponent(r.id)}" title="${esc(r.why || '')}">
        <span class="dstag ${esc(group)}">${tag}</span><span class="dsask ell">${esc(r.ask ? r.ask.ask : r.why || 'waiting on you')}</span>
        <span class="dstrack ell">${esc(r.title)}${r.top ? ` <span class="faint">· ${esc(r.top)}</span>` : ''}</span>
        <span class="dscount num">${esc(r.count)}${r.blocking ? ` <span class="warnword">· ${esc(r.blocking)} blocking</span>` : ''}</span>
        <span class="dsage">${VT.ui.ageBadge({ seconds: VT.secondsSince(r.oldest) }) || '<span class="faint">age unknown</span>'}</span></a>`;
    };
    const more = rows.length - Math.min(max, rows.length);
    return `<section class="dstrip" data-testid="vt-decisions" aria-label="Waiting on you">
      <div class="dshead">${VT.ui.statusDot({ kind: 'awaiting' })}<b>Waiting on you</b><span class="faint">each track's own count, as vt state computed it</span><span class="spacer"></span><a class="btn small" href="#/review" data-testid="vt-decisions-review">Open Review</a></div>
      ${rows.slice(0, max).map(line).join('')}
      ${more ? `<a class="dsmore" href="#/review" data-testid="vt-decisions-more">${more} more track${more === 1 ? '' : 's'} waiting · Review</a>` : ''}</section>`;
  };
  /** The strip's rows from state.json: active tracks whose own waiting count is above zero, blocking first, then the
   *  longest wait (an ordering of given numbers, never a new one). */
  function decisionRows() {
    const rows = VT.tracks().filter((t) => VT.ACTIVE(t) && t.answer && t.answer.waiting && t.answer.waiting.count > 0).map((t) => {
      const w = t.answer.waiting, top = VT.B.ancestors(t.id)[0];
      return { id: t.id, title: t.title, top: top ? top.title : null, count: w.count, blocking: w.blocking || 0, oldest: w.oldest || null, why: w.why, ask: firstAsk(t) };
    });
    const at = (r) => (r.oldest ? Date.parse(r.oldest) : Infinity);
    return rows.sort((a, b) => (b.blocking > 0) - (a.blocking > 0) || at(a) - at(b));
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
    const GROUPS = [['tree', 'Tree'], ['health', 'Health'], ['state', 'State'], ['none', 'No grouping']];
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
  /** Home's two tabs, Zach 2026-10-31: "feedback should have it's own icon on the side bar, but should be a tab on the home page." Each is a
   *  page of its own, so #/ and #/feedback stay what they were and a kept sheet keeps its place; the page's title is the tab that is on. */
  VT.ui.homeTabs = (on, feedbackOpen) => {
    // WHY the boxes' count when the tree lists boxes: the Feedback page then is theirs (rollups.js), and the sidebar says the same number
    const boxed = VT.boxes && VT.boxes.active && VT.boxes.active() ? VT.boxes.feedbackOpen() : undefined;
    const open = feedbackOpen !== undefined ? feedbackOpen : boxed !== undefined ? boxed : (((VT.doc && VT.doc.issues) || {}).counts || {}).open;
    const count = open ? `<span class="home-tab-n">${esc(open)}</span>` : '';
    // PEP 0034: the release register, its count the releases there are (a muted number, no state in it)
    const released = ((((VT.doc && VT.doc.releases) || {}).items) || []).length;
    const tab = (id, words, href, extra = '') => (id === on
      ? `<h1 role="tab" aria-selected="true" data-testid="vt-home-tab-${id}">${words}</h1>`
      : `<a role="tab" aria-selected="false" class="home-tab" href="${href}" data-testid="vt-home-tab-${id}">${words}${extra}</a>`);
    return `<div class="home-tabs" role="tablist" aria-label="Home">${tab('tracks', 'Tracks', '#/')}${tab('feedback', 'Feedback', '#/feedback', count)}${tab('releases', 'Releases', '#/releases', released ? `<span class="home-tab-n">${esc(released)}</span>` : '')}</div>`;
  };

  VT.page('home', {
    title: () => 'Tracks',
    render(r) {
      const d = VT.doc, b = VT.B.bundle || {};
      const body = S.view === 'board' ? board() : S.view === 'cards' ? cards() : tree();
      // PEP 0017: "live" only while vt serve's stream is up; otherwise how long ago the page last read the bundle
      const fresh = VT.push ? VT.push.html() : '';
      const problems = Array.isArray(d.problems) ? d.problems : [];
      return `<div class="page wide" data-testid="vt-home-page" data-view="${esc(S.view)}"><div class="crumb">Home</div>${VT.ui.homeTabs('tracks')}<p class="sub">${summary()}</p>
        ${VT.error ? `<div class="banner">Last refresh failed (${esc(VT.error)}); showing the bundle read ${esc(VT.ago(new Date(VT.fetchedAt).toISOString()))}.</div>` : ''}
        ${VT.ui.decisionsStrip({ rows: decisionRows() })}
        <div class="bar">${[['active', 'Active'], ['done', 'Done'], ['all', 'All tracks']].map(([k, l]) => `<button class="pill ${S.tabset === k ? 'on' : ''}" data-act="tabset" data-id="${k}">${l}</button>`).join('')}
          <span class="spacer"></span>${fresh}<button class="btn icon" data-act="refresh" title="Refresh now" aria-label="Refresh">${VT.ui.icon({ name: 'refresh' })}</button><button class="btn ${VT.pop === 'display' ? 'on' : ''}" data-act="pop" data-id="display" data-testid="vt-home-display-button">${VT.ui.icon({ name: 'display' })}Display</button></div>
        ${body}
        <div class="foot" data-testid="vt-home-foot">Computed by vt state from the spaces' files, never from what an agent says; this page only shows it · bundle generated ${esc(b.generated_at || 'unknown')}${b.vt ? ` by vt ${esc(b.vt)}` : ''}${problems.length ? ` · ${problems.length} problem${problems.length > 1 ? 's' : ''}: ${esc(problems.map(VT.B.problemText).join('; '))}` : ''}</div></div>`;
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
      const L = id === 'group' ? ['tree', 'health', 'state', 'none'] : ['attention', 'recent', 'name'];
      S[id] = L[(L.indexOf(S[id]) + 1) % L.length];
    },
    toggle(el) { S[el.dataset.id] = !S[el.dataset.id]; },
    prop(el) { S.props[el.dataset.id] = S.props[el.dataset.id] ? 0 : 1; },
    tabset(el) { S.tabset = el.dataset.id; },
  });
})();
