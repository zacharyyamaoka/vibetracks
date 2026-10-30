/* VT.keep · stateful parts that outlive the home's whole-page re-render (2026-10-14; docs/peps/0005, "Keep-alive").

   The home redraws #vt-home from strings every 10 s. That is right for words and numbers and wrong for a part with
   state of its own: Perspective under <vt-pivot> (its grouping, sort and open groups, and a second to rebuild) or an
   iframe (a custom tab would reload, losing its scroll and whatever its script built). Such a part lives in a host on
   <body>, never inside #vt-home, laid exactly over a placeholder ("slot") the page renders where it belongs.

     VT.keep.slot(key, {mode, cls, testid}) -> the slot's HTML (a string part, like the rest of the page)
     VT.keep.mount(key, el, {mode})         -> after the render: el goes into key's host (once), the host is shown and
                                               laid over the slot
     VT.keep.place()                        -> re-lay every shown host (resize, layout change)
     VT.keep.hold(key, on)                  -> while on, key's slot never shrinks (a part rebuilding itself)
     VT.keep.hideAll()                      -> hide every host (a host page that unmounts #vt-home itself)
   mode 'host': the host decides the height and the slot copies it (the pivot sizes itself to its rows);
   mode 'slot': the slot decides the height (CSS) and the host copies it (an iframe fills its slot).

   A host whose slot is not on the page after a render is hidden (still laid out, invisible), never removed: its part
   keeps its state for when the slot comes back. The page flows around the slot as if the part were in it; the host scrolls with the page because
   it is positioned in document coordinates on <body> (the window is the scroller). WHY not move the part into the
   slot: re-parenting disconnects a custom element, and <vt-pivot> and Perspective tear down on disconnect. */
(function () {
  'use strict';
  const VT = (window.VT = window.VT || {});
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const hosts = new Map();      // key -> {host, mode, height}
  const watched = new WeakSet();
  let sizes = null, queued = false;

  const slotOf = (key) => document.querySelector(`[data-keep-slot="${CSS.escape(key)}"]`);

  function ensure(key, mode) {
    let h = hosts.get(key);
    if (h) { h.mode = mode || h.mode; return h; }
    const host = document.createElement('div');
    host.className = 'vt-keep';
    host.dataset.keep = key;
    host.hidden = true;
    document.body.appendChild(host);
    h = { host, mode: mode || 'host', height: 0 };
    hosts.set(key, h);
    if (!sizes) {
      sizes = new ResizeObserver(() => schedule());
      window.addEventListener('resize', () => schedule());
    }
    sizes.observe(host);
    return h;
  }
  /** Hidden, but laid out where it was: invisible and inert to the pointer (tabs.css), never display:none and never
      moved off-screen. WHY: Perspective cannot draw into a display:none box nor one outside the viewport ("No View
      for panel"), and a quick tab switch during the pivot's first draw did exactly that. */
  function away(host) {
    if (!host.hidden) host.hidden = true;
  }
  function watch() {
    const root = document.getElementById('vt-home');
    if (!root || watched.has(root)) return;
    watched.add(root);
    // a render replaces #vt-home's children: lay the hosts again (or hide them) once it is done
    new MutationObserver(() => schedule()).observe(root, { childList: true });
    if (sizes) sizes.observe(root);
  }
  function schedule() {
    if (queued) return;
    queued = true;
    Promise.resolve().then(() => { queued = false; place(); });
  }

  /** Lays every host over its slot; hides the hosts whose slot is gone. */
  function place() {
    for (const [key, h] of hosts) {
      const slot = slotOf(key);
      if (!slot) { away(h.host); continue; }
      if (!h.host.firstChild) continue;
      if (h.host.hidden) h.host.hidden = false;
      const box = slot.getBoundingClientRect();
      const style = h.host.style;
      style.left = `${Math.round(box.left + window.scrollX)}px`;
      style.top = `${Math.round(box.top + window.scrollY)}px`;
      style.width = `${Math.round(box.width)}px`;
      if (h.mode === 'slot') { style.height = `${Math.round(box.height)}px`; continue; }
      const height = h.host.offsetHeight;
      // WHY held parts never shrink (2026-10-29, Zach: "I don't like how the dashboard kinda like random shifts and
      // moves"): a part that rebuilds itself (data-ui's <data-dashboard>.load() empties its panels, then draws them a
      // frame or more later) is short for those frames; copied into the slot, everything below it jumped up and back
      // (3,745 px to 190 px and back on ClaudeParty, a reader in the README thrown 600 px per push). Held, the slot
      // keeps its height until the part has drawn, then takes the new one in one step.
      if (h.held && height < h.height) continue;
      if (height && Math.abs(height - h.height) > 1) h.height = height;
      if (h.height && slot.style.height !== `${h.height}px`) slot.style.height = `${h.height}px`;
    }
  }

  VT.keep = {
    /** The slot's HTML. In 'host' mode it starts at the height the part last had, so a re-render never jumps. */
    slot(key, opts) {
      const o = opts || {};
      const h = hosts.get(key);
      const height = (o.mode || 'host') === 'host' && h && h.height ? ` style="height:${h.height}px"` : '';
      return `<div class="vt-keep-slot${o.cls ? ' ' + esc(o.cls) : ''}" data-keep-slot="${esc(key)}"${o.testid ? ` data-testid="${esc(o.testid)}"` : ''}${height}></div>`;
    },
    mount(key, el, opts) {
      const h = ensure(key, opts && opts.mode);
      if (el && el.parentNode !== h.host) h.host.replaceChildren(el);
      watch();
      place();
      return h.host;
    },
    host: (key) => (hosts.get(key) || {}).host || null,
    /** Holds key's slot at no less than its height while `on` (a part rebuilding itself); releasing lays it again. */
    hold(key, on) {
      const h = hosts.get(key);
      if (!h || !!h.held === !!on) return;
      h.held = !!on;
      if (!on) place();
    },
    /** Hides every host (a host page that unmounts #vt-home itself, like a story, calls this). */
    hideAll() { for (const h of hosts.values()) away(h.host); },
    place,
    hosts,
  };
})();
