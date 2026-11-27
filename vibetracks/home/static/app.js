/* Vibe Tracks home · app (B2; the bundle, PEP 0011 §6): boots the page, reads the bundle again each time vt serve says
   it changed (push.js, PEP 0017) and polls bundle.json every 10 s while that stream is down (bundle.js reads state.json
   when it changed), and renders the sidebar plus the routed area. Area files register with VT.page(); their
   buttons use data-act="<name>" handled by VT.actions[<name>](el, ev) (return false to skip the re-render). */
(function () {
  'use strict';
  const VT = window.VT;
  const root = document.getElementById('vt-home');
  let inflight = false, again = false;
  let lastSidebar = null;   // the sidebar markup on screen: VT.render keeps its nodes while it stays the same
  VT.pop = null;          // the open popover: 'display' | 'acct' | 'newtrack' | 'rowmenu' | 'share' | null
  VT.drawer = false;      // the phone drawer

  function main() {
    const r = VT.route;
    const area = VT.pages[r.name] || VT.pages.home;
    if (!VT.doc) {
      return `<div class="page"><h1>Tracks</h1>${VT.error ? `<div class="banner" data-testid="vt-bundle-error">The bundle could not be read: ${VT.esc(VT.error)}. Retrying every ${VT.POLL_MS / 1000} s.</div>` : '<p class="sub">Reading the bundle…</p>'}</div>`;
    }
    return area.render(r);
  }
  function title() {
    const r = VT.route, area = VT.pages[r.name];
    return (area && area.title && VT.doc) ? area.title(r) : 'Tracks';
  }

  function selectSidebarTrack(id) {
    for (const row of root.querySelectorAll('aside.side a[data-testid="vt-side-track"]')) {
      row.classList.toggle('sel', row.dataset.trackId === id);
    }
  }

  VT.render = function render() {
    // WHY hold back while renaming: the whole page is re-rendered from the document (every 10 s, on any click), and
    // that would replace the input under the cursor (rename.js). The edit's own end renders.
    const focused = document.activeElement;
    if (VT.editing && focused && focused.dataset && focused.dataset.testid === 'vt-rename') return;
    if (VT.pop === 'boxaliases' && focused?.dataset.testid === 'vt-box-aliases') return;
    const y = window.scrollY;
    // WHY the reader's place is kept (core.js VT.readerPlace): a part above them that the new markup made taller or
    // shorter would otherwise move what they are reading (Zach, 2026-10-29, fb-b64dda95)
    const place = VT._keepScroll ? [] : VT.readerPlace(root.querySelector('main'));
    const r = VT.route;
    root.className = 'vlm' + (VT.drawer ? ' drawer' : '');
    root.dataset.route = r.name;
    root.dataset.audience = VT.B && VT.B.bundle && VT.B.bundle.audience ? VT.B.bundle.audience.kind : '';
    const area = VT.pages[r.name] || VT.pages.home;
    // WHY keep track selection outside the markup comparison: a mounted switch changes the selected row in place.
    // A later site-only update should keep that same scroller and its focused row. Other row changes still redraw it.
    const sidebarRoute = r.name === 'track' ? { ...r, id: null } : r;
    // the track a route opened: the folds above its row open before the sidebar is drawn, the list scrolls after
    // (sidebar.js VT.sideReveal; only once per route, never on the poll's re-render)
    const reveal = VT.sideReveal ? VT.sideReveal.prepare() : false;
    const sidebar = VT.pages.sidebar ? VT.pages.sidebar.render(sidebarRoute) : '';
    // WHY: the page is re-rendered whole every 10 s; a <details data-keep="key"> the reader opened stays open
    const kept = VT.keptOpen(root), held = VT.keptFocus(root);
    const rest = `<div class="scrim" data-act="drawer"></div><main class="main" data-area="${VT.esc(r.name)}">`
      + `<div class="topbar"><button class="btn icon" data-testid="vt-home-menu" data-act="drawer" aria-label="Open the sidebar">${VT.ui.icon({ name: 'menu' })}</button><b class="ell">${VT.esc(title())}</b></div>`
      + `${main()}${VT.doc && VT.pop && area.popover ? area.popover(VT.pop, r) : ''}</main>`
      + `${VT.doc && VT.pages.sidebar && VT.pages.sidebar.overlay ? VT.pages.sidebar.overlay(VT.pop) : ''}`
      + `${VT.toastMsg ? `<div class="toast" role="status">${VT.esc(VT.toastMsg)}</div>` : ''}`;
    // WHY the sidebar's own nodes stay when its markup is the same (PEP 0024): the whole page re-renders every 10 s
    // and on every push, and a new sidebar lost its scroll position each time (a box's page changing on disk must
    // leave the sidebar where it was, S1.4). A sidebar whose markup changed is drawn anew, as before.
    const side = root.firstElementChild;
    if (sidebar && side && side.matches('aside.side') && lastSidebar === sidebar) {
      while (side.nextSibling) side.nextSibling.remove();
      side.insertAdjacentHTML('afterend', rest);
    } else {
      // PEP 0028 §6: a sidebar drawn anew (a box's state or a new commit changed a row) keeps the list's scroll
      const list = side && side.querySelector ? side.querySelector('.side-list') : null;
      const listTop = list ? list.scrollTop : 0;
      root.innerHTML = sidebar + rest;
      lastSidebar = sidebar;
      const fresh = root.querySelector('aside.side .side-list');
      if (fresh && listTop) fresh.scrollTop = listTop;
    }
    selectSidebarTrack(r.name === 'track' ? r.id : null);
    if (reveal) VT.sideReveal.show();
    VT.reopen(root, kept);
    VT.refocus(root, held);   // a field being typed in keeps focus, value and caret across the 10 s re-render (core.js)
    if (!VT._keepScroll) window.scrollTo(0, y);
    VT._keepScroll = false;
    if (VT.doc) {
      root.dataset.ready = '1';
      if (area.after) area.after(root.querySelector('main'), r);
    }
    VT.keepPlace(root.querySelector('main'), place);
    // the panel lives outside #vt-home (panel.js, keep-alive); it only follows where the main area now starts
    if (VT.panel) VT.panel.sync();
  };

  /** PEP 0028 §6: when the window gets shorter, the selected row is scrolled back into the sidebar list's view (the
   *  nearest edge), so it never sits under the account footer. Only on a resize: a person's own scroll is never moved.
   *  WHY (S1.4, 2026-11-25): at 1400x420 the box a click opens sat half under the footer, so the click hit the footer. */
  let resizing = 0;
  window.addEventListener('resize', () => {
    if (resizing) return;
    resizing = requestAnimationFrame(() => {
      resizing = 0;
      const list = root.querySelector('aside.side .side-list');
      const row = list && list.querySelector('.srow.sel');
      if (!row) return;
      const l = list.getBoundingClientRect(), r = row.getBoundingClientRect();
      if (r.top < l.top) list.scrollTop -= Math.ceil(l.top - r.top);
      else if (r.bottom > l.bottom) list.scrollTop += Math.ceil(r.bottom - l.bottom);
    });
  });

  let panelMounted = false;
  /** The run panel only where the bundle shows processes (a local capability; an export has none): absent otherwise. */
  function mountPanel() {
    if (panelMounted || !VT.panel || !VT.B.can('processes')) return;
    panelMounted = true;
    VT.panel.mount();   // test results, output and processes (panel.js; Ctrl+J; docs/peps/0007, "Processes")
  }

  /** Reads the bundle and renders. `force` (a push): re-read state.json and revalidate every track file even when
   *  bundle.json looks the same. A call while one is in flight runs once more after it, never dropped: a push that lands
   *  mid-read is what the page must show next. */
  async function refresh(force) {
    if (inflight) { again = again || force || 'poll'; return; }
    inflight = true;
    let changed = true;
    try {
      changed = await VT.B.refresh(force === true);
      VT.doc = VT.B.state; window.__vtHomeDoc = VT.B.state; VT.error = null; VT.fetchedAt = VT.B.fetchedAt;
    } catch (e) {
      VT.error = e && e.message ? e.message : String(e);
      VT.B.error = VT.error;
    } finally {
      inflight = false;
    }
    mountPanel();
    VT.render();
    VT.checkKit();
    if (again) { const next = again === true; again = false; refresh(next); }
    return changed;
  }
  VT.refresh = refresh;

  // ------------------------------------------------------------------ shared actions
  Object.assign(VT.actions, {
    drawer() { VT.drawer = !VT.drawer; },
    refresh() { VT.invalidate(''); refresh(); return false; },
    copy(el) { VT.copy(el.dataset.text, el.dataset.what); return false; },
    pop(el) { VT.pop = VT.pop === el.dataset.id ? null : el.dataset.id; },
    go(el) { VT.drawer = false; VT.pop = null; VT.go(el.dataset.href); return false; },
  });

  root.addEventListener('click', (ev) => {
    const el = ev.target.closest('[data-act]');
    if (el && root.contains(el)) {
      if (el.tagName === 'A' && el.getAttribute('href') && !el.dataset.force) { VT.drawer = false; return; }
      // A link inside an actionable row (a track's name) navigates by itself; the row's action stays put.
      const link = ev.target.closest('a[href]');
      if (link && link !== el && el.contains(link)) { VT.drawer = false; VT.pop = null; return; }
      const fn = VT.actions[el.dataset.act];
      const keepPop = el.closest('[data-pop]') || el.dataset.act === 'pop';
      if (!keepPop) VT.pop = null;
      if (fn) {
        const again = fn(el, ev);
        ev.stopPropagation();
        if (el.tagName === 'A' || el.tagName === 'BUTTON') ev.preventDefault();
        VT.save();
        if (again !== false) VT.render();
      }
      return;
    }
    const a = ev.target.closest('a[href^="#"]');
    if (a) { VT.drawer = false; VT.pop = null; return; }
    if (VT.pop && !ev.target.closest('[data-pop]')) { VT.pop = null; VT.render(); }
  });
  document.addEventListener('keydown', (ev) => {
    if (ev.target.closest && ev.target.closest('input, textarea, select, [contenteditable]')) {
      if (ev.key === 'Escape' && VT.pop === 'boxaliases') {
        VT.pop = null;
        ev.preventDefault();
        VT.render();
      } else if (ev.key === 'Escape') ev.target.blur();
      return;
    }
    if (ev.metaKey || ev.ctrlKey || ev.altKey) return;
    if (ev.key === 'Escape' && (VT.pop || VT.drawer)) { VT.pop = null; VT.drawer = false; ev.preventDefault(); VT.render(); return; }
    const area = VT.pages[VT.route.name];
    if (area && area.key && VT.doc && area.key(ev, VT.route) === true) { ev.preventDefault(); VT.save(); VT.render(); }
  });
  let lastPath = (location.hash || '#/').split('?')[0];
  function keptBoxSwitch(previous, next) {
    if (!VT.doc || VT.editing || previous.name !== 'track' || next.name !== 'track' || previous.id === next.id ||
        previous.page || next.page || Object.keys(previous.query).length || Object.keys(next.query).length ||
        root.classList.contains('drawer') || document.documentElement.classList.contains('vt-resizing')) return null;
    const main = root.lastElementChild;
    if (!main?.matches('main.main')) return null;
    const placeholder = main.querySelector(':scope > .boxmain');
    const heading = main.querySelector(':scope > .topbar > b');
    const track = VT.boxes?.track(next.id);
    // WHY fall back for an unread track: marking it seen also changes its status dot, which the sidebar renders.
    if (!heading || placeholder?.dataset.trackId !== previous.id || !track || VT.isUnread(track)) return null;
    const show = VT.boxes.keptSwitch(previous.id, next);
    if (!show) return null;
    // WHY keep the shell mounted: the pane's geometry and tree structure are already right for the ready box.
    // The native click keeps focus on the row that accepted it and the separate resize handle keeps its width.
    return () => {
      show();
      selectSidebarTrack(next.id);
      heading.textContent = track.title;
      placeholder.dataset.trackId = next.id;
    };
  }
  function routeHash(preparedSwitch) {
    VT.redirectOld();   // an old link (core.js, VT.canonicalHash) becomes the page's own before anything reads it
    VT.checkKit(true);  // WHY on each route: the first view of a new page is what loads a lazy chunk (PEP 0023, Stage 0)
    const path = (location.hash || '#/').split('?')[0], samePage = path === lastPath;
    lastPath = path;
    const previous = VT.route;
    VT.route = VT.parseRoute(); VT.pop = null; VT.drawer = false;
    if (VT.sideReveal) VT.sideReveal.open(previous, VT.route);
    const area = VT.pages[VT.route.name];
    // WHY not kept when a fold above the opened row must open: the kept switch leaves the sidebar as it is drawn
    const kept = !samePage && !(VT.sideReveal && VT.sideReveal.blocked()) && (preparedSwitch || keptBoxSwitch(previous, VT.route));
    if (kept) {
      kept();
      if (VT.sideReveal && VT.sideReveal.prepare()) VT.sideReveal.show();
    }
    // WHY a query-only change keeps the scroll: the side peek's drill levels live in the query (vt-peek.js,
    // docs/peps/0005); opening or popping one is not a new page, and the page beside the peek must not jump.
    if (!samePage) { VT._keepScroll = !kept; window.scrollTo(0, 0); }
    if (area && area.enter) area.enter(VT.route);
    if (!kept) {
      VT.render();
      // A rename can postpone a full render. Its navigation has still consumed the press.
      VT.boxes?.parkWaking?.();
    }
  }
  const routedClicks = [];
  window.addEventListener('click', (ev) => {
    if (!ev.isTrusted || ev.defaultPrevented || ev.button !== 0 || ev.detail < 1 ||
        ev.ctrlKey || ev.metaKey || ev.shiftKey || ev.altKey || ev.target?.closest?.('[data-act]')) return;
    const link = ev.target?.closest?.('aside.side a[data-testid="vt-side-track"][href^="#/track/"]');
    if (!link || !root.contains(link) || link.hasAttribute('target') || link.hasAttribute('download')) return;
    const previous = VT.route;
    if (previous.name !== 'track' || location.hash !== VT.boxPage.hashOf(previous.id)) return;
    const next = VT.routeOf(link.hash);
    const show = keptBoxSwitch(previous, next);
    if (!show) return;
    // WHY keep fragment navigation: it makes one history entry and still notifies the cards and peek listeners.
    // The already-ready frame can become visible in this click, while the browser queues its hashchange task.
    const oldURL = location.href;
    location.hash = link.hash;
    if (location.href === oldURL) return;
    ev.preventDefault();
    routedClicks.push({ oldURL, newURL: location.href });
    routeHash(show);
  });
  window.addEventListener('hashchange', (ev) => {
    const done = ev.isTrusted ? routedClicks.findIndex((r) => r.oldURL === ev.oldURL && r.newURL === ev.newURL) : -1;
    if (done < 0) routeHash();
    else routedClicks.splice(done, 1);
  });
  window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => VT.render());
  document.addEventListener('visibilitychange', () => { if (!document.hidden) refresh(); });

  const first = VT.pages[VT.route.name];
  if (first && first.enter) first.enter(VT.route);
  // the page opened at a track: its row is revealed once the sidebar lists it (the bundle and the tree file read)
  if (VT.sideReveal) VT.sideReveal.open(null, VT.route);
  VT.render();
  refresh();
  if (VT.push) VT.push.start();
  // WHY still every 10 s while the stream is live: the page's ages ("3 min ago") are words of the render; only the
  // reading stops, since vt serve says when there is something new to read
  setInterval(() => { if (document.hidden) return; if (VT.push && VT.push.live()) VT.render(); else refresh(); }, VT.POLL_MS);
})();
