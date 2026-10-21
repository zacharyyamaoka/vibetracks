/* <vt-panel> · the panel: test results, live output and the processes behind them (2026-10-20; docs/peps/0007,
   "Processes").

   Zach, Oct 20: "When I run tests, I think it would be cool if a bottom panel popped up like in an IDE that showed the
   results, and potentially as you run different processes you would see them there." The reference is VS Code's Panel
   (and JetBrains' Run tool window); later the same day, "Or possibly you use the side panel style of Claude... maybe you
   can make mockups for both and other options." So the contents are built once and sit in one of three docks, switched
   live from the bottom-right Prototype drop-down (remembered in this browser; never a URL flag, his rule):

     V1 'panel'  VS Code's Panel: across the main area (never under the sidebar), a sash on its top edge, maximize and
                 close on the right, tabs TEST RESULTS · OUTPUT · PROCESSES with count badges. The default.
     V2 'side'   Claude Desktop's side panel: docked right, tabs Results · Output (+ picks the channel), maximize and
                 close, and a "Background tasks" card below: each process with its live elapsed time and a square stop,
                 the finished ones folded ("7 finished"). The side peek (vt-peek.js) opens ON TOP of it: the peek is the
                 drill-down from a row in it, its 45 % minimum width covers the panel (whose width is held under it), and
                 Esc or Back returns to the panel exactly as it was.
     V3 'pill'   a quiet status pill at the foot of the main area ("● Running · storybook · 0:42", "✓ 293 passed · 2 min
                 ago") that opens a compact popover with the same three tabs; a run start opens it only if you have
                 opened it before.

   VS CODE'S CONVENTIONS KEPT: Ctrl+J (⌘J) toggles it; it opens on a test run's start with the run's results in front
   (testing.openTesting: openOnTestStart) and never takes the keyboard from a field; the sash's height is remembered;
   maximize fills the main area; Output has a channel picker, follows the tail unless scrolled up or scroll-locked,
   renders ANSI colours, finds with Ctrl+F inside the panel and clears its view. Esc closes it only when it is the
   innermost layer (docs/peps/0006): a lightbox, a hover card, full screen, a maximized pivot, the side peek, a popover
   or the phone drawer close first.

   DATA (the page reaches the backend relative to itself, ../<url>)
     GET ../processes                 every process, newest first (vibetracks/home/processes.py): {id, kind, label,
                                      track, state, started_at, ended_at, log_url, results_url, cancel}
     GET ../<log_url>&offset=<n>      only what the log gained after byte n (X-Log-Start, X-Log-Size)
     GET ../<results_url>             vt-process-results/1: the finished suites with their tests, failing first, and
                                      the suite running now
     POST ../<cancel.route>           cancel.body (Stop)
   Every second while a process runs, else every VT.POLL_MS. A process kind the panel has never seen shows the same way:
   it names its own log, results and stop.

   KEEP-ALIVE: the element lives on <body>, outside #vt-home, so the home's whole-page re-render (every 10 s) and a
   navigation between tracks never touch it (same node, same scroll, same unfolded rows).

   API: VT.panel.mount({host, embed, source}) · open({tab, focus}) · close() · toggle({focus}) · setTab(tab) ·
   select(id) · setVariant('panel'|'side'|'pill') · runStarting() · runStarted({process}|{error}) · sync() · state().
   `source` replaces the network (Storybook): {processes(), results(record), log(record, offset)}. */
(function () {
  'use strict';
  const VT = (window.VT = window.VT || {});
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  VT.ui = VT.ui || {};

  const VARIANTS = { panel: 'V1 · VS Code panel', side: 'V2 · Claude side panel', pill: 'V3 · Status pill' };
  const TABS = { results: 'Test results', output: 'Output', processes: 'Processes' };
  const WORD = { queued: 'Queued', running: 'Running', passed: 'Passed', failed: 'Failed', cancelled: 'Cancelled' };
  const LIVE = (p) => p && (p.state === 'running' || p.state === 'queued');
  const H = { min: 120, def: 280, room: 80 };      // V1 height: VS Code's default third, never less than its title + 3 lines
  const W = { min: 320, def: 420 };                 // V2 width; never wider than the peek's minimum (45vw), which covers it
  const STORE = 'vt-panel';
  const ICON = {
    up: '<path d="M6 15l6-6 6 6"/>', down: '<path d="M6 9l6 6 6-6"/>', close: '<path d="M6 6l12 12M18 6L6 18"/>',
    expand: '<path d="M14 4h6v6M10 20H4v-6M20 4l-7 7M4 20l7-7"/>', collapse: '<path d="M4 14h6v6M20 10h-6V4M14 10l7-7M10 14l-7 7"/>',
    clear: '<path d="M4 6h16M4 12h9M4 18h5M15 14l6 6M21 14l-6 6"/>', search: '<circle cx="11" cy="11" r="6"/><path d="M20 20l-4.5-4.5"/>',
    lock: '<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
    unlock: '<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 7.6-1.7"/>',
    plus: '<path d="M12 5v14M5 12h14"/>', caret: '<path d="M9 6l6 6-6 6"/>', prev: '<path d="M12 19V5M5 12l7-7 7 7"/>',
    next: '<path d="M12 5v14M5 12l7 7 7-7"/>',
    stop: '<rect x="7" y="7" width="10" height="10" rx="1.5" fill="currentColor" stroke="none"/>',
  };
  const icon = (k) => `<svg class="i" viewBox="0 0 24 24" aria-hidden="true">${ICON[k]}</svg>`;

  // ------------------------------------------------------------------ what this viewer chose (localStorage, a convenience)
  // WHY 'side' by default: Zach picked V2, Claude Desktop's side panel, Oct 20 ("for muscle memory I like getting comfortable
  // with this AI-like interface... other things will go in that side panel"). V1 and V3 stay behind the Prototype switch.
  let S = { open: false, tab: 'results', h: H.def, w: W.def, max: false, variant: 'side', pillUsed: false, lock: false };
  try { S = Object.assign(S, JSON.parse(localStorage.getItem(STORE) || '{}') || {}); } catch (e) { /* private window */ }
  if (!VARIANTS[S.variant]) S.variant = 'side';
  if (!TABS[S.tab]) S.tab = 'results';
  const save = () => { try { localStorage.setItem(STORE, JSON.stringify(S)); } catch (e) { /* private window: this page only */ } };

  // ------------------------------------------------------------------ small words
  const secs = (s) => {
    if (s == null || !isFinite(s)) return '';
    s = Math.max(0, Math.round(s));
    if (s < 60) return `${s} s`;
    if (s < 3600) return `${Math.floor(s / 60)} m ${s % 60} s`;
    return `${Math.floor(s / 3600)} h ${Math.floor((s % 3600) / 60)} m`;
  };
  const clock = (s) => { s = Math.max(0, Math.round(s || 0)); const m = Math.floor(s / 60); return m >= 60 ? `${Math.floor(m / 60)}:${String(m % 60).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}` : `${m}:${String(s % 60).padStart(2, '0')}`; };
  const at = (iso) => { const t = Date.parse(iso || ''); return isNaN(t) ? '' : new Date(t).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }); };
  const ago = (iso) => (iso && VT.ago ? VT.ago(iso) : '');
  const elapsed = (p) => { const a = Date.parse(p.started_at || ''); const b = p.ended_at ? Date.parse(p.ended_at) : Date.now(); return isNaN(a) ? null : (b - a) / 1000; };
  const shortSha = (line) => { const m = /HEAD ([0-9a-f]{7,40})/.exec(line || ''); return m ? m[1].slice(0, 7) + (/\+ dirty/.test(line) ? ' + dirty' : '') : ''; };
  const dot = (state, extra = '') => `<span class="vpn-dot ${esc(state || 'unknown')}${extra}" role="img" aria-label="${esc(WORD[state] || state || 'unknown')}"></span>`;
  const tdot = (status) => dot(status === 'pass' ? 'passed' : status === 'skip' ? 'queued' : 'failed');

  // ------------------------------------------------------------------ the data source (the network, or a story's)
  // vt serve answers processes, the logs and the results locally (capability processes); Stop is POST act/stop with
  // this launch's token (VT.B.act). A story's `source` may give its own stop(); without one, Stop answers 501.
  const canStop = () => !!(M.source && M.source.canStop ? M.source.canStop() : VT.B && VT.B.can('stop'));
  const net = {
    async processes() {
      const r = await fetch('processes', { headers: { Accept: 'application/json' }, cache: 'no-store' });
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      return r.json();
    },
    async stop(p) { return VT.B.act('stop', (p.cancel && p.cancel.body) || { track: p.track, process: p.id }); },
    async results(p) {
      const r = await fetch(`../${p.results_url}`, { headers: { Accept: 'application/json' }, cache: 'no-store' });
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      return r.json();
    },
    async log(p, offset) {
      const r = await fetch(`../${p.log_url}${offset != null ? `&offset=${offset}` : ''}`, { cache: 'no-store' });
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      const bytes = new Uint8Array(await r.arrayBuffer());
      // WHY a fallback when the headers are missing: a proxy may drop X-* headers; without them the bytes start at the
      // offset asked for, which is right unless the backend skipped ahead (then the log only looks shorter)
      const start = Number(r.headers.get('X-Log-Start') ?? (offset || 0));
      return { start, size: Number(r.headers.get('X-Log-Size') ?? start + bytes.length), bytes };
    },
  };

  // ------------------------------------------------------------------ state
  const M = {
    el: null, host: null, embed: false, source: net, gen: 0,
    list: [], loaded: false, sel: null, results: {}, resultsKey: {}, starting: null, error: null,
    seen: new Set(), timer: null, busy: false, stopping: {},
    out: { id: null, offset: null, decoder: null, ansi: null, chars: 0, trimmed: false, reading: false, find: null },
    folds: {},      // results: suite run id -> open; `${run}:passed` -> open
    finishedOpen: null,
  };
  const selected = () => M.list.find((p) => p.id === M.sel) || null;

  // ------------------------------------------------------------------ the element
  class VtPanel extends HTMLElement {
    connectedCallback() { this.build(); }
    /** Its contents, once: called by mount() before the element is in a document (a story's frame is attached later). */
    build() {
      if (this._built) return;
      this._built = true;
      this.setAttribute('role', 'region');
      this.setAttribute('aria-label', 'Panel');
      this.dataset.testid = 'vt-panel';
      this.innerHTML = `<div class="vpn-sash" role="separator" aria-orientation="horizontal" aria-label="Resize the panel" tabindex="0" data-testid="vt-panel-sash" title="Drag to resize"></div>
        <button class="vpn-pill" data-pn="pill" data-testid="vt-panel-pill" aria-expanded="false"></button>
        <div class="vpn-box">
          <div class="vpn-head"><div class="vpn-tabs" role="tablist" aria-label="Panel" data-testid="vt-panel-tabs"></div>
            <button class="vpn-btn vpn-plus" data-pn="chanmenu" hidden title="Pick the output channel" aria-label="Pick the output channel" data-testid="vt-panel-plus">${icon('plus')}</button>
            <div class="vpn-tools" data-testid="vt-panel-tools"></div>
            <div class="vpn-acts"><button class="vpn-btn" data-pn="max" data-testid="vt-panel-max"></button>
              <button class="vpn-btn" data-pn="close" data-testid="vt-panel-close" title="Close Panel (Ctrl+J)" aria-label="Close the panel">${icon('close')}</button></div></div>
          <div class="vpn-body">
            <section class="vpn-pane" data-pane="results" role="tabpanel" aria-label="Test results" data-testid="vt-panel-results" tabindex="-1"></section>
            <section class="vpn-pane" data-pane="output" role="tabpanel" aria-label="Output" data-testid="vt-panel-output">
              <div class="vpn-find" hidden data-testid="vt-panel-find"><input type="text" aria-label="Find in the output" placeholder="Find" data-testid="vt-panel-find-input" spellcheck="false" autocomplete="off">
                <span class="vpn-find-n" data-testid="vt-panel-find-count">No results</span>
                <button class="vpn-btn sm" data-pn="findprev" title="Previous match (Shift+Enter)" aria-label="Previous match">${icon('prev')}</button>
                <button class="vpn-btn sm" data-pn="findnext" title="Next match (Enter)" aria-label="Next match">${icon('next')}</button>
                <button class="vpn-btn sm" data-pn="findclose" title="Close (Escape)" aria-label="Close find">${icon('close')}</button></div>
              <pre class="vpn-log" tabindex="0" data-testid="vt-panel-log" aria-label="Output log"></pre></section>
            <section class="vpn-pane" data-pane="processes" role="tabpanel" aria-label="Processes" data-testid="vt-panel-processes" tabindex="-1"></section>
          </div></div>`;
      this.addEventListener('click', onClick);
      this.addEventListener('change', onChange);
      this.addEventListener('input', onInput);
      this.addEventListener('keydown', onKey);
      this.querySelector('.vpn-log').addEventListener('scroll', onLogScroll);
      this.querySelector('.vpn-sash').addEventListener('pointerdown', sashDown);
      this.querySelector('.vpn-sash').addEventListener('keydown', sashKey);
      this.querySelector('.vpn-sash').addEventListener('dblclick', () => { if (dock() === 'side') S.w = W.def; else S.h = H.def; S.max = false; save(); layout(); });
    }
  }
  if (!customElements.get('vt-panel')) customElements.define('vt-panel', VtPanel);
  const $ = (sel) => M.el && M.el.querySelector(sel);
  const dock = () => S.variant;

  // ------------------------------------------------------------------ geometry
  // a frame not laid out yet (a story's, before it is attached) sets no limit; the ResizeObserver re-lays it out
  function maxH() { const room = M.embed ? M.host.clientHeight : innerHeight; return room ? Math.max(H.min, room - H.room) : Infinity; }
  function maxW() { const room = M.embed ? M.host.clientWidth : innerWidth; return room ? Math.max(W.min, Math.floor(room * 0.45)) : Infinity; }
  const clampH = (h) => Math.round(Math.min(maxH(), Math.max(H.min, h || H.def)));
  const clampW = (w) => Math.round(Math.min(maxW(), Math.max(W.min, w || W.def)));
  /** Where the main area starts: VS Code's panel spans the editor area, never the sidebar. */
  function mainLeft() {
    if (M.embed) return 0;
    const main = document.querySelector('#vt-home > .main, #vt-home main.main');
    const left = main ? Math.round(main.getBoundingClientRect().left) : 0;
    return Math.max(0, left);
  }
  function layout() {
    if (!M.el) return;
    const v = dock();
    const open = isOpen();
    M.el.dataset.dock = v;
    M.el.dataset.open = open ? '1' : '0';
    M.el.toggleAttribute('data-max', !!(S.max && open && v !== 'pill'));
    M.el.hidden = v !== 'pill' && !open;
    const h = clampH(S.h), w = clampW(S.w);
    M.el.style.setProperty('--vpn-left', `${mainLeft()}px`);
    M.el.style.setProperty('--vpn-h', `${h}px`);
    M.el.style.setProperty('--vpn-w', `${w}px`);
    const sash = $('.vpn-sash');
    sash.setAttribute('aria-orientation', v === 'side' ? 'vertical' : 'horizontal');
    sash.setAttribute('aria-valuemin', String(v === 'side' ? W.min : H.min));
    const most = v === 'side' ? maxW() : maxH();
    if (isFinite(most)) sash.setAttribute('aria-valuemax', String(most)); else sash.removeAttribute('aria-valuemax');
    sash.setAttribute('aria-valuenow', String(v === 'side' ? w : h));
    if (!M.embed) {
      // the page beside it makes room, as VS Code's editor shrinks (V1 below, V2 beside); the pill floats
      const html = document.documentElement;
      html.classList.toggle('vpn-open', open && v !== 'pill');
      html.classList.toggle('vpn-pop', open && v === 'pill');
      html.dataset.vpnDock = v;
      html.style.setProperty('--vpn-h', `${S.max ? 0 : h}px`);
      html.style.setProperty('--vpn-w', `${w}px`);
    }
  }

  // ------------------------------------------------------------------ open, close, tabs
  const isOpen = () => !!S.open;
  function open({ tab, focus = false } = {}) {
    if (tab && TABS[tab]) S.tab = tab;
    if (dock() === 'side' && S.tab === 'processes') S.tab = 'output';
    const was = S.open;
    S.open = true;
    if (dock() === 'pill') S.pillUsed = true;
    save();
    layout();
    if (!was && M.el) { M.el.classList.remove('vpn-enter'); void M.el.offsetWidth; M.el.classList.add('vpn-enter'); }
    paintAll();
    if (focus) focusTab();
    kick();
  }
  function close() {
    const inside = M.el && M.el.contains(document.activeElement);
    S.open = false;
    save();
    layout();
    paintChrome();
    if (inside && !M.embed) {
      // the keyboard goes back to the page (VS Code returns it to the editor)
      const main = document.querySelector('#vt-home main');
      if (main) { main.tabIndex = -1; main.focus({ preventScroll: true }); }
      else document.activeElement.blur();
    }
  }
  function toggle({ focus = false } = {}) { if (isOpen()) close(); else open({ focus }); }
  function setTab(tab) {
    if (!TABS[tab] || (dock() === 'side' && tab === 'processes')) return;
    S.tab = tab;
    save();
    paintAll();
    kick();
  }
  function focusTab() {
    const b = M.el && M.el.querySelector('.vpn-tab[aria-selected="true"]');
    if (b) b.focus({ preventScroll: true });
  }
  function tabsFor() { return dock() === 'side' ? ['results', 'output'] : ['results', 'output', 'processes']; }

  // ------------------------------------------------------------------ badges (VS Code's: a count beside the title)
  function badge(tab) {
    const p = selected();
    if (tab === 'results') {
      const r = p && M.results[p.id];
      const failed = r ? (r.totals || {}).failed || 0 : 0;
      return failed ? { n: failed, title: `${failed} failing in this run`, warn: true } : null;
    }
    if (tab === 'output') return M.list.filter((x) => x.log_url).length ? { n: M.list.filter((x) => x.log_url).length, title: 'channels' } : null;
    const live = M.list.filter(LIVE).length;
    return live ? { n: live, title: `${live} running` } : (M.list.length ? { n: M.list.length, title: 'processes', quiet: true } : null);
  }

  function paintChrome() {
    if (!M.el) return;
    const v = dock();
    const tabs = tabsFor();
    if (!tabs.includes(S.tab)) S.tab = tabs[0];
    // WHY keyed: the panel repaints every second while a run goes; replacing a focused tab or an open <select> would
    // take the keyboard or close the list under the cursor
    const tabKey = JSON.stringify([v, S.tab, tabs.map(badge)]);
    const strip = $('.vpn-tabs');
    if (strip.dataset.key !== tabKey) {
      const hadFocus = M.el.contains(document.activeElement) && document.activeElement.classList.contains('vpn-tab');
      strip.dataset.key = tabKey;
      strip.innerHTML = tabs.map((k) => {
        const on = k === S.tab;
        const b = badge(k);
        const name = v === 'panel' ? TABS[k].toUpperCase() : (k === 'results' ? 'Results' : TABS[k]);
        return `<button class="vpn-tab${on ? ' on' : ''}" role="tab" aria-selected="${on}" tabindex="${on ? 0 : -1}" data-pn="tab" data-tab="${k}" data-testid="vt-panel-tab-${k}">${esc(name)}`
          + `${b ? `<span class="vpn-badge${b.warn ? ' warn' : ''}${b.quiet ? ' quiet' : ''}" title="${esc(b.title)}" data-testid="vt-panel-badge-${k}">${b.n}</span>` : ''}</button>`;
      }).join('');
      if (hadFocus) focusTab();
    }
    // V2: Claude's "Terminal +", the + beside the last tab (Output) that picks the channel
    $('.vpn-plus').hidden = v !== 'side';
    const max = $('[data-pn="max"]');
    const maxed = !!S.max;
    max.innerHTML = icon(v === 'side' ? (maxed ? 'collapse' : 'expand') : (maxed ? 'down' : 'up'));
    max.title = maxed ? 'Restore Panel Size' : 'Maximize Panel Size';
    max.setAttribute('aria-label', max.title);
    max.setAttribute('aria-pressed', String(maxed));
    max.hidden = v === 'pill';
    M.el.querySelectorAll('.vpn-pane').forEach((s) => { s.hidden = v === 'side' && s.dataset.pane === 'processes' ? false : s.dataset.pane !== S.tab; });
    // V2's Background tasks card is the processes pane, always shown below the tab's pane
    M.el.classList.toggle('vpn-cards', v === 'side');
    paintTools();
    paintPill();
  }
  function paintTools() {
    const tools = $('.vpn-tools');
    const chans = M.list.filter((p) => p.log_url);
    const key = JSON.stringify([S.tab, M.sel, S.lock, S.tab === 'output' ? chans.map((p) => [p.id, p.label, LIVE(p)]) : selected() && selected().label]);
    if (tools.dataset.key === key) return;
    tools.dataset.key = key;
    if (S.tab !== 'output') { tools.innerHTML = S.tab === 'results' && selected() ? `<span class="vpn-meta" data-testid="vt-panel-results-meta">${esc(selected().label || '')}</span>` : ''; return; }
    const opts = chans.map((p) => `<option value="${esc(p.id)}"${p.id === M.sel ? ' selected' : ''}>${esc(p.label || p.id)} · ${esc(at(p.started_at))}${LIVE(p) ? ' · running' : ''}</option>`).join('');
    tools.innerHTML = `<select class="vpn-chan" data-pn="chan" aria-label="Output channel" data-testid="vt-panel-channel"${chans.length ? '' : ' disabled'}>${opts || '<option>No output yet</option>'}</select>`
      + `<button class="vpn-btn" data-pn="find" title="Find (Ctrl+F)" aria-label="Find in the output" data-testid="vt-panel-find-btn">${icon('search')}</button>`
      + `<button class="vpn-btn${S.lock ? ' on' : ''}" data-pn="lock" aria-pressed="${!!S.lock}" title="${S.lock ? 'Turn Auto Scrolling On' : 'Turn Auto Scrolling Off'}" aria-label="${S.lock ? 'Turn auto scrolling on' : 'Turn auto scrolling off'}" data-testid="vt-panel-lock">${icon(S.lock ? 'lock' : 'unlock')}</button>`
      + `<button class="vpn-btn" data-pn="clear" title="Clear Output" aria-label="Clear the output view" data-testid="vt-panel-clear">${icon('clear')}</button>`;
  }
  /** V3's pill: the newest live process, else the last run's numbers. */
  function paintPill() {
    const pill = $('.vpn-pill');
    if (!pill) return;
    const live = M.list.find(LIVE);
    const p = live || selected() || M.list[0];
    const r = p && M.results[p.id];
    let text, state;
    if (M.starting && !live) { state = 'queued'; text = 'Starting a run…'; }
    else if (!p) { state = 'none'; text = 'No runs yet'; }
    else if (LIVE(p)) {
      const suite = (p.progress && p.progress.suite) || (p.suites || []).join(', ');
      state = 'running'; text = `Running · ${suite || p.label} · ${clock(elapsed(p))}`;
    } else {
      const t = r ? r.totals || {} : (p.progress || {});
      state = p.state;
      text = p.state === 'cancelled' ? `Cancelled · ${ago(p.ended_at)}`
        : `${t.passed || 0} passed${t.failed ? ` · ${t.failed} failed` : ''} · ${ago(p.ended_at) || ago(p.started_at)}`;
    }
    pill.innerHTML = `${dot(state)}<span class="vpn-pill-t">${esc(text)}</span>`;
    pill.dataset.state = state;
    pill.title = p ? `${p.label} · ${WORD[p.state] || p.state} · Ctrl+J` : 'Test results and output · Ctrl+J';
    pill.setAttribute('aria-expanded', String(isOpen()));
    pill.setAttribute('aria-label', `${text}. ${isOpen() ? 'Close' : 'Open'} the panel`);
  }

  // ------------------------------------------------------------------ Test results
  function paintResults() {
    const pane = $('[data-pane="results"]');
    if (!pane) return;
    const p = selected();
    const r = p && M.results[p.id];
    const key = JSON.stringify([p && p.id, p && p.state, M.starting, r && [r.totals, r.running, (r.suites || []).length, (r.process || {}).progress],
      M.folds, p && LIVE(p) ? Math.floor((elapsed(p) || 0)) : 0]);
    if (pane.dataset.key === key) return;
    pane.dataset.key = key;
    const keep = pane.scrollTop;
    pane.innerHTML = resultsBody(p, r);
    pane.scrollTop = keep;
  }
  function resultsBody(p, r) {
    if (M.starting && (!p || !LIVE(p))) return `<p class="vpn-empty" data-testid="vt-panel-starting">${dot('queued')}Starting the run…</p>`;
    if (!p) return `<p class="vpn-empty" data-testid="vt-panel-noruns">${M.error ? `The processes could not be read: ${esc(M.error)}` : 'No test run yet. Re-run a node on a track\'s Spec tab and its results show here.'}</p>`;
    const t = (r && r.totals) || {};
    const live = LIVE(p);
    const prog = p.progress || {};
    const sha = shortSha((r && r.head_line) || p.head_line);
    // live counts come a suite at a time (the runner writes them as each suite ends); before that, it says so
    const sum = live
      ? `<span data-testid="vt-panel-live">${(prog.done || []).length ? `${prog.passed || 0} passed · ${prog.failed || 0} failed so far` : 'first suite running'}</span>`
      : `<span data-testid="vt-panel-counts">${t.passed || 0} passed · ${t.failed || 0} failed${t.skipped ? ` · ${t.skipped} skipped` : ''}</span>`;
    const head = `<div class="vpn-rhead" data-testid="vt-panel-rhead" data-state="${esc(p.state)}">${dot(p.state)}<b>${esc(WORD[p.state] || p.state)}</b>`
      + `<span class="vpn-rlabel">${esc(p.label || p.id)}</span>${sum}`
      + `${sha ? `<span class="vpn-sha" data-testid="vt-panel-sha" title="${esc((r && r.head_line) || p.head_line || '')}">HEAD ${esc(sha)}</span>` : ''}`
      + `<span class="vpn-dur" title="${esc(p.started_at || '')}">${live ? `running · ${esc(clock(elapsed(p)))}` : esc(secs(elapsed(p)))}</span></div>`;
    const lines = [];
    if (p.note) lines.push(`<p class="vpn-note">${esc(p.note)}</p>`);
    for (const s of (r && r.suites) || []) lines.push(suiteBlock(p, s));
    if (r && r.running) lines.push(`<div class="vpn-srow running" data-testid="vt-panel-running">${dot('running')}<b>${esc(r.running.title || r.running.suite)}</b><span class="vpn-dur">running · ${esc(clock((Date.now() - Date.parse(r.running.started_at)) / 1000))}</span></div>`);
    for (const s of (r && r.pending) || []) lines.push(`<div class="vpn-srow pending">${dot('queued')}<span>${esc(s)}</span><span class="vpn-dur">waiting</span></div>`);
    if (!r) lines.push('<p class="vpn-empty">Reading the results…</p>');
    else if (!r.suites.length && !r.running && !live) lines.push(`<p class="vpn-empty">${p.state === 'cancelled' ? 'Stopped before a suite finished: no results. Its partial output is in Output.' : 'No suite finished.'}</p>`);
    return head + `<div class="vpn-tree" data-testid="vt-panel-tree">${lines.join('')}</div>`;
  }
  function suiteBlock(p, s) {
    const m = s.metrics || {};
    const failing = s.tests.filter((x) => x.status === 'fail' || x.status === 'error');
    const skipped = s.tests.filter((x) => x.status === 'skip');
    const passed = s.tests.filter((x) => x.status === 'pass');
    const open = M.folds[s.run_id] !== false;
    const passOpen = !!M.folds[`${s.run_id}:passed`];
    const state = m.failed ? 'failed' : 'passed';
    const head = `<div class="vpn-srow" data-testid="vt-panel-suite" data-suite="${esc(s.suite)}" data-state="${state}">`
      + `<button class="vpn-tw${open ? ' open' : ''}" data-pn="fold" data-fold="${esc(s.run_id)}" aria-expanded="${open}" aria-label="${open ? 'Fold' : 'Unfold'} ${esc(s.title)}">${icon('caret')}</button>${dot(state)}`
      + `<b>${esc(s.title)}</b><span class="vpn-n${m.failed ? ' fail' : ''}" title="${m.passed} of ${m.run} passed">${m.passed || 0}/${m.run || 0}</span>`
      + `${s.problem ? `<span class="vpn-prob" title="${esc(s.problem)}">${esc(s.problem)}</span>` : ''}<span class="vpn-dur">${esc(secs(m.duration_s))}</span></div>`;
    if (!open) return head;
    const rows = failing.concat(skipped).map((x) => testRow(p, x, 2));
    if (passed.length) {
      rows.push(`<div class="vpn-srow sub"><button class="vpn-tw${passOpen ? ' open' : ''}" data-pn="fold" data-fold="${esc(s.run_id)}:passed" aria-expanded="${passOpen}" aria-label="${passOpen ? 'Fold' : 'Unfold'} the passed tests">${icon('caret')}</button>${dot('passed')}<span data-testid="vt-panel-passed-fold">${passed.length} passed</span></div>`);
      if (passOpen) rows.push(...passed.map((x) => testRow(p, x, 3)));
    }
    return head + rows.join('');
  }
  function testRow(p, x, level) {
    const where = x.file ? `${String(x.file).split('/').pop()}${x.line ? ':' + x.line : ''}` : '';
    const msg = x.message ? String(x.message).trim().split('\n').filter(Boolean).pop() : '';
    return `<button class="vpn-test lv${level}" data-pn="test" data-check="${esc(x.id)}" data-track="${esc(p.track)}" data-status="${esc(x.status)}" data-testid="vt-panel-test" title="${esc(x.title)}${where ? ' · ' + esc(where) : ''} · open">`
      + `${tdot(x.status)}<span class="vpn-tt">${esc(x.title)}</span>${msg && x.status !== 'pass' ? `<span class="vpn-msg">${esc(msg)}</span>` : ''}`
      + `<span class="vpn-where">${esc(where)}</span><span class="vpn-dur">${x.duration_s == null ? '' : x.duration_s < 1 ? `${Math.round(x.duration_s * 1000)} ms` : esc(secs(x.duration_s))}</span></button>`;
  }
  /** A test opens its side peek on its track's Spec tab (spec.js), the same peek the tree opens. */
  function openCheck(track, id) {
    if (!track || !id) return;
    if (VT.route && VT.route.name === 'track' && VT.route.id === track && VT.peek) { VT.peek.open([{ type: 'check', id }]); return; }
    const params = new URLSearchParams();
    params.set('tab', 'spec');
    params.set('peek', `check:${encodeURIComponent(id)}`);
    location.hash = `#/track/${encodeURIComponent(track)}?${params.toString()}`;
  }

  // ------------------------------------------------------------------ Processes (V2: the Background tasks card)
  function paintProcesses() {
    const pane = $('[data-pane="processes"]');
    if (!pane) return;
    const side = dock() === 'side';
    const live = M.list.filter(LIVE);
    const done = M.list.filter((p) => !LIVE(p));
    const openDone = M.finishedOpen == null ? !side : M.finishedOpen;
    const key = JSON.stringify([side, openDone, M.sel, M.stopping, M.list.map((p) => [p.id, p.state, LIVE(p) ? Math.floor(elapsed(p) || 0) : 0, p.progress && p.progress.suite])]);
    if (pane.dataset.key === key) return;
    pane.dataset.key = key;
    const keep = pane.scrollTop;
    const row = (p) => {
      const stopping = !!M.stopping[p.id];
      // Stop only where the bundle grants it (vt serve names act/stop in `cancel`): absent otherwise, never greyed
      const stop = LIVE(p) && p.cancel && canStop() ? `<button class="vpn-stop" data-pn="stop" data-id="${esc(p.id)}" data-testid="vt-panel-stop" title="Stop" aria-label="Stop ${esc(p.label)}"${stopping ? ' disabled' : ''}>${icon('stop')}${side ? '' : `<span>${stopping ? 'Stopping…' : 'Stop'}</span>`}</button>` : '';
      const time = LIVE(p) ? clock(elapsed(p)) : secs(elapsed(p));
      // WHY the row's text is one button and Stop its sibling: a control inside a clickable row is a nested control
      return `<div class="vpn-proc${p.id === M.sel ? ' sel' : ''}" data-id="${esc(p.id)}" data-state="${esc(p.state)}" data-testid="vt-panel-proc">`
        + `<button class="vpn-pmain" data-pn="proc" data-id="${esc(p.id)}" aria-current="${p.id === M.sel}" title="${esc(`${p.label} · ${WORD[p.state] || p.state}${p.note ? ' · ' + p.note : ''} · show its output`)}">`
        + `${dot(p.state)}<span class="vpn-pl">${esc(p.label || p.id)}</span>`
        + `${LIVE(p) && p.progress && p.progress.suite ? `<span class="vpn-pnow">${esc(p.progress.suite)}</span>` : ''}`
        + `<span class="vpn-pword">${esc(stopping ? 'Stopping…' : WORD[p.state] || p.state)}</span>`
        + `<span class="vpn-pat" title="${esc(p.started_at || '')}">${esc(at(p.started_at))}</span>`
        + `<span class="vpn-dur" data-testid="vt-panel-proc-time">${esc(time)}</span></button>${stop}</div>`;
    };
    if (!M.list.length) {
      pane.innerHTML = `${side ? '<div class="vpn-card-h">Background tasks</div>' : ''}<p class="vpn-empty">${M.loaded ? 'Nothing has run yet.' : 'Reading…'}</p>`;
    } else {
      pane.innerHTML = `${side ? `<div class="vpn-card-h">Background tasks${live.length ? ` <span class="vpn-badge">${live.length}</span>` : ''}</div>` : ''}`
        + `<div class="vpn-procs">${live.map(row).join('')}`
        + `${done.length ? `<button class="vpn-fold" data-pn="finished" aria-expanded="${openDone}" data-testid="vt-panel-finished">${icon('caret')}${done.length} finished</button>${openDone ? done.map(row).join('') : ''}` : ''}</div>`;
    }
    pane.scrollTop = keep;
  }

  // ------------------------------------------------------------------ Output
  let ansiLoad = null;
  function ansiReady() {
    if (!ansiLoad) {
      // WHY import(): ansi_up is an ES module and this is a classic script; it is fetched the first time a log shows
      ansiLoad = import('./vendor/ansi_up/ansi_up.js').then((m) => m.AnsiUp).catch(() => null);
    }
    return ansiLoad;
  }
  const STRIP = /\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(\x07|\x1b\\)/g;
  const CAP = 1500000;   // characters kept in the view; older output is dropped from the top
  function resetOutput(id) {
    const o = M.out;
    o.id = id; o.offset = null; o.decoder = new TextDecoder('utf-8'); o.ansi = null; o.chars = 0; o.trimmed = false; o.follow = true;
    const pre = $('.vpn-log');
    if (pre) pre.textContent = '';
    if (o.find) runFind();
  }
  function append(text) {
    const o = M.out;
    const pre = $('.vpn-log');
    if (!pre || !text) return;
    text = text.replace(/\r\n/g, '\n').replace(/\r(?!\n)/g, '\n');
    const html = o.ansi ? o.ansi.ansi_to_html(text) : esc(text.replace(STRIP, ''));
    const follow = !S.lock && o.follow;
    const chunk = document.createElement('span');
    chunk.className = 'vpn-chunk';
    chunk.innerHTML = html;
    chunk.querySelectorAll('a[href]').forEach((a) => { a.target = '_blank'; a.rel = 'noopener noreferrer'; });
    pre.appendChild(chunk);
    o.chars += text.length;
    while (o.chars > CAP && pre.firstChild && pre.firstChild !== chunk) {
      o.chars -= pre.firstChild.textContent.length;
      pre.firstChild.remove();
      o.trimmed = true;
    }
    if (o.trimmed && !(pre.firstChild && pre.firstChild.classList && pre.firstChild.classList.contains('vpn-trim'))) pre.insertAdjacentHTML('afterbegin', '<span class="vpn-trim">… earlier output is not shown</span>\n');
    if (follow) pre.scrollTop = pre.scrollHeight;
    if (o.find) runFind(true);
  }
  function onLogScroll() {
    // VS Code's smart scroll: scrolled up, the view stops following; back at the bottom, it follows again
    const pre = $('.vpn-log');
    M.out.follow = pre.scrollHeight - pre.scrollTop - pre.clientHeight < 8;
  }
  async function readLog() {
    const p = selected();
    const o = M.out;
    if (!p || !p.log_url) { if (o.id !== null) resetOutput(null); return; }
    if (o.id !== p.id) resetOutput(p.id);
    if (o.reading) return;
    o.reading = true;
    try {
      const Ansi = await ansiReady();
      if (o.id !== p.id) return;
      if (!o.ansi && Ansi) { o.ansi = new Ansi(); o.ansi.use_classes = true; }
      for (let i = 0; i < 8; i++) {           // a long backlog arrives in a few reads, then the next poll continues
        const got = await M.source.log(p, o.offset);
        if (o.id !== p.id) return;
        if (o.offset != null && got.start !== o.offset) {
          // the backend skipped ahead (more than it sends at once) or the file was replaced: say so, keep going
          if (got.start === 0) resetOutput(p.id);
          else append('\n… output skipped …\n');
        }
        const text = o.decoder.decode(got.bytes, { stream: true });
        o.offset = got.start + got.bytes.length;
        append(text);
        if (o.offset >= got.size || !got.bytes.length) break;
      }
    } catch (e) {
      if (o.offset == null) { const pre = $('.vpn-log'); if (pre) pre.textContent = `The output could not be read: ${e && e.message ? e.message : e}`; }
    } finally {
      o.reading = false;
    }
  }

  // find: the browser's Custom Highlight API over the log's text (no markup is changed); the count says where you are
  function findOpen() {
    if (S.tab !== 'output') setTab('output');
    const box = $('.vpn-find');
    box.hidden = false;
    M.out.find = M.out.find || { q: '', i: 0, ranges: [] };
    const input = box.querySelector('input');
    input.focus();
    input.select();
    runFind();
  }
  function findClose() {
    const box = $('.vpn-find');
    if (box) box.hidden = true;
    M.out.find = null;
    if (window.CSS && CSS.highlights) { CSS.highlights.delete('vpn-find'); CSS.highlights.delete('vpn-find-cur'); }
    const pre = $('.vpn-log');
    if (pre) pre.focus({ preventScroll: true });
  }
  function runFind(keepIndex) {
    const f = M.out.find;
    if (!f) return;
    const q = ($('.vpn-find input').value || '').toLowerCase();
    f.q = q;
    f.ranges = [];
    const pre = $('.vpn-log');
    if (q) {
      const walker = document.createTreeWalker(pre, NodeFilter.SHOW_TEXT);
      for (let n = walker.nextNode(); n; n = walker.nextNode()) {
        const text = n.nodeValue.toLowerCase();
        for (let i = text.indexOf(q); i >= 0; i = text.indexOf(q, i + q.length)) {
          const r = document.createRange();
          r.setStart(n, i);
          r.setEnd(n, i + q.length);
          f.ranges.push(r);
        }
      }
    }
    if (!keepIndex) f.i = 0;
    f.i = Math.min(f.i, Math.max(0, f.ranges.length - 1));
    showFind(!keepIndex);
  }
  function showFind(scroll) {
    const f = M.out.find;
    const n = $('.vpn-find-n');
    n.textContent = f.q ? (f.ranges.length ? `${f.i + 1} of ${f.ranges.length}` : 'No results') : 'No results';
    if (window.CSS && CSS.highlights && typeof Highlight === 'function') {
      CSS.highlights.set('vpn-find', new Highlight(...f.ranges));
      if (f.ranges[f.i]) CSS.highlights.set('vpn-find-cur', new Highlight(f.ranges[f.i])); else CSS.highlights.delete('vpn-find-cur');
    }
    const cur = f.ranges[f.i];
    if (scroll && cur) {
      const pre = $('.vpn-log');
      const box = cur.getBoundingClientRect(), view = pre.getBoundingClientRect();
      if (box.top < view.top || box.bottom > view.bottom) pre.scrollTop += box.top - view.top - pre.clientHeight / 2;
      M.out.follow = false;
    }
  }
  function findStep(d) {
    const f = M.out.find;
    if (!f || !f.ranges.length) return;
    f.i = (f.i + d + f.ranges.length) % f.ranges.length;
    showFind(true);
  }

  // ------------------------------------------------------------------ events inside the panel
  function onClick(ev) {
    const b = ev.target.closest('[data-pn]');
    if (!b || !M.el.contains(b)) return;
    const what = b.dataset.pn;
    if (what === 'chanmenu') { ev.stopPropagation(); setTab('output'); const s = $('.vpn-chan'); if (s) { s.focus(); if (s.showPicker) try { s.showPicker(); } catch (e) { /* not from this gesture */ } } return; }
    if (what === 'tab') { setTab(b.dataset.tab); return; }
    if (what === 'close') { close(); return; }
    if (what === 'max') { S.max = !S.max; save(); layout(); paintChrome(); return; }
    if (what === 'pill') { toggle(); return; }
    if (what === 'fold') { const k = b.dataset.fold; M.folds[k] = k.endsWith(':passed') ? !M.folds[k] : M.folds[k] === false; paintResults(); return; }
    if (what === 'finished') { M.finishedOpen = !(M.finishedOpen == null ? dock() !== 'side' : M.finishedOpen); paintProcesses(); return; }
    if (what === 'test') { openCheck(b.dataset.track, b.dataset.check); return; }
    if (what === 'stop') { ev.stopPropagation(); stop(b.dataset.id); return; }
    if (what === 'proc') { select(b.dataset.id); if (dock() !== 'side') setTab('output'); return; }
    if (what === 'find') { findOpen(); return; }
    if (what === 'findclose') { findClose(); return; }
    if (what === 'findnext') { findStep(1); return; }
    if (what === 'findprev') { findStep(-1); return; }
    if (what === 'lock') { S.lock = !S.lock; save(); paintTools(); $('[data-pn="lock"]').focus(); if (!S.lock) { const pre = $('.vpn-log'); pre.scrollTop = pre.scrollHeight; M.out.follow = true; } return; }
    if (what === 'clear') { const pre = $('.vpn-log'); pre.textContent = ''; M.out.chars = 0; M.out.trimmed = false; if (M.out.find) runFind(); return; }
  }
  function onChange(ev) {
    if (ev.target.matches('.vpn-chan')) select(ev.target.value);
  }
  function onInput(ev) {
    if (ev.target.closest('.vpn-find')) runFind();
  }
  function onKey(ev) {
    if (ev.target.closest('.vpn-find') && ev.key === 'Enter') { ev.preventDefault(); findStep(ev.shiftKey ? -1 : 1); return; }
    if (ev.target.closest('.vpn-find') && ev.key === 'Escape') { ev.preventDefault(); ev.stopPropagation(); findClose(); return; }
    if (ev.target.matches('.vpn-tab') && (ev.key === 'ArrowLeft' || ev.key === 'ArrowRight' || ev.key === 'Home' || ev.key === 'End')) {
      const tabs = tabsFor();
      const i = tabs.indexOf(S.tab);
      const next = ev.key === 'Home' ? 0 : ev.key === 'End' ? tabs.length - 1 : (i + (ev.key === 'ArrowRight' ? 1 : -1) + tabs.length) % tabs.length;
      ev.preventDefault();
      setTab(tabs[next]);
      focusTab();
    }
  }

  // ------------------------------------------------------------------ the sash: native pointer events
  let drag = null;
  function sashDown(ev) {
    if (ev.button !== 0 || dock() === 'pill') return;
    ev.preventDefault();
    const side = dock() === 'side';
    drag = { side, from: side ? ev.clientX : ev.clientY, start: side ? clampW(S.w) : (S.max ? maxH() : clampH(S.h)), id: ev.pointerId };
    try { ev.target.setPointerCapture(ev.pointerId); } catch (e) { /* a synthetic pointer (a test) has none */ }
    document.documentElement.classList.add(side ? 'vpn-dragging-x' : 'vpn-dragging-y');
    ev.target.addEventListener('pointermove', sashMove);
    ev.target.addEventListener('pointerup', sashUp);
    ev.target.addEventListener('pointercancel', sashUp);
  }
  function sashMove(ev) {
    if (!drag) return;
    if (drag.side) S.w = clampW(drag.start + (drag.from - ev.clientX));
    else { S.h = clampH(drag.start + (drag.from - ev.clientY)); S.max = false; }
    layout();
  }
  function sashUp(ev) {
    if (!drag) return;
    drag = null;
    ev.target.removeEventListener('pointermove', sashMove);
    ev.target.removeEventListener('pointerup', sashUp);
    ev.target.removeEventListener('pointercancel', sashUp);
    document.documentElement.classList.remove('vpn-dragging-x', 'vpn-dragging-y');
    save();
  }
  function sashKey(ev) {
    const side = dock() === 'side';
    const k = ev.key;
    const grow = side ? k === 'ArrowLeft' : k === 'ArrowUp';
    const shrink = side ? k === 'ArrowRight' : k === 'ArrowDown';
    if (!grow && !shrink) return;
    ev.preventDefault();
    const step = ev.shiftKey ? 64 : 16;
    if (side) S.w = clampW(clampW(S.w) + (grow ? step : -step));
    else { S.h = clampH(clampH(S.h) + (grow ? step : -step)); S.max = false; }
    save();
    layout();
  }

  // ------------------------------------------------------------------ select, stop, runs
  function select(id) {
    if (!id || id === M.sel) { paintAll(); return; }
    M.sel = id;
    paintAll();
    kick();
  }
  async function stop(id) {
    const p = M.list.find((x) => x.id === id);
    if (!p || !p.cancel || M.stopping[id] || !canStop()) return;
    M.stopping[id] = Date.now();
    paintProcesses();
    try {
      const r = await M.source.stop(p);
      if (!r.ok && r.status !== 409) { if (VT.toast) VT.toast(`Stop refused: ${(r.body && r.body.error) || 'HTTP ' + r.status}`); delete M.stopping[id]; }
    } catch (e) {
      delete M.stopping[id];
      if (VT.toast) VT.toast(`Stop failed: ${e && e.message ? e.message : e}`);
    }
    kick();
  }
  /** A Re-run was clicked (spec.js): VS Code opens the Test Results view at a test run's start. Never takes focus. */
  function runStarting() {
    M.starting = Date.now();
    if (dock() !== 'pill' || S.pillUsed) open({ tab: 'results' });
    else paintAll();
  }
  /** The POST answered: follow its process (or stop saying "starting" when it was refused). */
  function runStarted({ process, error } = {}) {
    if (process) { M.sel = process; M.seen.add(process); }
    if (error || !process) M.starting = null;
    paintAll();
    kick();
  }

  // ------------------------------------------------------------------ the poll
  function paintAll() {
    if (!M.el) return;
    paintChrome();
    paintResults();
    paintProcesses();
  }
  function kick() { clearTimeout(M.timer); M.timer = setTimeout(tick, 0); }
  async function tick() {
    clearTimeout(M.timer);
    if (M.busy) { M.timer = setTimeout(tick, 250); return; }
    M.busy = true;
    const gen = M.gen;
    try {
      let list = [];
      try { list = await M.source.processes(); M.error = null; } catch (e) { M.error = e && e.message ? e.message : String(e); list = M.list; }
      if (gen !== M.gen) return;          // remounted (a story) while this read was out: its answer is someone else's
      list = Array.isArray(list) ? list : [];
      const first = !M.loaded;
      M.list = list;
      M.loaded = true;
      for (const id of Object.keys(M.stopping)) { const p = list.find((x) => x.id === id); if (!p || !LIVE(p) || Date.now() - M.stopping[id] > 30000) delete M.stopping[id]; }
      // a run that started since the last read (here, another tab or a terminal) opens the panel, as VS Code does
      const fresh = list.filter((p) => LIVE(p) && !M.seen.has(p.id));
      list.forEach((p) => M.seen.add(p.id));
      if (M.starting && (list.some((p) => p.id === M.sel && LIVE(p)) || Date.now() - M.starting > 20000)) M.starting = null;
      if (!first && fresh.length) {
        M.sel = fresh[0].id;
        M.starting = null;
        if (!isOpen() && (dock() !== 'pill' || S.pillUsed)) open({ tab: 'results' });
        else if (isOpen()) { S.tab = 'results'; save(); }
      }
      if (!M.sel || !list.some((p) => p.id === M.sel)) M.sel = list.length ? (list.find(LIVE) || list[0]).id : null;
      const p = selected();
      if (p && p.results_url && (isOpen() || dock() === 'pill')) {
        const r = M.results[p.id];
        const doneKey = `${p.state}:${(p.run_ids || []).length}:${p.progress ? p.progress.suite : ''}`;
        if (!r || LIVE(p) || M.resultsKey[p.id] !== doneKey) {
          try { const got = await M.source.results(p); if (gen !== M.gen) return; M.results[p.id] = got; M.resultsKey[p.id] = doneKey; } catch (e) { /* the next tick tries again */ }
        }
      }
      paintAll();
      if (isOpen() && S.tab === 'output') await readLog();
    } finally {
      if (gen === M.gen) M.busy = false;
    }
    if (gen !== M.gen) return;
    const live = M.list.some(LIVE) || M.starting;
    M.timer = setTimeout(tick, live ? 1000 : (VT.POLL_MS || 10000));
  }

  // ------------------------------------------------------------------ the Prototype drop-down (temporary, bottom-right)
  // WHY merged into the sidebar lane's switch when it is there: one bottom-right box above the Stable/Preview chip, two
  // selects (the dispatcher, Oct 20); alone, it is its own box in the same place.
  function protoBox() {
    if (M.embed || document.querySelector('[data-testid="vt-panel-variant-select"]')) return;
    let box = document.querySelector('[data-testid="vt-side-variant"]');
    if (!box) {
      box = document.createElement('div');
      box.className = 'vt-variant';
      box.dataset.testid = 'vt-proto';
      document.body.appendChild(box);
    }
    box.classList.add('vt-proto');
    box.title = 'Temporary: prototypes over the same data, remembered in this browser.';
    box.insertAdjacentHTML('afterbegin', '<span class="vt-proto-h">Prototype</span>');
    box.insertAdjacentHTML('beforeend', `<label><span>Panel</span><select data-testid="vt-panel-variant-select" aria-label="Panel prototype">${Object.entries(VARIANTS)
      .map(([k, name]) => `<option value="${k}"${k === S.variant ? ' selected' : ''}>${esc(name)}</option>`).join('')}</select></label>`);
    box.querySelector('[data-testid="vt-panel-variant-select"]').addEventListener('change', (ev) => setVariant(ev.target.value));
  }
  function setVariant(v) {
    if (!VARIANTS[v]) return;
    S.variant = v;
    S.max = false;
    save();
    const sel = document.querySelector('[data-testid="vt-panel-variant-select"]');
    if (sel && sel.value !== v) sel.value = v;
    if (M.el) M.el.querySelectorAll('[data-key]').forEach((x) => { delete x.dataset.key; });
    layout();
    paintAll();
    kick();
  }

  // ------------------------------------------------------------------ mount and the page's keys
  function mount({ host = document.body, embed = false, source = null } = {}) {
    if (M.el) M.el.remove();
    clearTimeout(M.timer);
    M.gen += 1;
    M.busy = false;
    M.host = host; M.embed = !!embed; M.source = source || net;
    M.list = []; M.loaded = false; M.sel = null; M.results = {}; M.resultsKey = {}; M.seen = new Set(); M.starting = null;
    M.el = document.createElement('vt-panel');
    M.el.build();
    if (embed) M.el.classList.add('vpn-embed');
    host.appendChild(M.el);
    if (M.resize) M.resize.disconnect();
    M.resize = embed && window.ResizeObserver ? new ResizeObserver(() => layout()) : null;
    if (M.resize) M.resize.observe(host);
    resetOutput(null);
    protoBox();
    layout();
    paintAll();
    tick();
    return M.el;
  }
  function innerLayer() {
    return !!(document.querySelector('dialog[open]') || (VT.cards && VT.cards.card) || document.fullscreenElement
      || document.querySelector('vt-pivot[maximized]') || document.documentElement.classList.contains('vtp-open')
      || VT.pop || VT.drawer);
  }
  document.addEventListener('keydown', (ev) => {
    if (!M.el) return;
    const k = (ev.key || '').toLowerCase();
    if ((ev.ctrlKey || ev.metaKey) && !ev.altKey && !ev.shiftKey && k === 'j') {
      // VS Code's workbench.action.togglePanel; Chrome's own Ctrl+J (Downloads) gives way to the page's
      ev.preventDefault();
      toggle({ focus: true });
      return;
    }
    if ((ev.ctrlKey || ev.metaKey) && !ev.altKey && k === 'f' && isOpen() && M.el.contains(ev.target) && (S.tab === 'output' || ev.target.closest('[data-pane="output"]'))) {
      ev.preventDefault();
      findOpen();
      return;
    }
    if (ev.key !== 'Escape' || !isOpen() || ev.defaultPrevented) return;
    // WHY last (docs/peps/0006: Esc closes the innermost layer first): every layer above the panel takes Esc before it
    if (innerLayer()) return;
    if (ev.target.closest && ev.target.closest('input, textarea, select, [contenteditable]') && !M.el.contains(ev.target)) return;
    ev.preventDefault();
    close();
  });
  addEventListener('resize', () => layout());

  VT.panel = {
    mount, open, close, toggle, setTab, select, setVariant, runStarting, runStarted,
    setMax(on) { S.max = !!on; save(); layout(); paintChrome(); },
    setSize({ h, w } = {}) { if (h) S.h = clampH(h); if (w) S.w = clampW(w); save(); layout(); },
    /** After each home render: the main area may have moved (the sidebar's width, the phone drawer). */
    sync() { if (M.el && !M.embed) layout(); },
    state: () => ({ open: isOpen(), tab: S.tab, h: clampH(S.h), w: clampW(S.w), max: !!S.max, variant: S.variant, sel: M.sel, list: M.list.slice(), lock: !!S.lock }),
    refresh: kick,
    VARIANTS, TABS,
  };
})();
