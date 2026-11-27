/* Sidebar navigation proposals, 2026-11-27 — one prototype, five modes, over Zach's real 71-track tree.

   Zach, 2026-11-27: "Now that I have so many vibetrack agents I basically am using search to find them all. It would be
   helpful if I can have something like obsidian that focuses on the active agent in the viewer … Please make 5 proposals
   for how to help navigation now that there are so many agents."

   WHY one file for all five: the babble round must compare ideas, not polish. Every mode shares the same rows, sizes,
   data, palette and the baseline being built separately (auto-reveal: opening a track unfolds its parents and scrolls
   its row into view). Only each mode's thesis differs.

   Pure state machine (initial / act / render) so node renders the gallery's walkthrough snapshots from the very code the
   live prototype runs; the browser half (mount) only wires events. Not Vibe Tracks code: a mock of its sidebar. */
(function (root) {
  'use strict';
  const ROW = 32, HEAD = 38, W = 1200, H = 740, SIDE = 288, TOP = 176, FOOT = 48, IND = 11;
  const LISTH = H - TOP - FOOT;
  const MODES = ['focus', 'filter', 'hoist', 'recent', 'path'];

  // ------------------------------------------------------------------ data
  function parse(text) {
    const rows = [], byId = {}, stack = [];
    for (const line of text.split('\n')) {
      if (!line.trim() || line[0] === '#') continue;
      const [sec, d, id, title, dot] = line.split('|');
      const depth = +d, r = { sec, depth, id, title, dot, parent: null, kids: [] };
      stack.length = depth;
      if (depth > 0) { r.parent = stack[depth - 1].id; byId[r.parent].kids.push(id); }
      stack[depth] = r; rows.push(r); byId[id] = r;
    }
    return { rows, byId, sections: [...new Set(rows.map((r) => r.sec))] };
  }
  const chain = (D, id) => { const out = []; for (let r = D.byId[id]; r; r = D.byId[r.parent]) out.unshift(r); return out; };
  const topOf = (D, id) => chain(D, id)[0];
  const within = (D, id, rootId) => chain(D, id).some((r) => r.id === rootId);
  const clone = (s) => JSON.parse(JSON.stringify(s));

  // simulated history (V4 only), labelled as such in the gallery: five agents from the last week's work
  const SEED_RECENT = ['trajectory_tracking_agent', 'like_keras_agent', 'vibetracks_agent', 'robot_hand_sw_agent', 'gpu_activity_agent'];

  function initial(mode, D) {
    const s = { mode, route: 'home', closed: {}, secClosed: {}, scroll: 0, filter: '', hoist: null, recent: [],
      history: ['home'], hpos: 0, menu: null, palette: null, focusOn: true, moreOpen: false, mark: null, hover: null };
    if (mode === 'recent') {
      s.recent = SEED_RECENT.slice();
      for (const r of D.rows) if (r.kids.length) s.closed[r.id] = true;   // the tree below the shelf starts folded
    }
    return s;
  }

  // ------------------------------------------------------------------ the list the sidebar shows, with y positions
  function items(s, D) {
    const out = []; let y = 0;
    const push = (it, h) => { it.y = y; it.h = h; out.push(it); y += h; };
    const walk = (r, depth, keep, openAll) => {
      if (keep && !keep.has(r.id)) return;
      const open = openAll || !s.closed[r.id];
      push({ kind: 'row', r, depth, open, kids: r.kids.length }, ROW);
      if (r.kids.length && open) for (const k of r.kids) walk(D.byId[k], depth + 1, keep, openAll);
    };
    if (s.mode === 'filter') push({ kind: 'filter' }, 44);
    if (s.mode === 'recent') {
      push({ kind: 'head', label: 'Recent', key: 'recent' }, HEAD);
      for (const id of s.recent.slice(0, 5)) push({ kind: 'row', r: D.byId[id], depth: 0, open: true, kids: 0, flat: true, shelf: 'recent' }, ROW);
      const live = D.rows.filter((r) => r.dot === 'awaiting' || r.dot === 'running')
        .sort((a, b) => (a.dot === 'awaiting' ? 0 : 1) - (b.dot === 'awaiting' ? 0 : 1));
      push({ kind: 'head', label: `Working now · ${live.length}`, key: 'live' }, HEAD);
      const shown = s.moreOpen ? live : live.slice(0, 4);
      for (const r of shown) push({ kind: 'row', r, depth: 0, open: true, kids: 0, flat: true, shelf: 'live' }, ROW);
      if (!s.moreOpen && live.length > 4) push({ kind: 'more', n: live.length - 4 }, 28);
      push({ kind: 'rule' }, 13);
    }
    if (s.mode === 'hoist' && s.hoist) {
      const hr = D.byId[s.hoist];
      push({ kind: 'hoisthead', r: hr }, 46);
      for (const k of hr.kids) walk(D.byId[k], 0, null, false);
      return { list: out, total: y };
    }
    let keep = null;
    if (s.mode === 'filter' && s.filter) {
      const q = s.filter.toLowerCase();
      keep = new Set();
      for (const r of D.rows) if (r.title.toLowerCase().includes(q)) for (const a of chain(D, r.id)) keep.add(a.id);
    }
    for (const sec of D.sections) {
      const roots = D.rows.filter((r) => r.sec === sec && r.depth === 0 && (!keep || keep.has(r.id)));
      if (keep && !roots.length) continue;
      push({ kind: 'head', label: sec === 'Tracks' ? 'Tracks' : sec, key: 'sec:' + sec, first: out.every((i) => i.kind !== 'head') }, HEAD);
      if (s.secClosed[sec] && !keep) continue;
      for (const r of roots) walk(r, 0, keep, !!keep);
    }
    return { list: out, total: y };
  }
  const rowY = (s, D, id) => { const it = items(s, D).list.find((i) => i.kind === 'row' && i.r.id === id && !i.flat); return it ? it.y : null; };
  const clampScroll = (s, D) => { const t = items(s, D).total; s.scroll = Math.max(0, Math.min(s.scroll, Math.max(0, t - LISTH))); };

  /** The baseline every mode shares (built separately): unfold the open track's parents and its section, then scroll
   *  its row into view: unchanged if visible, centred if not; `anchor` keeps a clicked row under the pointer. */
  function reveal(s, D, id, anchor) {
    if (!D.byId[id]) return;
    for (const a of chain(D, id).slice(0, -1)) delete s.closed[a.id];
    delete s.secClosed[D.byId[id].sec];
    const y = rowY(s, D, id);
    if (y == null) return;
    if (anchor != null) s.scroll = y - anchor;
    else if (y < s.scroll || y + ROW > s.scroll + LISTH) s.scroll = y - LISTH / 2 + ROW / 2;
    clampScroll(s, D);
  }

  // ------------------------------------------------------------------ actions
  function act(s0, a, D) {
    const s = clone(s0);
    s.mark = null;
    switch (a.type) {
      case 'open': {
        const id = a.id;
        if (!D.byId[id]) { s.route = 'home'; break; }
        const before = a.via === 'side' ? rowY(s, D, id) : null;
        const anchor = before == null ? null : before - s.scroll;
        s.route = id; s.menu = null; s.palette = null;
        if (a.via !== 'history') { s.history = s.history.slice(0, s.hpos + 1).concat(id); s.hpos = s.history.length - 1; }
        // V4: opening from the Recent shelf keeps its order, so a row never jumps under the click that opened it
        if (s.mode === 'recent' && a.via !== 'recent') s.recent = [id].concat(s.recent.filter((x) => x !== id));
        // V1: arriving from outside the sidebar folds every branch the track is not on (VS Code's "collapse others");
        // a click inside the sidebar never reshuffles it, so nothing moves under the pointer
        if (s.mode === 'focus' && s.focusOn && a.via !== 'side') {
          const keepOpen = new Set(chain(D, id).map((r) => r.id));
          s.closed = {};
          for (const r of D.rows) if (r.kids.length && !keepOpen.has(r.id)) s.closed[r.id] = true;
          s.secClosed = {};
        }
        // V3: opening a track outside the zoomed branch moves the zoom to that track's top-level agent
        if (s.mode === 'hoist' && s.hoist && !within(D, id, s.hoist)) { const t = topOf(D, id); s.hoist = t.kids.length ? t.id : null; s.scroll = 0; }
        if (s.mode === 'hoist' && s.hoist) {
          for (const r of chain(D, id).slice(0, -1)) delete s.closed[r.id];
          const y = (() => { const it = items(s, D).list.find((i) => i.kind === 'row' && i.r.id === id); return it ? it.y : null; })();
          if (y != null && anchor == null && (y < s.scroll || y + ROW > s.scroll + LISTH)) s.scroll = y - LISTH / 2;
          clampScroll(s, D);
        } else reveal(s, D, id, anchor);
        // V4: a track opened from search or a link leads Recent, so the shelf (scrolled to the top) is where it shows
        if (s.mode === 'recent' && a.via === 'recent') s.scroll = s0.scroll;   // the clicked shelf row stays put
        else if (s.mode === 'recent' && a.via !== 'side' && a.via !== 'history') s.scroll = 0;
        s.mark = id;
        break;
      }
      case 'fold': if (s.closed[a.id]) delete s.closed[a.id]; else s.closed[a.id] = true; clampScroll(s, D); break;
      case 'secfold': if (s.secClosed[a.sec]) delete s.secClosed[a.sec]; else s.secClosed[a.sec] = true; clampScroll(s, D); break;
      case 'filter': s.filter = a.q; s.scroll = 0; break;
      case 'clearFilter': s.filter = ''; if (s.route !== 'home') reveal(s, D, s.route, null); break;
      case 'hoist': s.hoist = a.id; for (const r of D.rows) if (within(D, r.id, a.id)) delete s.closed[r.id]; s.scroll = 0; break;
      case 'up': { const hr = D.byId[s.hoist]; s.hoist = hr && hr.parent ? hr.parent : null; s.scroll = 0; if (!s.hoist && s.route !== 'home') reveal(s, D, s.route, null); break; }
      case 'unhoist': s.hoist = null; s.scroll = 0; if (s.route !== 'home') reveal(s, D, s.route, null); break;
      case 'menu': s.menu = s.menu === a.i ? null : a.i; break;
      case 'palette': s.palette = { q: a.q || '', sel: 0 }; break;
      case 'paletteQ': s.palette = { q: a.q, sel: 0 }; break;
      case 'paletteSel': if (s.palette) s.palette.sel = a.sel; break;
      case 'closePalette': s.palette = null; s.menu = null; break;
      case 'back': case 'fwd': {
        const p = s.hpos + (a.type === 'back' ? -1 : 1);
        if (p < 0 || p >= s.history.length) break;
        s.hpos = p;
        return act(s, { type: 'open', id: s.history[p], via: 'history' }, D);
      }
      case 'focusToggle': s.focusOn = !s.focusOn; break;
      case 'collapseAll': for (const r of D.rows) if (r.kids.length) s.closed[r.id] = true; s.scroll = 0; break;
      case 'more': s.moreOpen = !s.moreOpen; break;
      case 'hover': s.hover = a.id; break;
      case 'scroll': s.scroll = a.y; break;
      case 'scrollTo': {   // what a person does with the wheel: the least scroll that shows the row
        const it = items(s, D).list.find((i) => i.kind === 'row' && i.r.id === a.id && !!i.flat === !!a.flat);
        if (it && it.y < s.scroll) s.scroll = it.y; else if (it && it.y + ROW > s.scroll + LISTH) s.scroll = it.y + ROW - LISTH;
        break;
      }
      default: break;
    }
    return s;
  }

  // ------------------------------------------------------------------ render (one HTML string; static = a snapshot)
  const esc = (x) => String(x).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const svg = (p, cls) => `<svg class="ic ${cls || ''}" viewBox="0 0 24 24" aria-hidden="true">${p}</svg>`;
  const I = {
    home: '<path d="M4 11l8-7 8 7v9h-5v-6H9v6H4z"/>', review: '<path d="M5 12l4 4 10-10"/>',
    feedback: '<path d="M4 5h16v11H8l-4 4z"/>', plus: '<path d="M12 5v14M5 12h14"/>',
    search: '<circle cx="11" cy="11" r="6"/><path d="M20 20l-4.5-4.5"/>', chev: '<path d="M9 6l6 6-6 6"/>',
    down: '<path d="M6 9l6 6 6-6"/>', gear: '<circle cx="12" cy="12" r="3"/><path d="M12 3v3M12 18v3M3 12h3M18 12h3M5.6 5.6l2.1 2.1M16.3 16.3l2.1 2.1M5.6 18.4l2.1-2.1M16.3 7.7l2.1-2.1"/>',
    focus: '<circle cx="12" cy="12" r="7"/><circle cx="12" cy="12" r="2.2"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3"/>',
    collapse: '<path d="M7 4l5 5 5-5M7 20l5-5 5 5"/>', zoom: '<path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/>',
    up: '<path d="M15 18l-6-6 6-6"/>', back: '<path d="M15 18l-6-6 6-6"/>', fwd: '<path d="M9 6l6 6-6 6"/>',
    box: '<path d="M12 3l8 4.5v9L12 21l-8-4.5v-9z"/><path d="M4 7.5l8 4.5 8-4.5M12 12v9"/>',
  };
  const dot = (d) => `<span class="dot ${d}" title="${esc({ idle: 'Idle', running: 'Working', awaiting: 'Needs you', error: 'Error' }[d] || d)}"><i></i></span>`;
  const hl = (title, q) => {
    if (!q) return esc(title);
    const i = title.toLowerCase().indexOf(q.toLowerCase());
    return i < 0 ? esc(title) : `${esc(title.slice(0, i))}<b>${esc(title.slice(i, i + q.length))}</b>${esc(title.slice(i + q.length))}`;
  };
  const pathText = (D, id) => chain(D, id).map((r) => r.title).join(' › ');

  function rowHtml(s, D, it) {
    const r = it.r, sel = s.route === r.id, depth = it.depth;
    const q = s.mode === 'filter' ? s.filter : '';
    const match = q && r.title.toLowerCase().includes(q.toLowerCase());
    const guides = Array.from({ length: depth }, (_, k) => `<i class="g" style="left:${17 + k * IND}px"></i>`).join('');
    const lead = it.kids ? `<span class="chev${it.open ? ' open' : ''}" data-fold="${r.id}" role="button" title="${it.open ? 'Fold' : 'Unfold'} ${it.kids} sub-track${it.kids > 1 ? 's' : ''}">${svg(I.chev)}</span>` : '<span class="chev none"></span>';
    const zoom = s.mode === 'hoist' && it.kids ? `<span class="zoom" data-hoist="${r.id}" role="button" title="Focus the sidebar on ${esc(r.title)}">${svg(I.zoom)}</span>` : '';
    const cls = ['row', sel ? 'sel' : '', q && !match ? 'anc' : '', it.flat ? 'flat' : '', s.mark === r.id ? 'arrived' : ''].join(' ').replace(/\s+/g, ' ').trim();
    return `<a class="${cls}" data-id="${r.id}" data-open="${r.id}" style="top:${it.y}px;--d:${depth}" title="${esc(pathText(D, r.id))}">${guides}<span class="lead" style="margin-left:${depth * IND}px">${lead}</span><span class="t">${hl(r.title, q)}</span>${zoom}${dot(r.dot)}</a>`;
  }

  function listHtml(s, D, live) {
    const { list, total } = items(s, D);
    const nMatch = s.mode === 'filter' && s.filter ? D.rows.filter((r) => r.title.toLowerCase().includes(s.filter.toLowerCase())).length : 0;
    let h = '';
    for (const it of list) {
      if (it.kind === 'row') h += rowHtml(s, D, it);
      else if (it.kind === 'head') {
        const sec = it.key.startsWith('sec:') ? it.key.slice(4) : null;
        const closed = sec && s.secClosed[sec];
        const tools = s.mode === 'focus' && it.first
          ? `<span class="tools"><span class="tool${s.focusOn ? ' on' : ''}" data-focus-toggle role="button" title="Auto-focus: opening a track from search or a link folds the branches it is not on">${svg(I.focus)}</span><span class="tool" data-collapse-all role="button" title="Collapse all">${svg(I.collapse)}</span></span>` : '';
        h += `<div class="head" style="top:${it.y}px"${sec ? ` data-secfold="${esc(sec)}"` : ''}><span class="hl">${esc(it.label)}</span>${sec ? svg(I.down, closed ? 'shut' : '') : ''}${tools}</div>`;
      } else if (it.kind === 'filter') {
        const val = s.filter;
        h += `<div class="filter" style="top:${it.y}px">${svg(I.search)}${live ? `<input data-filter value="${esc(val)}" placeholder="Filter tracks" spellcheck="false">` : `<span class="fv${val ? '' : ' ph'}" data-filter>${val ? esc(val) + '<span class="caret"></span>' : 'Filter tracks'}</span>`}${val ? `<span class="cnt">${nMatch} of ${D.rows.length}</span><span class="x" data-clear-filter role="button" title="Clear (Esc)">×</span>` : '<kbd>/</kbd>'}</div>`;
      } else if (it.kind === 'more') h += `<div class="more" data-more role="button" style="top:${it.y}px">${it.n} more working</div>`;
      else if (it.kind === 'rule') h += `<div class="rule" style="top:${it.y + 6}px"></div>`;
      else if (it.kind === 'hoisthead') {
        const c = chain(D, it.r.id), up = c.length > 1 ? c[c.length - 2] : null;
        h += `<div class="hoist" style="top:${it.y}px"><span class="hup" data-up role="button" title="Up to ${esc(up ? up.title : 'all tracks')}">${svg(I.up)}</span><span class="hcr"><span class="hpar" data-unhoist role="button">${esc(up ? up.title : 'All tracks')}</span><span class="hti">${esc(it.r.title)}</span></span><span class="hx" data-unhoist role="button" title="Show all tracks">All</span></div>`;
      }
    }
    const thumbH = Math.max(28, LISTH * LISTH / Math.max(total, LISTH)), thumbY = total > LISTH ? (s.scroll / (total - LISTH)) * (LISTH - thumbH) : 0;
    const inner = `<div class="inner" style="height:${total}px${live ? '' : `;transform:translateY(${-s.scroll}px)`}">${h}</div>`;
    const bar = total > LISTH && !live ? `<div class="sbar"><i style="top:${thumbY}px;height:${thumbH}px"></i></div>` : '';
    return `<div class="list${live ? ' live' : ''}" data-list>${inner}</div>${bar}`;
  }

  function sideHtml(s, D, live) {
    const top = (k, t, extra, sel, attr) => `<a class="trow${sel ? ' sel' : ''}" ${attr || ''}>${svg(I[k])}<span class="t">${t}</span>${extra || ''}</a>`;
    return `<aside class="side">
      <div class="top">${top('home', 'Home', '', s.route === 'home', 'data-open="home"')}${top('review', 'Review')}${top('feedback', 'Feedback', '<span class="n">253</span>')}${top('plus', 'New track')}${top('search', 'Search', '<kbd class="k">Ctrl+K</kbd>', false, 'data-palette')}</div>
      ${listHtml(s, D, live)}
      <div class="foot"><span class="av">Z</span><span class="who">zach.yamaoka</span>${svg(I.down)}<span class="sp"></span>${svg(I.gear)}</div>
    </aside>`;
  }

  // the page: a track page header like today's (⌂ Title) except V5's path bar
  function pathBar(s, D) {
    const c = chain(D, s.route);
    const can = (d) => (d < 0 ? s.hpos > 0 : s.hpos < s.history.length - 1);
    let h = `<span class="hist"><span class="hb${can(-1) ? '' : ' off'}" data-back role="button" title="Back (Alt+←)">${svg(I.back)}</span><span class="hb${can(1) ? '' : ' off'}" data-fwd role="button" title="Forward (Alt+→)">${svg(I.fwd)}</span></span><span class="crumbs"><span class="cr sec">${esc(c[0].sec)}</span>`;
    c.forEach((r, i) => {
      const last = i === c.length - 1;
      h += `<span class="sep">›</span><span class="cr${last ? ' cur' : ''}${s.menu === i ? ' open' : ''}"><span class="cl" data-open="${r.id}" data-cl="${i}">${esc(r.title)}</span><span class="cm" data-menu="${i}" role="button" title="${i === 0 ? 'Top-level tracks' : 'Siblings of ' + esc(r.title)}">${svg(I.down)}</span>${s.menu === i ? menuHtml(s, D) : ''}</span>`;
    });
    const cur = c[c.length - 1];
    if (cur.kids.length) h += `<span class="sep">›</span><span class="cr kids${s.menu === c.length ? ' open' : ''}"><span class="cm" data-menu="${c.length}" role="button" title="Sub-tracks">${cur.kids.length} sub-track${cur.kids.length > 1 ? 's' : ''} ${svg(I.down)}</span>${s.menu === c.length ? menuHtml(s, D) : ''}</span>`;
    h += '</span>';
    return h;
  }
  function menuHtml(s, D) {
    if (s.menu == null || s.route === 'home') return '';
    const c = chain(D, s.route), i = s.menu;
    const list = i === c.length ? c[i - 1].kids.map((k) => D.byId[k]) : i === 0 ? D.rows.filter((r) => r.sec === c[0].sec && r.depth === 0) : D.byId[c[i - 1].id].kids.map((k) => D.byId[k]);
    const cur = c[i] ? c[i].id : null;
    return `<div class="menu">${list.map((r) => `<a class="mi${r.id === cur ? ' cur' : ''}" data-id="m:${r.id}" data-open="${r.id}">${dot(r.dot)}<span class="t">${esc(r.title)}</span>${r.kids.length ? `<span class="kc">${r.kids.length} ›</span>` : ''}</a>`).join('')}</div>`;
  }
  function pageHtml(s, D) {
    if (s.route === 'home') {
      const sample = D.rows.slice(1, 13);
      return `<main class="page home"><div class="crumb">Home</div><h1>Tracks <span class="sub">Feedback <small>253</small></span></h1><p class="lede">${D.rows.length} boxes in this machine's tree · each row is what the box says of itself</p>
        <div class="tbl"><div class="th"><span>Track</span><span>State</span><span>Sub-tracks</span></div>${sample.map((r) => `<div class="tr"><span style="padding-left:${r.depth * 14}px">${esc(r.title)}</span><span>${r.dot === 'running' ? 'Working' : r.dot === 'awaiting' ? 'Needs you' : 'Idle'}</span><span>${r.kids.length || ''}</span></div>`).join('')}</div></main>`;
    }
    const r = D.byId[s.route];
    const head = s.mode === 'path' ? `<div class="phead path">${pathBar(s, D)}</div>` : `<div class="phead"><span class="pt">${svg(I.home)}<b>${esc(r.title)}</b></span><span class="chip">Needs you 0</span></div>`;
    return `<main class="page">${head}
      <div class="bbox">${svg(I.box)}<b>Black box</b>${svg(I.down)}</div>
      <div class="tabs"><span class="on">Overview</span><span>Spec</span><span>Feedback</span><span>Iterations</span><span>Analysis</span><span>Ideas</span><span>More</span></div>
      <div class="card"><div class="ct"><b>${esc(r.title)}</b> · objective · ruler v1</div><div class="cv">none admissible yet</div><div class="chart"><i></i><i></i><i></i><i></i><i></i></div></div></main>`;
  }
  function paletteHtml(s, D) {
    if (!s.palette) return '';
    const q = s.palette.q.toLowerCase();
    const hits = q ? D.rows.filter((r) => r.title.toLowerCase().includes(q)).slice(0, 8) : [];
    return `<div class="scrim" data-close-palette></div><div class="pal"><div class="pq">${svg(I.search)}<input data-pq value="${esc(s.palette.q)}" placeholder="Search tracks" spellcheck="false"></div>
      <div class="ph">Tracks</div>${hits.map((r, i) => `<a class="pr${i === s.palette.sel ? ' sel' : ''}" data-open="${r.id}" data-via="palette">${svg(I.box)}<span>${hl(r.title, s.palette.q)}</span></a>`).join('') || '<div class="pe">Type a track’s name</div>'}
      <div class="pf">Close <kbd>Esc</kbd> · Move <kbd>↑</kbd><kbd>↓</kbd> · Open <kbd>↵</kbd></div></div>`;
  }
  function render(s, D, opt) {
    const live = !!(opt && opt.live);
    return `<div class="nv" data-mode="${s.mode}" style="width:${W}px;height:${H}px">${sideHtml(s, D, live)}${pageHtml(s, D)}${live ? paletteHtml(s, D) : ''}</div>`;
  }

  const CSS = `
.nv{--bg:#0d0d0d;--side:#1f1f1f;--ink:#c3c2b7;--hi:#f0efec;--mute:#898781;--sel:#404040;--hov:#2b2b2b;--line:rgba(255,255,255,.075);--amber:#e0a33a;
  position:relative;display:flex;overflow:hidden;background:var(--bg);color:var(--ink);font:14px/21px anthropic-sans,system-ui,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;border-radius:10px;text-align:left;box-sizing:border-box}
.nv *{box-sizing:border-box;font-family:inherit;letter-spacing:normal}.nv a{color:inherit;text-decoration:none;cursor:pointer}
.nv .ic{width:16px;height:16px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round;flex:none}
.nv .side{position:relative;width:${SIDE}px;flex:none;background:var(--side);display:flex;flex-direction:column;border-right:1px solid #262626}
.nv .top{padding:8px 8px 8px;height:${TOP}px}
.nv .trow{display:flex;align-items:center;gap:10px;height:32px;padding:0 10px;border-radius:8px;color:var(--hi)}
.nv .trow .ic{color:#a9a8a1}.nv .trow:hover{background:var(--hov)}.nv .trow.sel{background:var(--sel)}
.nv .trow .t{flex:1}.nv .trow .n{color:var(--mute);font-size:13px}.nv .k{font:12px system-ui;color:var(--mute);border:0;background:none}
.nv .list{position:relative;height:${LISTH}px;overflow:hidden;padding:0 8px 0 8px}.nv .list.live{overflow-y:auto;scrollbar-width:thin;scrollbar-color:#555 transparent}
.nv .inner{position:relative}
.nv .sbar{position:absolute;right:2px;top:${TOP}px;height:${LISTH}px;width:6px}.nv .sbar i{position:absolute;left:0;width:6px;border-radius:3px;background:#5a5a5a}
.nv .row{position:absolute;left:0;right:0;height:32px;display:flex;align-items:center;padding:0 6px 0 2px;border-radius:8px;white-space:nowrap}
.nv .row:hover{background:var(--hov)}.nv .row.sel{background:var(--sel);color:var(--hi)}
.nv .row .g{position:absolute;top:0;bottom:0;width:1px;background:var(--line)}
.nv .row .lead{width:26px;height:32px;display:flex;align-items:center;justify-content:center;flex:none}
.nv .chev{width:22px;height:22px;border-radius:6px;display:flex;align-items:center;justify-content:center;color:#8d8c86;cursor:pointer}
.nv .chev:hover{background:#3a3a3a;color:var(--hi)}.nv .chev .ic{width:13px;height:13px;transition:transform .12s}.nv .chev.open .ic{transform:rotate(90deg)}.nv .chev.none{cursor:default}.nv .chev.none:hover{background:none}
.nv .row .t{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;padding-left:2px}
.nv .row .t b{color:var(--hi);font-weight:600;background:rgba(224,163,58,.22);border-radius:3px}
.nv .row.anc{color:#77766f}.nv .row.flat .t{padding-left:4px}
.nv .dot{width:24px;height:24px;display:flex;align-items:center;justify-content:center;flex:none}
.nv .dot i{width:8px;height:8px;border-radius:50%;border:1.5px solid #6f6e69}
.nv .dot.running i{border:0;background:#9b9a94;animation:nvblink 1.4s infinite}.nv .dot.awaiting i{border:0;background:var(--amber)}.nv .dot.error i{border:0;background:#e5534b}
@keyframes nvblink{50%{opacity:.35}}
.nv .zoom{display:none;width:22px;height:22px;border-radius:6px;align-items:center;justify-content:center;color:#a9a8a1;cursor:pointer}
.nv .row:hover .zoom,.nv .zoom.story-target{display:flex}.nv .zoom:hover{background:#3a3a3a;color:var(--hi)}.nv .zoom .ic{width:14px;height:14px}
.nv .head{position:absolute;left:0;right:0;height:38px;display:flex;align-items:flex-end;padding:0 6px 7px 10px;font-size:13px;color:var(--mute);cursor:pointer;gap:4px}
.nv .head .ic{width:13px;height:13px}.nv .head .ic.shut{transform:rotate(-90deg)}
.nv .head .tools{margin-left:auto;display:flex;gap:2px}
.nv .tool{width:26px;height:24px;border-radius:6px;display:flex;align-items:center;justify-content:center;color:#a9a8a1;cursor:pointer}
.nv .tool .ic{width:15px;height:15px}.nv .tool:hover{background:#333}.nv .tool.on{background:#3a3a3a;color:var(--hi)}
.nv .filter{position:absolute;left:0;right:0;height:34px;margin-top:6px;display:flex;align-items:center;gap:8px;padding:0 8px 0 10px;border-radius:8px;background:#262626;border:1px solid #333;color:var(--mute)}
.nv .filter input,.nv .filter .fv{flex:1;min-width:0;background:none;border:0;outline:0;color:var(--hi);font:inherit;padding:0}.nv .filter .fv.ph{color:#77766f}
.nv .filter .caret{display:inline-block;width:1px;height:15px;background:var(--hi);vertical-align:-2px;margin-left:1px}
.nv .filter .cnt{font-size:12px;white-space:nowrap}.nv .filter .x{cursor:pointer;font-size:16px;padding:0 3px}.nv kbd{font:11px system-ui;border:1px solid #444;border-radius:4px;padding:0 5px;color:var(--mute);background:none}
.nv .more{position:absolute;left:0;right:0;height:28px;display:flex;align-items:center;padding-left:32px;font-size:13px;color:var(--mute);cursor:pointer;border-radius:8px}.nv .more:hover{background:var(--hov)}
.nv .rule{position:absolute;left:8px;right:8px;height:1px;background:#2e2e2e}
.nv .hoist{position:absolute;left:0;right:0;height:42px;margin-top:2px;display:flex;align-items:center;gap:4px;padding:0 6px 0 2px;border-radius:8px;background:#262626}
.nv .hup{width:26px;height:26px;border-radius:6px;display:flex;align-items:center;justify-content:center;cursor:pointer;color:#a9a8a1}.nv .hup:hover{background:#3a3a3a;color:var(--hi)}
.nv .hcr{flex:1;min-width:0;display:flex;flex-direction:column;line-height:16px}.nv .hpar{font-size:12px;color:var(--mute);cursor:pointer;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.nv .hpar:hover{color:var(--hi)}
.nv .hti{color:var(--hi);font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.nv .hx{font-size:12px;color:var(--mute);cursor:pointer;padding:2px 6px;border-radius:6px}.nv .hx:hover{background:#3a3a3a;color:var(--hi)}
.nv .foot{position:absolute;bottom:0;left:0;right:0;height:${FOOT}px;display:flex;align-items:center;gap:8px;padding:0 14px;color:var(--ink);border-top:1px solid #262626;background:var(--side)}
.nv .av{width:22px;height:22px;border-radius:50%;background:#8a5a9a;color:#fff;font-size:12px;display:flex;align-items:center;justify-content:center}.nv .foot .sp{flex:1}.nv .foot .ic{width:14px;height:14px;color:var(--mute)}
.nv .page{position:relative;flex:1;min-width:0;padding:10px 18px;overflow:hidden}
.nv .page .crumb{font-size:12px;color:var(--mute);margin:14px 0 6px}.nv .page h1{font-size:24px;line-height:32px;color:var(--hi);margin:0 0 4px;font-weight:600}
.nv .page h1 .sub{color:#77766f;margin-left:10px}.nv .page h1 small{font-size:13px;color:var(--mute)}.nv .lede{font-size:13px;color:var(--mute);margin:0 0 12px}
.nv .tbl{border:1px solid #2a2a2a;border-radius:8px;overflow:hidden;font-size:13px}.nv .tbl .th,.nv .tbl .tr{display:grid;grid-template-columns:1fr 90px 80px;padding:5px 12px;border-bottom:1px solid #1e1e1e}.nv .tbl .th{color:var(--mute);background:#161616}
.nv .phead{display:flex;align-items:center;height:34px;gap:8px}.nv .phead .pt{display:flex;align-items:center;gap:6px;color:var(--hi)}.nv .phead .pt .ic{width:14px;height:14px;color:var(--mute)}
.nv .chip{margin-left:auto;font-size:12px;border:1px solid #333;border-radius:14px;padding:2px 10px;color:var(--mute)}
.nv .phead.path{gap:6px;font-size:13px;white-space:nowrap}
.nv .hist{display:flex;gap:2px;margin-right:4px}.nv .hb{width:24px;height:24px;border-radius:6px;display:flex;align-items:center;justify-content:center;cursor:pointer;color:#a9a8a1}.nv .hb:hover{background:#2e2e2e;color:var(--hi)}.nv .hb.off{opacity:.3;pointer-events:none}
.nv .crumbs{display:flex;align-items:center;min-width:0}.nv .sep{color:#5c5b56;margin:0 3px}
.nv .cr{position:relative;display:inline-flex;align-items:center;border-radius:6px;color:var(--mute);min-width:0}.nv .cr.sec{color:#6d6c66;padding:0 2px}
.nv .cr .cl{max-width:150px;overflow:hidden;text-overflow:ellipsis;padding:2px 2px 2px 5px;cursor:pointer;border-radius:6px 0 0 6px}.nv .cr .cl:hover{color:var(--hi)}
.nv .cr .cm{display:inline-flex;align-items:center;gap:3px;padding:2px 3px;border-radius:0 6px 6px 0;cursor:pointer}.nv .cr .cm .ic{width:12px;height:12px}
.nv .cr:hover{background:#262626}.nv .cr.open{background:#333;color:var(--hi)}.nv .cr.cur .cl{color:var(--hi);font-weight:600;max-width:230px}.nv .cr.kids .cm{padding:2px 6px;border-radius:6px}
.nv .menu{position:absolute;top:30px;left:0;z-index:5;width:268px;max-height:330px;overflow:auto;background:#262626;border:1px solid #3a3a3a;border-radius:10px;padding:5px;box-shadow:0 10px 30px rgba(0,0,0,.5)}
.nv .mi{display:flex;align-items:center;height:30px;border-radius:7px;padding-right:8px}.nv .mi:hover{background:#353535}.nv .mi.cur{background:#3d3d3d;color:var(--hi)}
.nv .mi .t{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.nv .mi .kc{font-size:12px;color:var(--mute)}
.nv .bbox{display:flex;align-items:center;gap:8px;height:34px;border:1px solid #2e2e2e;border-radius:8px;padding:0 10px;margin:6px 0 10px;color:var(--hi)}.nv .bbox .ic:last-child{margin-left:auto;color:var(--mute)}
.nv .tabs{display:flex;gap:18px;font-size:13px;color:var(--mute);border-bottom:1px solid #262626;padding-bottom:8px;margin-bottom:12px}.nv .tabs .on{color:var(--hi)}
.nv .card{border:1px solid #2a2a2a;border-radius:12px;padding:14px 16px}.nv .ct{font-size:13px;color:var(--mute)}.nv .ct b{color:var(--hi)}.nv .cv{margin:10px 0;color:var(--ink)}
.nv .chart{position:relative;height:240px;border-left:1px solid #2a2a2a;border-bottom:1px solid #2a2a2a;margin-top:12px}.nv .chart i{display:block;height:48px;border-top:1px dashed #1f1f1f}
.nv .scrim{position:absolute;inset:0;background:rgba(0,0,0,.35);z-index:8}
.nv .pal{position:absolute;z-index:9;left:130px;top:70px;width:560px;background:#232323;border:1px solid #3a3a3a;border-radius:12px;box-shadow:0 20px 50px rgba(0,0,0,.6);padding:6px}
.nv .pq{display:flex;align-items:center;gap:10px;height:44px;padding:0 10px;border-bottom:1px solid #333}.nv .pq input{flex:1;background:none;border:0;outline:0;color:var(--hi);font:16px system-ui}
.nv .ph{font-size:12px;color:var(--mute);padding:10px 10px 4px}.nv .pr{display:flex;align-items:center;gap:10px;height:32px;padding:0 10px;border-radius:8px}.nv .pr.sel,.nv .pr:hover{background:#363636}.nv .pr b{color:var(--hi)}
.nv .pe{padding:8px 10px 12px;color:#77766f;font-size:13px}.nv .pf{font-size:12px;color:var(--mute);padding:8px 10px;border-top:1px solid #333;margin-top:6px}
.nv .row.arrived{box-shadow:inset 0 0 0 1px rgba(240,239,236,.28)}
.nv .story-target{outline:2px solid #e0a33a !important;outline-offset:1px;border-radius:8px}
`;

  // ------------------------------------------------------------------ browser: the live prototype
  function mount(el, D, mode) {
    let s = initial(mode, D);
    const set = (a) => { s = act(s, a, D); draw(); };
    function draw(keepScroll) {
      const pf = el.querySelector('[data-pq]'), ff = el.querySelector('[data-filter]');
      const focusP = pf && document.activeElement === pf, focusF = ff && document.activeElement === ff;
      el.innerHTML = render(s, D, { live: true });
      const list = el.querySelector('[data-list]');
      list.scrollTop = s.scroll;
      list.addEventListener('scroll', () => { s.scroll = list.scrollTop; }, { passive: true });
      const p = el.querySelector('[data-pq]');
      if (p) { p.focus(); p.setSelectionRange(p.value.length, p.value.length); }
      const f = el.querySelector('input[data-filter]');
      if (f && focusF) { f.focus(); f.setSelectionRange(f.value.length, f.value.length); }
      void focusP; void keepScroll;
    }
    el.addEventListener('click', (ev) => {
      const t = ev.target.closest('[data-fold],[data-hoist],[data-menu],[data-open],[data-palette],[data-close-palette],[data-focus-toggle],[data-collapse-all],[data-secfold],[data-clear-filter],[data-up],[data-unhoist],[data-back],[data-fwd],[data-more]');
      if (!t) return;
      ev.preventDefault();
      const d = t.dataset;
      if (d.fold) return set({ type: 'fold', id: d.fold });
      if (d.hoist) return set({ type: 'hoist', id: d.hoist });
      if (d.menu != null) return set({ type: 'menu', i: +d.menu });
      if ('palette' in d) return set({ type: 'palette' });
      if ('closePalette' in d) return set({ type: 'closePalette' });
      if ('focusToggle' in d) return set({ type: 'focusToggle' });
      if ('collapseAll' in d) return set({ type: 'collapseAll' });
      if (d.secfold) return set({ type: 'secfold', sec: d.secfold });
      if ('clearFilter' in d) return set({ type: 'clearFilter' });
      if ('up' in d) return set({ type: 'up' });
      if ('unhoist' in d) return set({ type: 'unhoist' });
      if ('back' in d) return set({ type: 'back' });
      if ('fwd' in d) return set({ type: 'fwd' });
      if ('more' in d) return set({ type: 'more' });
      if (d.open) return set({ type: 'open', id: d.open, via: d.via || (t.closest('.row.flat') ? 'recent' : t.closest('.side') ? 'side' : 'page') });
    });
    el.addEventListener('input', (ev) => {
      if (ev.target.matches('[data-pq]')) set({ type: 'paletteQ', q: ev.target.value });
      else if (ev.target.matches('input[data-filter]')) set({ type: 'filter', q: ev.target.value });
    });
    document.addEventListener('keydown', (ev) => {
      const k = ev.key;
      if ((ev.ctrlKey || ev.metaKey) && (k === 'k' || k === 'K')) { ev.preventDefault(); return set({ type: 'palette' }); }
      if (s.palette) {
        const q = s.palette.q.toLowerCase(), hits = q ? D.rows.filter((r) => r.title.toLowerCase().includes(q)).slice(0, 8) : [];
        if (k === 'Escape') return set({ type: 'closePalette' });
        if (k === 'ArrowDown' || k === 'ArrowUp') { ev.preventDefault(); return set({ type: 'paletteSel', sel: Math.max(0, Math.min(hits.length - 1, s.palette.sel + (k === 'ArrowDown' ? 1 : -1))) }); }
        if (k === 'Enter' && hits[s.palette.sel]) return set({ type: 'open', id: hits[s.palette.sel].id, via: 'palette' });
        return;
      }
      const inFilter = ev.target.matches && ev.target.matches('input[data-filter]');
      if (mode === 'filter' && k === '/' && !inFilter) { ev.preventDefault(); const f = el.querySelector('input[data-filter]'); if (f) f.focus(); return; }
      if (inFilter && k === 'Escape') { ev.target.blur(); return set({ type: 'clearFilter' }); }
      if (inFilter && k === 'Enter') { const q = s.filter.toLowerCase(); const hit = D.rows.find((r) => r.title.toLowerCase().includes(q)); if (hit) set({ type: 'open', id: hit.id, via: 'filter' }); return; }
      if (ev.altKey && k === 'ArrowLeft') return set({ type: 'back' });
      if (ev.altKey && k === 'ArrowRight') return set({ type: 'fwd' });
      if (k === 'Escape' && s.menu != null) return set({ type: 'closePalette' });
    });
    draw();
    return { get state() { return s; }, set };
  }

  const api = { parse, initial, act, render, items, chain, mount, CSS, MODES, W, H, LISTH, ROW };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.NavProto = api;
})(typeof window !== 'undefined' ? window : globalThis);
