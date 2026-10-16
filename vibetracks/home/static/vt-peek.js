/* <vt-peek> · the side peek (2026-10-14; docs/peps/0005, "Addendum (lane K)"). Zach, Oct 14: "I like the notion idea of
   having pop side menu, preview, but then also the ability to kinda expand it to full screen... The breadcrumb can
   always track the drill down and help us return."

   One generic container for every drill-down: KPI → point → run → item today; model and environment pages and item
   detail next. A view registers per kind of first segment and the peek does the rest:

     VT.peek.register(kind, { crumbs(stack, ctx) -> [label, ...] (one per segment), mount(body, stack, ctx) })
     VT.peek.open([{type, id}, ...]) · push({type, id}) · to(depth) · close() · setFull(bool) · sync()

   THE URL IS THE STATE. The open stack lives in the hash's query (`?peek=kpi:sppm/point:<id>/run:<id>`, each id
   URI-encoded; `&peekfull=1` when expanded), so Back pops one level, Back from the first level closes the peek, and a
   refresh restores it. Every drill level is a history entry; expanding is not (replaceState). Esc closes.

   LAYOUT: side (45–60 % of the viewport, the page stays visible and usable beside it) or full (the whole viewport);
   under 761 px it is always full. The breadcrumb inside the peek starts with the page it opened from (that crumb
   closes the peek), then one crumb per level; a crumb returns to its level.

   KEEP-ALIVE: the element lives on <body>, outside #vt-home, so the home's whole-page re-render (every 10 s) never
   touches it; a view's mounted element (a chart, a viewer) is kept and only given new data (sync, called after each
   render and on every hash change). */
(function () {
  'use strict';
  const VT = (window.VT = window.VT || {});
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const views = {};
  const ICON = {
    expand: '<path d="M14 4h6v6M10 20H4v-6M20 4l-7 7M4 20l7-7"/>',
    collapse: '<path d="M4 14h6v6M20 10h-6V4M14 10l7-7M10 14l-7 7"/>',
    close: '<path d="M6 6l12 12M18 6L6 18"/>',
  };
  const icon = (k) => `<svg class="i" viewBox="0 0 24 24" aria-hidden="true">${ICON[k]}</svg>`;

  // ---------------------------------------------------------------- the hash
  function split() {
    const raw = (location.hash || '#/').slice(1);
    const at = raw.indexOf('?');
    return { path: at < 0 ? raw : raw.slice(0, at), params: new URLSearchParams(at < 0 ? '' : raw.slice(at + 1)) };
  }
  function parse(params) {
    const text = params.get('peek');
    if (!text) return [];
    return text.split('/').filter(Boolean).map((seg) => {
      const at = seg.indexOf(':');
      const type = at < 0 ? seg : seg.slice(0, at);
      let id = at < 0 ? '' : seg.slice(at + 1);
      try { id = decodeURIComponent(id); } catch (e) { /* keep as written */ }
      return { type, id };
    });
  }
  function hashFor(stack, full) {
    const { path, params } = split();
    if (stack && stack.length) params.set('peek', stack.map((s) => `${s.type}:${encodeURIComponent(s.id)}`).join('/'));
    else params.delete('peek');
    if (full && stack && stack.length) params.set('peekfull', '1');
    else params.delete('peekfull');
    const qs = params.toString();
    return '#' + path + (qs ? '?' + qs : '');
  }
  const current = () => { const { params } = split(); return { stack: parse(params), full: params.get('peekfull') === '1' }; };

  // ---------------------------------------------------------------- the element
  class VtPeek extends HTMLElement {
    connectedCallback() {
      if (this._built) return;
      this._built = true;
      this.setAttribute('role', 'dialog');
      this.setAttribute('aria-modal', 'false');
      this.setAttribute('aria-label', 'Drill-down');
      this.tabIndex = -1;
      this.innerHTML = `<div class="vtp-bar"><nav class="vtp-crumbs" aria-label="Drill-down path" data-testid="vtp-crumbs"></nav>
        <button class="vtp-btn vtp-size" data-peek="size" data-testid="vtp-expand"></button>
        <button class="vtp-btn" data-peek="close" data-testid="vtp-close" title="Close (Esc)" aria-label="Close the peek">${icon('close')}</button></div>
        <div class="vtp-body" data-testid="vtp-body"></div>`;
      this.addEventListener('click', (ev) => {
        const b = ev.target.closest('[data-peek]');
        if (!b || !this.contains(b)) return;
        ev.preventDefault();
        if (b.dataset.peek === 'close') VT.peek.close();
        else if (b.dataset.peek === 'size') VT.peek.setFull(!current().full);
        else if (b.dataset.peek === 'crumb') VT.peek.to(+b.dataset.depth);
      });
    }
    get body() { return this.querySelector('.vtp-body'); }
    paint(stack, full, crumbs) {
      this.dataset.mode = full ? 'full' : 'side';
      this.dataset.depth = String(stack.length);
      const size = this.querySelector('.vtp-size');
      size.innerHTML = icon(full ? 'collapse' : 'expand');
      size.title = full ? 'Back to the side peek' : 'Expand to the full page';
      size.setAttribute('aria-label', size.title);
      const nav = this.querySelector('.vtp-crumbs');
      const last = crumbs.length - 1;
      // WHY every crumb a button but the last: a crumb returns to its level; the last is where you are.
      nav.innerHTML = crumbs.map((c, i) => (i === last
        ? `<span class="vtp-crumb here" aria-current="page" title="${esc(c)}">${esc(c)}</span>`
        : `<button class="vtp-crumb" data-peek="crumb" data-depth="${i}" title="${esc(c)}">${esc(c)}</button>`)).join('<span class="vtp-sep" aria-hidden="true">›</span>');
    }
  }
  if (!customElements.get('vt-peek')) customElements.define('vt-peek', VtPeek);

  let el = null;
  function element() {
    if (!el) { el = document.createElement('vt-peek'); el.hidden = true; document.body.appendChild(el); }
    return el;
  }
  let lastKey = '';

  VT.peek = {
    register(kind, view) { views[kind] = view; },
    state: current,
    hashFor,
    open(stack, full) { location.hash = hashFor(stack, full == null ? current().full : full); },
    push(seg) { const s = current(); location.hash = hashFor(s.stack.concat([seg]), s.full); },
    /** Back to depth d (0 closes the peek; 1 is its first level). A new history entry, as a link would be. */
    to(depth) { const s = current(); location.hash = hashFor(s.stack.slice(0, Math.max(0, depth)), s.full); },
    close() { const s = current(); if (s.stack.length) location.hash = hashFor([], false); },
    setFull(full) {
      const s = current();
      try { history.replaceState(null, '', hashFor(s.stack, full)); } catch (e) { location.hash = hashFor(s.stack, full); }
      VT.peek.sync();
    },
    /** Read the hash and draw: open, close, crumbs, and hand the view its stack (cheap when nothing changed). */
    sync() {
      const { stack, full } = current();
      const view = stack.length ? views[stack[0].type] : null;
      const ctx = { route: VT.route || {}, doc: VT.doc };
      if (!view || (view.available && !view.available(stack, ctx))) {
        if (el && !el.hidden) { el.hidden = true; document.documentElement.classList.remove('vtp-open'); }
        lastKey = '';
        return;
      }
      const host = element();
      const opening = host.hidden;
      host.hidden = false;
      document.documentElement.classList.add('vtp-open');
      host.paint(stack, full, view.crumbs(stack, ctx));
      view.mount(host.body, stack, ctx);
      const key = JSON.stringify(stack);
      if (opening || key !== lastKey) { host.body.scrollTop = 0; if (opening) host.focus({ preventScroll: true }); }
      lastKey = key;
    },
  };

  /** A layer above the peek that takes Esc before it: a modal dialog (the media lightbox), a showing hover card, a
      full-screen element or a maximized pivot. */
  function innerLayer() {
    return !!(document.querySelector('dialog[open]') || (VT.cards && VT.cards.card) || document.fullscreenElement
      || document.querySelector('vt-pivot[maximized]'));
  }
  window.addEventListener('hashchange', () => VT.peek.sync());
  document.addEventListener('keydown', (ev) => {
    if (ev.key !== 'Escape' || !el || el.hidden) return;
    // WHY (docs/peps/0006: Esc closes the innermost layer first): the lightbox closes itself and marks the Esc handled
    // (defaultPrevented) before it reaches here; a card, full screen or a maximized pivot hear it after this listener,
    // so the peek steps aside while one of them is open.
    if (ev.defaultPrevented || innerLayer()) return;
    if (ev.target.closest && ev.target.closest('input, textarea, select, [contenteditable]')) return;
    ev.preventDefault();
    VT.peek.close();
  });
})();
