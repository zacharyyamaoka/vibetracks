/* Vibe Tracks home · media (2026-10-14, docs/peps/0005 "Media is first-class"): the 2D media viewer. Zach, Oct 14:
   "ultimately yes vibetracks is just a viewer of data… 3D will come, let's get the 2D stuff locked in first though."

   A run's media are a list of {kind, url, caption, w?, h?}; the url is usually ../media?track=&path= (lane K's route).
     VT.media.register(kind, {thumb(media, opts) → HTML string, view(container, media, opts)})   the viewer registry
     VT.media.thumbs(list, {size?, max?, aspect?}) → HTML string    a grid of thumbnail buttons (a "part": a string)
     VT.media.open(list, index, opts?)                               the lightbox (native <dialog>, outside #vt-home)
     VT.media.kinds()                                                the registered kinds
   A kind with no viewer renders as a labelled link, in the grid and in the lightbox.

   EXTENSION POINT, 3d: the kind is reserved (RESERVED below) and has no viewer yet, so it falls back to the link. A 3D
   viewer registers like any other: VT.media.register('3d', {thumb, view}). view(container, media, opts) owns the
   container until the lightbox moves on (it may return a cleanup function, called before the container is emptied:
   a WebGL viewer frees its context there); thumb(media, opts) returns the inside of the fixed-aspect tile box.

   WHY a native <dialog> and no vendored lightbox (PhotoSwipe 5, GLightbox 3 were weighed): the home's /static route
   serves flat files only (api.py _static), PhotoSwipe lazy-imports its core as a second module and plays no video,
   GLightbox loads Plyr from a CDN for video. <dialog> gives the modal focus trap (inert page), Esc and the top layer
   for free; the only hand-written part is zoom and pan (~80 lines).
   WHY delegation: the home replaces #vt-home's innerHTML every 10 s (core.js VT.POLL_MS), so a grid carries its list
   in a data attribute and one document-level listener opens it; nothing is bound to a tile. */
(function () {
  'use strict';
  const VT = (window.VT = window.VT || {});
  if (VT.media) return;  // loaded twice (a story and the page): the first copy owns the document listeners
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const RESERVED = new Set(['3d']);
  const viewers = new Map();
  const failed = new Set();  // urls that failed to load: a re-render draws them as "couldn't load" straight away
  const DEFAULTS = { size: 132, max: 24, aspect: '4 / 3' };
  const ZOOM = { max: 8, step: 2.5, fitUp: 3 };

  const svg = (d) => `<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false">${d}</svg>`;
  const G = {
    close: svg('<path d="M6 6l12 12M18 6 6 18"/>'),
    prev: svg('<path d="M15 5l-7 7 7 7"/>'),
    next: svg('<path d="M9 5l7 7-7 7"/>'),
    reset: svg('<path d="M4 9V4h5M20 15v5h-5M4 4l6 6M20 20l-6-6"/>'),
    out: svg('<path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>'),
    play: svg('<path d="M8 5.5v13l11-6.5z" fill="currentColor" stroke="none"/>'),
    file: svg('<path d="M14 3H7a1 1 0 0 0-1 1v16a1 1 0 0 0 1 1h10a1 1 0 0 0 1-1V7z"/><path d="M14 3v4h4"/>'),
    broken: svg('<path d="M4 5h16v14H4z"/><path d="m4 15 4-4 4 4M14 9h.01"/><path d="M3 3l18 18"/>'),
  };

  /** The caption a viewer shows: the authored caption, else the file name from the url (never an empty label). */
  function caption(media) {
    if (media && media.caption) return String(media.caption);
    const url = String((media && media.url) || '');
    const path = (url.match(/[?&]path=([^&#]+)/) || [])[1];
    const raw = path ? decodeURIComponent(path) : url.split(/[?#]/)[0];
    return raw.split('/').filter(Boolean).pop() || (media && media.kind) || 'media';
  }
  const kindOf = (media) => String((media && media.kind) || '').toLowerCase();
  const viewerFor = (media) => viewers.get(kindOf(media)) || null;

  function register(kind, viewer) {
    const key = String(kind || '').toLowerCase();
    if (!key || !viewer || typeof viewer.thumb !== 'function' || typeof viewer.view !== 'function') {
      throw new Error('VT.media.register(kind, {thumb, view}): both functions are required');
    }
    viewers.set(key, viewer);
  }

  // ------------------------------------------------------------------ the grid (a string part)
  const brokenState = (label) => `<span class="vt-media-broken">${G.broken}<span>${esc(label)}</span></span>`;

  function tile(media, index, opts) {
    const cap = caption(media);
    const viewer = viewerFor(media);
    if (!viewer) {
      // No viewer for this kind (3d before its viewer lands, a pdf, a csv): a labelled link, not a button.
      const kind = kindOf(media) || 'file';
      return `<a class="vt-media-tile vt-media-other" href="${esc(media.url)}" target="_blank" rel="noopener" title="${esc(cap)}"><span class="vt-media-box">${G.file}<span class="vt-media-kind">${esc(kind)}</span></span>
        <span class="vt-media-cap">${esc(cap)}</span></a>`;
    }
    const bad = failed.has(String(media.url));
    // The accessible name is the visible text (caption, a "couldn't load" state) plus a hidden "image, 3 of 30".
    return `<button type="button" class="vt-media-tile" data-vt-media-open="${index}" data-kind="${esc(kindOf(media))}"${bad ? ' data-state="error"' : ''}
      title="${esc(cap)}"><span class="vt-media-box">${bad ? brokenState("Couldn't load") : viewer.thumb(media, opts)}</span>
      <span class="vt-media-cap">${esc(cap)}</span><span class="vt-media-sr">, ${esc(kindOf(media))}, ${index + 1} of ${opts.total}</span></button>`;
  }

  /** A grid of thumbnails: fixed-aspect boxes (the layout never jumps as images arrive), lazy images, one line of
   *  caption with an ellipsis (the full text is in title and in the lightbox), and "+N more" past `max`. */
  function thumbs(list, options) {
    const items = Array.isArray(list) ? list.filter((m) => m && m.url) : [];
    const opts = Object.assign({}, DEFAULTS, options || {});
    const max = Math.max(1, Number(opts.max) || Infinity);
    if (!items.length) return '<div class="vt-media-grid vt-media-none">No media</div>';
    const shown = items.length > max ? items.slice(0, max) : items;
    const more = items.length - shown.length;
    const per = Object.assign({}, opts, { total: items.length });
    const style = `--vt-media-size:${Math.max(48, Number(opts.size) || DEFAULTS.size)}px;--vt-media-aspect:${esc(opts.aspect)}`;
    return `<div class="vt-media-grid" style="${style}" data-vt-media='${esc(JSON.stringify(items))}'>${shown.map((m, i) => tile(m, i, per)).join('')}${more
      ? `<button type="button" class="vt-media-tile vt-media-more" data-vt-media-open="${shown.length}">
          <span class="vt-media-box"><span class="vt-media-count">+${more}</span><span>more</span></span><span class="vt-media-cap">${items.length} in all</span>
          <span class="vt-media-sr">, open the viewer at ${shown.length + 1}</span></button>` : ''}</div>`;
  }

  // ------------------------------------------------------------------ the built-in viewers
  // WHY object-fit: contain in the tile and the lightbox: an authored image is shown whole, never cropped to fit.
  register('image', {
    thumb: (media) => `<img src="${esc(media.url)}" alt="" loading="lazy" decoding="async" draggable="false">`,
    view(container, media) {
      const img = document.createElement('img');
      img.className = 'vt-lb-img';
      img.alt = caption(media);
      img.draggable = false;
      if (media.w && media.h) { img.width = media.w; img.height = media.h; }
      img.src = media.url;
      container.append(img);
      return zoomable(container, img, media);
    },
  });

  register('video', {
    // A frame, not a black box: preload="metadata" fetches the header and the first frame (Range), nothing more.
    thumb: (media) => `<video src="${esc(media.url)}#t=0.1" preload="metadata" muted playsinline aria-hidden="true"></video>
      <span class="vt-media-play">${G.play}</span>`,
    view(container, media, opts) {
      const video = document.createElement('video');
      video.className = 'vt-lb-video';
      video.controls = true;
      video.playsInline = true;
      // Off by default (sound and motion only when asked): opts or the media object may switch each one on.
      video.loop = !!pick('loop', media, opts);
      video.muted = !!pick('muted', media, opts);
      video.autoplay = !!pick('autoplay', media, opts);
      video.preload = 'metadata';
      video.setAttribute('aria-label', caption(media));
      video.src = media.url;
      container.append(video);
      return () => { video.pause(); video.removeAttribute('src'); video.load(); };
    },
  });
  const pick = (key, media, opts) => (media && media[key] != null ? media[key] : opts && opts[key]);

  // A load failure (img and video errors do not bubble; capture sees them): the tile shows a calm text state instead
  // of the browser's broken-image glyph, and the url is remembered so the next re-render starts in that state.
  document.addEventListener('error', (e) => {
    const el = e.target;
    if (!el || !(el instanceof HTMLImageElement || el instanceof HTMLVideoElement)) return;
    const box = el.closest('.vt-media-tile .vt-media-box');
    if (box) {
      failed.add(el.getAttribute('src').replace(/#t=[\d.]+$/, ''));
      box.closest('.vt-media-tile').dataset.state = 'error';
      box.innerHTML = brokenState("Couldn't load");
      return;
    }
    const stage = el.closest('.vt-lb-stage');
    if (stage) {
      failed.add(String(state.list[state.index] && state.list[state.index].url));
      stage.dataset.state = 'error';
      el.remove();
      stage.insertAdjacentHTML('beforeend', `<div class="vt-lb-msg">${brokenState("Couldn't load this file")}</div>`);
      sync();
    }
  }, true);

  // ------------------------------------------------------------------ the lightbox
  const state = { list: [], index: 0, opts: {}, opener: null, gridKey: null, cleanup: null, zoom: null };
  let dialog = null;

  function build() {
    dialog = document.createElement('dialog');
    dialog.className = 'vt-lightbox';
    dialog.setAttribute('aria-label', 'Media viewer');
    dialog.innerHTML = `<div class="vt-lb-bar">
        <span class="vt-lb-counter" aria-live="polite"></span>
        <p class="vt-lb-caption"></p>
        <button type="button" class="vt-lb-btn" data-lb="reset" aria-label="Reset zoom" title="Reset zoom (0)">${G.reset}</button>
        <a class="vt-lb-btn" data-lb="original" target="_blank" rel="noopener" aria-label="Open original" title="Open original">${G.out}</a>
        <button type="button" class="vt-lb-btn" data-lb="close" aria-label="Close" title="Close (Esc)">${G.close}</button>
      </div>
      <div class="vt-lb-body">
        <button type="button" class="vt-lb-btn vt-lb-nav" data-lb="prev" aria-label="Previous" title="Previous (←)">${G.prev}</button>
        <div class="vt-lb-stage"></div>
        <button type="button" class="vt-lb-btn vt-lb-nav" data-lb="next" aria-label="Next" title="Next (→)">${G.next}</button>
      </div>`;
    document.body.append(dialog);
    dialog.addEventListener('click', (e) => {
      const btn = e.target.closest('[data-lb]');
      if (btn) {
        const act = btn.dataset.lb;
        if (act === 'close') dialog.close();
        else if (act === 'prev') go(-1);
        else if (act === 'next') go(1);
        else if (act === 'reset' && state.zoom) state.zoom.reset();
        return;
      }
      // a click on the backdrop margin around the media (not on the media itself) closes, as every lightbox does
      if (e.target === dialog || e.target.classList.contains('vt-lb-body')) dialog.close();
    });
    dialog.addEventListener('keydown', onKey);
    dialog.addEventListener('close', onClose);
  }

  function onKey(e) {
    const inVideo = e.target instanceof HTMLVideoElement;  // a focused video keeps its own arrow keys (seek)
    // Esc is <dialog>'s own cancel too; handling it here as well makes it work for scripted (untrusted) key events
    if (e.key === 'Escape') { e.preventDefault(); dialog.close(); }
    else if (e.key === 'ArrowRight' && !inVideo) { e.preventDefault(); go(1); }
    else if (e.key === 'ArrowLeft' && !inVideo) { e.preventDefault(); go(-1); }
    else if ((e.key === '0' || e.key === 'Home') && state.zoom) { e.preventDefault(); state.zoom.reset(); }
    else if (e.key === 'Tab') {
      // The page behind is inert (showModal); this keeps Tab cycling inside the viewer instead of leaving for the
      // browser's own chrome.
      const items = [...dialog.querySelectorAll('button, a[href], video[controls]')].filter((el) => !el.hidden && !el.disabled && el.offsetParent !== null);
      if (!items.length) return;
      const first = items[0], last = items[items.length - 1];
      if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    }
  }

  function onClose() {
    teardown();
    // Focus goes back to the tile that opened the viewer. The poll may have replaced that node meanwhile: then the
    // same index of the same grid (same list) takes it.
    let back = state.opener && state.opener.isConnected ? state.opener : null;
    if (!back && state.gridKey != null) {
      const grid = [...document.querySelectorAll('.vt-media-grid[data-vt-media]')].find((g) => g.dataset.vtMedia === state.gridKey);
      back = grid && (grid.querySelector(`[data-vt-media-open="${state.openerIndex}"]`) || grid.querySelector('[data-vt-media-open]'));
    }
    if (back) back.focus({ preventScroll: true });
    state.opener = null;
  }

  function teardown() {
    if (typeof state.cleanup === 'function') { try { state.cleanup(); } catch (e) { /* a viewer's own cleanup */ } }
    state.cleanup = null;
    state.zoom = null;
    if (dialog) dialog.querySelector('.vt-lb-stage').replaceChildren();
  }

  function go(delta) {
    const n = state.list.length;
    if (n < 2) return;
    show((state.index + delta + n) % n);
  }

  function show(index) {
    teardown();
    state.index = index;
    const media = state.list[index];
    const stage = dialog.querySelector('.vt-lb-stage');
    delete stage.dataset.state;
    stage.dataset.kind = kindOf(media);
    const viewer = viewerFor(media);
    sync();  // the caption bar first: its height sets the stage's, which the viewer fits into
    if (failed.has(String(media.url)) && viewer) {
      stage.dataset.state = 'error';
      stage.innerHTML = `<div class="vt-lb-msg">${brokenState("Couldn't load this file")}</div>`;
    } else if (viewer) {
      const out = viewer.view(stage, media, state.opts);
      if (out && typeof out.reset === 'function') { state.zoom = out; state.cleanup = out.destroy; }
      else state.cleanup = out;
    } else {
      stage.innerHTML = `<div class="vt-lb-msg">${G.file}<span>No viewer for “${esc(kindOf(media) || 'this file')}” yet.</span>
        <a href="${esc(media.url)}" target="_blank" rel="noopener">Open ${esc(caption(media))}</a></div>`;
    }
    sync();
    preload(index);
  }

  function sync() {
    const media = state.list[state.index];
    const n = state.list.length;
    dialog.querySelector('.vt-lb-counter').textContent = `${state.index + 1} / ${n}`;
    const cap = dialog.querySelector('.vt-lb-caption');
    cap.textContent = caption(media);
    const orig = dialog.querySelector('[data-lb="original"]');
    orig.href = media.url;
    dialog.querySelector('[data-lb="reset"]').hidden = !state.zoom;
    for (const nav of dialog.querySelectorAll('.vt-lb-nav')) nav.hidden = n < 2;
  }

  /** The neighbours' images start loading now, so ← and → show them at once. Videos wait for their turn. */
  function preload(index) {
    const n = state.list.length;
    for (const j of new Set([(index + 1) % n, (index - 1 + n) % n])) {
      const m = state.list[j];
      if (j !== index && m && kindOf(m) === 'image' && !failed.has(String(m.url))) { const im = new Image(); im.decoding = 'async'; im.src = m.url; }
    }
  }

  function open(list, index, opts) {
    const items = (Array.isArray(list) ? list : []).filter((m) => m && m.url);
    if (!items.length) return;
    if (!dialog || !dialog.isConnected) build();
    state.list = items;
    state.opts = Object.assign({}, opts || {});
    state.opener = state.opts.opener || (document.activeElement !== document.body ? document.activeElement : null);
    state.gridKey = state.opts.gridKey != null ? state.opts.gridKey : null;
    state.openerIndex = state.opts.openerIndex != null ? state.opts.openerIndex : index;
    if (!dialog.open) dialog.showModal();
    show(Math.max(0, Math.min(items.length - 1, Number(index) || 0)));
    dialog.querySelector('[data-lb="close"]').focus({ preventScroll: true });
  }

  // One listener for every grid on the page, present and future (survives the 10 s innerHTML re-render).
  document.addEventListener('click', (e) => {
    const btn = e.target.closest && e.target.closest('[data-vt-media-open]');
    if (!btn) return;
    const grid = btn.closest('.vt-media-grid[data-vt-media]');
    if (!grid) return;
    let list;
    try { list = JSON.parse(grid.dataset.vtMedia); } catch (err) { return; }
    e.preventDefault();
    const index = Number(btn.dataset.vtMediaOpen) || 0;
    open(list, index, { opener: btn, gridKey: grid.dataset.vtMedia, openerIndex: index });
  });

  // ------------------------------------------------------------------ zoom and pan (images)
  /** Wheel, pinch and double-click zoom about the pointer; drag pans when zoomed; reset() fits again. The image is
   *  laid out fitted (CSS max-width/height) and only transformed, so "fitted" is always the layout box. */
  function zoomable(stage, img, media) {
    let s = 1, x = 0, y = 0;
    const pointers = new Map();
    let pinch = null, drag = null;
    // Fitted = the whole image inside the stage (contain). Small images grow up to FIT_UP so a 480 px scene is
    // readable, not blown up into mush; the size is set in px so zoom and pan work on a known box.
    function fit() {
      const nw = img.naturalWidth || media.w, nh = img.naturalHeight || media.h;
      if (!nw || !nh || !stage.clientWidth || !stage.clientHeight) return;
      const k = Math.min(stage.clientWidth / nw, stage.clientHeight / nh, ZOOM.fitUp);
      img.style.width = `${Math.floor(nw * k)}px`;
      img.style.height = `${Math.floor(nh * k)}px`;
      apply();
    }
    img.addEventListener('load', fit);
    const resized = typeof ResizeObserver === 'function' ? new ResizeObserver(fit) : null;
    if (resized) resized.observe(stage);
    const apply = () => {
      clamp();
      img.style.transform = s === 1 && !x && !y ? '' : `translate(${x}px, ${y}px) scale(${s})`;
      stage.dataset.zoomed = s > 1 ? '1' : '0';
    };
    function clamp() {
      // keep the image covering the stage's middle: pan is limited to how far the scaled image overhangs the stage
      const w = img.offsetWidth * s, h = img.offsetHeight * s;
      const mx = Math.max(0, (w - stage.clientWidth) / 2), my = Math.max(0, (h - stage.clientHeight) / 2);
      x = Math.max(-mx, Math.min(mx, x));
      y = Math.max(-my, Math.min(my, y));
    }
    function zoomAt(next, cx, cy) {
      next = Math.max(1, Math.min(ZOOM.max, next));
      // the image's layout centre (untransformed): offsetLeft/Top within the stage plus half its size
      const r = stage.getBoundingClientRect();
      const ox = r.left + img.offsetLeft + img.offsetWidth / 2, oy = r.top + img.offsetTop + img.offsetHeight / 2;
      const k = next / s;
      x = cx - ox - k * (cx - ox - x);
      y = cy - oy - k * (cy - oy - y);
      s = next;
      if (s === 1) { x = 0; y = 0; }
      apply();
    }
    const onWheel = (e) => { e.preventDefault(); zoomAt(s * Math.exp(-e.deltaY * 0.0025), e.clientX, e.clientY); };
    const onDbl = (e) => { e.preventDefault(); zoomAt(s > 1 ? 1 : ZOOM.step, e.clientX, e.clientY); };
    const onDown = (e) => {
      if (e.target !== img) return;
      pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
      img.setPointerCapture(e.pointerId);
      if (pointers.size === 2) {
        const [a, b] = [...pointers.values()];
        pinch = { d: Math.hypot(a.x - b.x, a.y - b.y) || 1, s };
        drag = null;
      } else if (s > 1) drag = { x: e.clientX - x, y: e.clientY - y };
    };
    const onMove = (e) => {
      if (!pointers.has(e.pointerId)) return;
      pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
      if (pinch && pointers.size === 2) {
        const [a, b] = [...pointers.values()];
        zoomAt(pinch.s * (Math.hypot(a.x - b.x, a.y - b.y) / pinch.d), (a.x + b.x) / 2, (a.y + b.y) / 2);
      } else if (drag) { x = e.clientX - drag.x; y = e.clientY - drag.y; apply(); }
    };
    const onUp = (e) => { pointers.delete(e.pointerId); if (pointers.size < 2) pinch = null; if (!pointers.size) drag = null; };
    stage.addEventListener('wheel', onWheel, { passive: false });
    stage.addEventListener('dblclick', onDbl);
    img.addEventListener('pointerdown', onDown);
    img.addEventListener('pointermove', onMove);
    img.addEventListener('pointerup', onUp);
    img.addEventListener('pointercancel', onUp);
    fit();
    return {
      reset() { s = 1; x = 0; y = 0; apply(); },
      zoomAt,
      get scale() { return s; },
      fit,
      destroy() {
        if (resized) resized.disconnect();
        stage.removeEventListener('wheel', onWheel); stage.removeEventListener('dblclick', onDbl); delete stage.dataset.zoomed;
      },
    };
  }

  VT.media = {
    register,
    thumbs,
    open,
    close: () => { if (dialog && dialog.open) dialog.close(); },
    kinds: () => [...viewers.keys()],
    reserved: () => [...RESERVED],
    caption,
    /** For checks and hosts: the open viewer's state (null when closed). */
    current: () => (dialog && dialog.open ? { index: state.index, total: state.list.length, media: state.list[state.index], dialog } : null),
  };
})();
