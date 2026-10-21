/* VT.cards · rich hover cards for entity names (lane P, 2026-10-14; docs/peps/0005).

   Zach, Oct 14, on the one-line tooltip over a model name in grasp-bench serve's pivot: "This tooltip is very helpful,
   but I would like it to be even more media rich, and when I click it, it would be helpful to see a 'Model page'".
   His reference is Fusion 360's hover card: a title, 2-4 sentences, one illustrative image.

   CONTRACT
     Markup:  any element with data-entity="<facet>:<id>" (model:conv-m, env:t2/cloth) gets a card, by document-level
              delegation, also inside open shadow roots (event.composedPath), so <vt-pivot>'s Perspective headers work.
              The track whose catalog to use: the nearest data-entity-track on the element or an ancestor (crossing
              shadow roots), else the one provided without a track.
     Data:    GET ../kpi/facets?track=<id> -> {facet: {id: entry}}, entries of vt-facet-catalog/1
              {id, family, title, summary, image, page, order, group, facts?}; cached per track. image / page may be
              null (nothing truthful to show): no image box, no link. Up to 4 short facts show as a key/value list.
              A page shared by several entries of a facet (every env on envs.html) opens at the entry's section:
              facts.anchor, else #<facet>-<id with / and . as ->. VT.cards.provide(facets,
              track?) injects it instead (stories, or a host that already has it).
     Opening: "Open page ↗" (click, or Enter while the entity has focus) opens the page in the side peek:
              VT.peek.open([{type: 'page', id: '<facet>:<id>'}]) (the peek's "page" view, registered here, so the URL
              holds it: ?peek=page:model%3AM2.hill, and Back and refresh work). Without a peek container it opens a
              new tab holding only a sandboxed frame of the page (a blob: wrapper), never the page itself: a page
              opened directly would run its scripts on this origin.
              VT.cards.pageFrame(url, title) builds the sandboxed iframe a page is shown in: sandbox="allow-scripts",
              never allow-same-origin, so a page's script cannot reach this page or its storage.
     A11y:    the card is role=tooltip; the trigger gets aria-describedby while it shows; focus shows it too; Esc hides
              it (and only it: the Esc is marked handled, so a maximized pivot behind it stays maximized).
   Timing: the card shows after VT.cards.delay ms (300) of hover or focus; its image starts loading on hover start, so
   it is there when the card opens. The image sits in a fixed 16:10 box: no layout jump when it arrives. */
(function () {
  'use strict';
  const VT = (window.VT = window.VT || {});
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const NO_TRACK = '\u0000';
  const cache = new Map();   // track -> Promise<{facet: {id: entry}}>
  const loaded = new Map();  // track -> the resolved catalog (synchronous lookups for focus and Enter)
  const preloaded = new Set();
  let card = null, current = null, showTimer = 0, hideTimer = 0;
  let pending = null;        // the element a scheduled card is for (until it shows or is cancelled)

  const cards = (VT.cards = {
    delay: 300,
    /** Injects a catalog ({facet: {id: entry}}) for a track, or for every element without one (track omitted). */
    provide(facets, track) {
      const key = track == null ? NO_TRACK : String(track);
      const doc = facets || {};
      cache.set(key, Promise.resolve(doc));
      loaded.set(key, doc);
      return doc;
    },
    /** The catalog of one track: its producers' facet catalogs (vt-facet-catalog/1 files beside each kpi_catalog.json,
     *  named by its facet_catalogs), read through their bundle refs once and cached. An entry's image and page are
     *  relative to its catalog file and become bundle refs too (PEP 0011 §2.2, "relative to the producer folder"). */
    load(track) {
      const key = track == null ? NO_TRACK : String(track);
      if (cache.has(key)) return cache.get(key);
      if (key === NO_TRACK || !(VT.kpi && VT.kpi.whenLoaded && VT.B)) return Promise.resolve({});
      const promise = VT.kpi.whenLoaded(key).then(async (e) => {
        const files = (e && e.data && e.data.facets) || {};
        const out = {};
        await Promise.all(Object.entries(files).map(async ([facet, ref]) => {
          if (!ref) return;
          const data = await VT.B.text(ref).then((t) => JSON.parse(t)).catch(() => null);
          const entries = {};
          for (const entry of (data && data.entries) || []) {
            if (!entry || entry.id == null) continue;
            const shaped = Object.assign({}, entry);
            for (const k of ['image', 'page']) if (typeof entry[k] === 'string') shaped[k] = VT.B.ref(VT.B.refJoin(ref, entry[k]));
            entries[String(entry.id)] = shaped;
          }
          out[facet] = entries;
        }));
        return out;
      }).catch(() => ({})).then((doc) => { loaded.set(key, doc); return doc; });
      cache.set(key, promise);
      return promise;
    },
    /** The entry for "<facet>:<id>" in a track's catalog, or null (synchronous: only what is loaded). */
    lookup(entity, track) {
      const [facet, ...rest] = String(entity || '').split(':');
      const id = rest.join(':');
      // a "<facet>.group:<id>" entity (a pivot's family header) reads the group facet, else the facet's own entry of
      // that id: a family named after its lead model ("M2.hill") is that model
      const facets = /\.group$/.test(facet) ? [facet, facet.replace(/\.group$/, '')] : [facet];
      for (const key of [track == null ? NO_TRACK : String(track), NO_TRACK]) {
        const doc = loaded.get(key);
        for (const f of facets) {
          const entry = doc && doc[f] && doc[f][id];
          if (entry) return Object.assign({ id }, entry, { facet: f, href: href(doc, f, id, entry) });
        }
      }
      return null;
    },
    /** Opens an entry's page: the side peek when there is one, else a new tab holding a sandboxed frame of it. */
    open(entry) {
      if (!entry || !entry.page) return false;
      const title = entry.title || entry.id;
      const url = entry.href || entry.page;
      if (VT.peek && typeof VT.peek.open === 'function') {
        registerPage();
        VT.peek.open([{ type: 'page', id: `${entry.facet}:${entry.id}` }]);
      } else openWrapped(url, title);
      hide(true);
      return true;
    },
    /** The sandboxed iframe a model or environment page is shown in. WHY no allow-same-origin: the page is an
        agent-written HTML file; with scripts allowed and an opaque origin it can animate itself but cannot read the
        home's storage, cookies or DOM. */
    pageFrame(url, title) {
      const frame = document.createElement('iframe');
      frame.className = 'vtc-frame';
      frame.setAttribute('sandbox', 'allow-scripts');
      frame.setAttribute('referrerpolicy', 'no-referrer');
      frame.title = title || 'page';
      frame.src = url;
      return frame;
    },
    show: (el) => schedule(el, 0),
    hide: () => hide(true),
    /** The card element while one is showing (tests). */
    get card() { return card && !card.hidden ? card : null; },
  });

  // ------------------------------------------------------------------ deep links into a shared page
  const sharedPages = new WeakMap();   // catalog doc -> {facet: Map(page -> number of entries)}
  /** "<facet>-<id with / and . as ->", the anchor a page shared by several entries gives each (envs.html: env-...). */
  const slug = (facet, id) => `${facet}-${String(id).replace(/[/.]/g, '-')}`;
  function href(doc, facet, id, entry) {
    if (!entry.page) return null;
    if (String(entry.page).includes('#')) return entry.page;
    let counts = sharedPages.get(doc);
    if (!counts) { counts = {}; sharedPages.set(doc, counts); }
    if (!counts[facet]) {
      counts[facet] = new Map();
      for (const e of Object.values(doc[facet] || {})) if (e && e.page) counts[facet].set(e.page, (counts[facet].get(e.page) || 0) + 1);
    }
    // WHY only when shared: a page of its own is about this entry already; on a shared page (every env on envs.html)
    // the anchor lands on its section. The catalog's facts.anchor wins when it names one; a missing anchor is harmless.
    const anchor = entry.facts && typeof entry.facts.anchor === 'string' ? entry.facts.anchor.replace(/^#/, '') : null;
    if (anchor) return `${entry.page}#${anchor}`;
    return counts[facet].get(entry.page) > 1 ? `${entry.page}#${slug(facet, id)}` : entry.page;
  }

  /** Up to four short facts: scalar values in the catalog's order; objects, lists, nulls and the anchor stay out
      (they are not short). A long value is cut with an ellipsis, its full text in the title. */
  function facts(entry) {
    const out = [];
    for (const [key, value] of Object.entries(entry.facts || {})) {
      if (out.length === 4) break;
      if (key === 'anchor' || value == null || typeof value === 'object') continue;
      out.push([key, String(value)]);
    }
    return out;
  }

  // ------------------------------------------------------------------ finding the trigger and its track
  function entityOf(event) {
    const path = event.composedPath ? event.composedPath() : [event.target];
    for (const node of path) if (node && node.nodeType === 1 && node.hasAttribute('data-entity')) return node;
    return null;
  }
  function trackOf(el) {
    let node = el;
    while (node) {
      if (node.nodeType === 1 && node.hasAttribute('data-entity-track')) return node.getAttribute('data-entity-track');
      node = node.parentNode || node.host || null;
    }
    return null;
  }

  // ------------------------------------------------------------------ the card
  function ensureCard() {
    if (card) return card;
    card = document.createElement('div');
    card.id = 'vt-card';
    card.className = 'vtc-card';
    card.setAttribute('role', 'tooltip');
    card.setAttribute('data-testid', 'vt-hover-card');
    card.hidden = true;
    card.addEventListener('mouseenter', () => { clearTimeout(hideTimer); hideTimer = 0; });
    card.addEventListener('mouseleave', () => hideSoon());
    card.addEventListener('click', (event) => {
      const link = event.target.closest('[data-act="open-page"]');
      if (!link || !current) return;
      event.preventDefault();
      cards.open(current.entry);
    });
    return card;
  }
  /** WHY re-parent: in true full screen the browser draws only the full-screen element and what is inside it, so the
      card must live there (else it would not show); otherwise it lives on <body>. */
  function mount() {
    const host = document.fullscreenElement || document.body;
    if (card.parentNode !== host) host.appendChild(card);
  }
  function render(entry) {
    const rows = facts(entry);
    const chip = entry.group || entry.family;
    const family = entry.family && entry.family !== chip ? entry.family : null;
    return (entry.image ? `<div class="vtc-media"><img src="${esc(entry.image)}" alt="${esc(`Illustration of ${entry.title || entry.id}`)}" decoding="async"></div>` : '')
      + `<div class="vtc-body"><div class="vtc-head"><b class="vtc-title">${esc(entry.title || entry.id)}</b>`
      + (chip ? `<span class="vtc-chip">${esc(chip)}</span>` : '') + `</div>`
      + (family ? `<div class="vtc-family">${esc(family)}</div>` : '')
      + (entry.summary ? `<p class="vtc-sum" title="${esc(entry.summary)}">${esc(entry.summary)}</p>` : `<p class="vtc-sum vtc-none">No description in the catalog yet.</p>`)
      + (rows.length ? `<dl class="vtc-facts">${rows.map(([k, v]) => `<div><dt>${esc(k)}</dt><dd title="${esc(v)}">${esc(v)}</dd></div>`).join('')}</dl>` : '')
      + `<div class="vtc-foot"><code class="vtc-id" title="${esc(entry.facet)}:${esc(entry.id)}">${esc(entry.facet)}:${esc(entry.id)}</code>`
      // WHY a button and not a link: a link's middle-click or "open in new tab" would load the page unsandboxed here
      + (entry.page ? `<button type="button" class="vtc-open" data-act="open-page" data-testid="vt-card-open" title="Open the page in the side peek">Open page ↗</button>` : '')
      + `</div></div>`;
  }
  function place(el) {
    const box = el.getBoundingClientRect();
    const vw = document.documentElement.clientWidth, vh = document.documentElement.clientHeight;
    const width = Math.min(320, vw - 16);
    card.style.width = width + 'px';
    const left = Math.max(8, Math.min(vw - width - 8, box.left));
    const height = card.offsetHeight;
    const below = box.bottom + 6;
    const top = below + height <= vh - 8 || box.top - 6 - height < 8 ? below : box.top - 6 - height;
    card.style.left = Math.round(left) + 'px';
    card.style.top = Math.round(Math.max(8, top)) + 'px';
  }
  async function display(el) {
    const track = trackOf(el);
    await cards.load(track);
    const entity = el.getAttribute('data-entity');
    const entry = cards.lookup(entity, track);
    if (!entry || !el.isConnected) return;
    ensureCard();
    mount();
    if (current && current.el !== el) current.el.removeAttribute('aria-describedby');
    current = { el, entry };
    card.innerHTML = render(entry);
    card.dataset.for = entity;   // not data-entity: the card is not itself a trigger
    card.hidden = false;
    el.setAttribute('aria-describedby', 'vt-card');
    place(el);
    watchAnchor();
  }
  // WHY watch the anchor (dispatcher, Oct 14: a GraspClutter6D card stayed over the run view after the peek moved on):
  // a card belongs to the element it describes. When a re-render (the 10 s poll, a peek level change) removes that
  // element, the card goes with it; a shadow-root anchor is checked on the next pointer move.
  let anchorWatch = null;
  const anchorGone = () => { if (current && !current.el.isConnected) hide(true); };
  function watchAnchor() {
    if (!anchorWatch && window.MutationObserver) anchorWatch = new MutationObserver(anchorGone);
    if (anchorWatch) anchorWatch.observe(document.body, { childList: true, subtree: true });
  }
  function hide(now) {
    clearTimeout(showTimer);
    clearTimeout(hideTimer);
    hideTimer = 0;
    pending = null;
    const done = () => {
      hideTimer = 0;
      if (card) card.hidden = true;
      if (current) current.el.removeAttribute('aria-describedby');
      current = null;
      if (anchorWatch) anchorWatch.disconnect();
    };
    if (now) done(); else hideTimer = setTimeout(done, 150);
  }
  const hideSoon = () => hide(false);
  function preload(el) {
    // WHY on hover start: the image is ready when the card opens 300 ms later, so the card never pops in half-drawn.
    const track = trackOf(el);
    cards.load(track).then(() => {
      const entry = cards.lookup(el.getAttribute('data-entity'), track);
      if (entry && entry.image && !preloaded.has(entry.image)) { preloaded.add(entry.image); new Image().src = entry.image; }
    });
  }
  function schedule(el, delay) {
    clearTimeout(showTimer);
    clearTimeout(hideTimer);
    hideTimer = 0;
    pending = null;
    if (current && current.el === el && card && !card.hidden) return;
    preload(el);
    pending = el;
    showTimer = setTimeout(() => { pending = null; display(el); }, delay == null ? cards.delay : delay);
  }

  // ------------------------------------------------------------------ the page, in the side peek or a wrapped tab
  let pageView = false;
  /** The peek's "page" view: Track › <entity title>, the page in a sandboxed frame (kept while it stays the same). */
  function registerPage() {
    if (pageView || !VT.peek || typeof VT.peek.register !== 'function') return;
    pageView = true;
    const trackOfRoute = (ctx) => (ctx.route && ctx.route.name === 'track' ? ctx.route.id : null);
    VT.peek.register('page', {
      crumbs(stack, ctx) {
        const track = trackOfRoute(ctx);
        const t = track && VT.findTrack ? VT.findTrack(track) : null;
        return [(t && t.title) || track || 'Page'].concat(stack.map((s) => {
          const entry = cards.lookup(s.id, track);
          return entry ? entry.title || entry.id : s.id;
        }));
      },
      mount(body, stack, ctx) {
        const track = trackOfRoute(ctx);
        const seg = stack[stack.length - 1];
        const entry = cards.lookup(seg.id, track);
        if (!entry || !entry.page) {
          if (!loaded.has(track == null ? NO_TRACK : String(track))) {
            body.innerHTML = '<p class="vtc-peek-msg">Reading the catalog…</p>';
            cards.load(track).then(() => VT.peek.sync());
          } else body.innerHTML = `<p class="vtc-peek-msg">No page for ${esc(seg.id)} in this track's catalog.</p>`;
          return;
        }
        const url = entry.href || entry.page;
        const now = body.firstElementChild;
        if (now && now.tagName === 'IFRAME' && now.dataset.page === url) return;   // keep-alive: same page, same frame
        const frame = cards.pageFrame(url, entry.title || entry.id);
        frame.dataset.page = url;
        frame.dataset.testid = 'vt-page-frame';
        body.replaceChildren(frame);
      },
    });
  }
  /** No peek on this page: a new tab whose only content is a sandboxed frame of the page (a blob: document of ours,
      with no script). WHY: opening the page itself would run its scripts on this origin. */
  function openWrapped(url, title) {
    const src = new URL(url, location.href).href;
    const html = `<!doctype html><meta charset="utf-8"><title>${esc(title)}</title>`
      + '<style>html,body{margin:0;height:100%;background:#fff}iframe{display:block;border:0;width:100%;height:100%}</style>'
      + `<iframe sandbox="allow-scripts" referrerpolicy="no-referrer" title="${esc(title)}" src="${esc(src)}"></iframe>`;
    const wrapper = URL.createObjectURL(new Blob([html], { type: 'text/html' }));
    window.open(wrapper, '_blank', 'noopener');
    setTimeout(() => URL.revokeObjectURL(wrapper), 60000);
    return wrapper;
  }
  cards.openWrapped = openWrapped;
  registerPage();

  // ------------------------------------------------------------------ delegation
  document.addEventListener('mouseover', (event) => {
    const el = entityOf(event);
    if (el) schedule(el);
  });
  document.addEventListener('mouseout', (event) => {
    const el = entityOf(event);
    if (!el) return;
    const to = event.relatedTarget;
    if (to && (el.contains(to) || (card && card.contains(to)))) return;
    if (current && current.el === el) hideSoon(); else { clearTimeout(showTimer); pending = null; }
  });
  // WHY mousemove as well (dispatcher, Oct 14: no card on the real Results pivot's headers): crossing from one header
  // cell to the next inside Perspective's datagrid (a shadow tree) fired no mouseover / mouseout in Chromium, so the
  // card stayed on the first header the pointer met. The pointer's own path says which entity it is over now.
  document.addEventListener('mousemove', (event) => {
    const el = entityOf(event);
    if (el) {
      if (el === pending || (current && current.el === el && !hideTimer)) return;
      schedule(el);
      return;
    }
    if (pending) { clearTimeout(showTimer); pending = null; }
    // a card shown for keyboard focus stays until the focus moves (focusout)
    if (current && !hideTimer && !(card && card.contains(event.target)) && !current.el.matches(':focus')) hideSoon();
  }, { passive: true });
  document.addEventListener('focusin', (event) => {
    const el = entityOf(event);
    if (el) schedule(el);
  });
  document.addEventListener('focusout', (event) => {
    const el = entityOf(event);
    if (el && current && current.el === el && !(card && card.contains(event.relatedTarget))) hideSoon();
  });
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') {
      // the innermost layer first: a showing card takes this Esc (preventDefault tells the pivot's maximize and full
      // screen to leave it alone); a pending one is only cancelled
      if (current && card && !card.hidden) { event.preventDefault(); hide(true); } else { clearTimeout(showTimer); pending = null; }
      return;
    }
    if (event.key !== 'Enter') return;
    const el = entityOf(event);
    if (!el) return;
    const entry = cards.lookup(el.getAttribute('data-entity'), trackOf(el));
    if (entry && entry.page) { event.preventDefault(); cards.open(entry); }
  });
  window.addEventListener('scroll', () => { if (current) hide(true); }, true);
  document.addEventListener('pointermove', anchorGone, { passive: true });
  // a peek level (or any route) change replaces what the card was about
  window.addEventListener('hashchange', () => { if (current) hide(true); });
})();
