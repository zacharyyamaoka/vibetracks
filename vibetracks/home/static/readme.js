/* VT.readme · the track README at the top of its Overview (2026-10-14; docs/peps/0006, "README").

   Zach, Oct 14: "Important on the overview, we need like a 'README' as well. The numbers are good for quantitative,
   but how to communicate the qualitative". The note says `vibe-readme: <abs .md>`; the track's own loop keeps the file.

   STOCK PARTS: marked 18.1.1 (MIT) parses, DOMPurify 3.4.17 (Apache-2.0 / MPL-2.0) sanitises, both vendored under
   static/vendor/ and loaded lazily the first time a page has a README. Nothing is ever put on the page unsanitised.
   WHY not a hand-written parser: Markdown has a long tail (tables, nested lists, code fences) and HTML in Markdown is
   an injection path; both are solved problems.

   CONTRACT
     VT.readme.block(track, info) -> HTML string (a part: it survives the home's whole-page re-render)
       info = {path: the README's bundle ref (refs.readme), href: its URL, mtime: null}, or null (track.js); with
       note: true it is the track's own note (refs.note): no vibe-readme means the note's body is the README (PEP 0011
       §2.1), shown without its front matter, and nothing at all when the body is empty
     VT.readme.after(main): measures whether the collapsed body hides anything (the "Show all" control shows only then)
     VT.readme.lib() -> Promise<{marked, DOMPurify}>   VT.readme.html(markdown, {track, dir}) -> sanitised HTML string
   The file is fetched from info.href (the bundle ref, f/… or evidence/…) once per bundle. Collapsed by default to
   about its first 12 lines, so the KPIs stay above the fold; "Show all" opens it for this visit. Headings move one
   level down (the README's # is the page's h2), since the track title is the page's h1. Relative images are bundle
   refs beside the README; relative links are not followed (they would land on the page's own routes)
   and keep their target in a title. */
(function () {
  'use strict';
  const VT = (window.VT = window.VT || {});
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const SCRIPT = document.currentScript && document.currentScript.src;
  const LIBS = [['marked', 'vendor/marked/marked.umd.js'], ['DOMPurify', 'vendor/dompurify/purify.min.js']];
  const docs = {};           // href -> {key, html, error, inflight}
  const open = new Set();    // tracks whose README is expanded on this visit
  let libs = null, parser = null, context = null;

  /** marked and DOMPurify, from window when a host already loaded them (Storybook), else the vendored files. */
  function lib() {
    if (libs) return libs;
    const base = SCRIPT ? new URL('./', SCRIPT).href : new URL('static/', document.baseURI).href;
    libs = Promise.all(LIBS.map(([name, file]) => (window[name] ? Promise.resolve() : new Promise((resolve, reject) => {
      const tag = document.createElement('script');
      tag.src = base + file;
      tag.onload = () => resolve();
      tag.onerror = () => reject(new Error(`could not load ${file}`));
      document.head.appendChild(tag);
    })))).then(() => ({ marked: window.marked, DOMPurify: window.DOMPurify }));
    libs.catch(() => { libs = null; });
    return libs;
  }

  function setup(m, purify) {
    if (parser) return parser;
    parser = new m.Marked({ gfm: true, breaks: false,
      walkTokens(token) { if (token.type === 'heading') token.depth = Math.min(6, token.depth + 1); } });
    purify.addHook('afterSanitizeAttributes', (node) => {
      if (!context) return;
      if (node.tagName === 'A' && node.hasAttribute('href')) {
        const href = node.getAttribute('href');
        if (/^(https?:|mailto:)/i.test(href)) { node.setAttribute('target', '_blank'); node.setAttribute('rel', 'noopener noreferrer'); }
        else { node.removeAttribute('href'); node.setAttribute('title', `${href} (a link inside the README; not followed here)`); node.classList.add('vt-rd-deadlink'); }
      }
      if (node.tagName === 'IMG' && node.hasAttribute('src')) {
        const src = node.getAttribute('src');
        if (!/^(https?:|data:|blob:)/i.test(src)) {
          // WHY a bundle ref: a README's image is a file beside it in the space, reached the way the README itself is
          // (f/… under vt serve, evidence/… in an export); an absolute path names one machine's disk and is not shown
          const ref = context.ref && VT.B ? VT.B.ref(VT.B.refJoin(context.ref, decodeURIComponent(src))) : null;
          if (ref) node.setAttribute('src', ref);
          else { node.removeAttribute('src'); node.setAttribute('alt', `${node.getAttribute('alt') || 'image'} (${src}: not in this bundle)`); }
        }
        node.setAttribute('loading', 'lazy');
        node.setAttribute('decoding', 'async');
      }
    });
    return parser;
  }

  /** Markdown -> sanitised HTML (lib() must have resolved). opts.ref (the README's bundle ref) resolves relative images. */
  function html(markdown, opts) {
    const m = window.marked, purify = window.DOMPurify;
    if (!m || !purify) throw new Error('marked and DOMPurify are not loaded');
    const p = setup(m, purify);
    context = { track: (opts && opts.track) || null, dir: (opts && opts.dir) || null, ref: (opts && opts.ref) || null };
    try {
      return purify.sanitize(p.parse(String(markdown || '')), {
        USE_PROFILES: { html: true },
        FORBID_TAGS: ['style', 'form', 'input', 'button', 'textarea', 'select', 'iframe', 'object', 'embed'],
        FORBID_ATTR: ['style', 'id', 'name'],
      });
    } finally { context = null; }
  }

  function load(t, info) {
    const key = `${info.href}@${info.mtime}`;
    let e = docs[info.href];
    if (e && (e.key === key || e.inflight)) return e;
    e = docs[info.href] = { key, html: e ? e.html : null, error: null, inflight: true };
    const dir = String(info.path || '').replace(/\/[^/]*$/, '');
    Promise.all([lib(), fetch(info.href, { cache: 'no-store' }).then(async (r) => {
      const body = await r.text();
      if (!r.ok) { let why = body; try { why = JSON.parse(body).error || body; } catch (err) { /* plain text */ } throw new Error(why || `HTTP ${r.status}`); }
      return body;
    })]).then(([, text]) => {
      // WHY strip the front matter: it is the note's contract (vibe-* keys), shown by the parts it feeds, not prose
      const body = info.note ? String(text).replace(/^\uFEFF?---\r?\n[\s\S]*?\r?\n---[ \t]*(\r?\n|$)/, '') : text;
      e.empty = !!info.note && !body.trim();
      e.html = e.empty ? '' : html(body, { track: t.id, dir, ref: info.path });
      e.error = null;
    })
      .catch((err) => { e.error = err && err.message ? err.message : String(err); })
      .finally(() => { e.inflight = false; if (VT.render) VT.render(); });
    return e;
  }

  /** The README block of a track's Overview, or '' when its note declares none. */
  function block(t, info) {
    if (!info) return '';
    const updated = info.mtime != null ? `updated ${VT.ago ? VT.ago(new Date(info.mtime * 1000).toISOString()) : ''}` : '';
    // WHY info.label (polish W-08): a host-local README's ref is an opaque key; the reader gets its file name and "on
    // this machine only" (track.js, VT.B.refLabel), never the key, in the text or its hover
    const where = info.label || info.path;
    const src = info.note ? 'the note\'s body' : updated || where;
    const head = (extra) => `<div class="vt-rd-h"><span class="vt-rd-l">README</span><span class="vt-rd-src" title="${esc(where)}">${esc(src)}</span>${extra || ''}</div>`;
    if (info.missing) return `<section class="vt-rd vt-rd-msg" data-testid="vt-readme">${head()}<p class="pg-p unk pg-wrap">The note declares a README that does not exist: ${esc(where)}</p></section>`;
    if (info.too_big) return `<section class="vt-rd vt-rd-msg" data-testid="vt-readme">${head()}<p class="pg-p unk pg-wrap">The README is ${esc(Math.round(info.bytes / 1024))} KB, over the 256 KB a README is shown up to: ${esc(where)}</p></section>`;
    const e = load(t, info);
    if (e.empty) return '';
    if (e.html == null) return `<section class="vt-rd" data-testid="vt-readme" data-state="${e.error ? 'error' : 'loading'}">${head()}<p class="pg-p ${e.error ? 'unk pg-wrap' : 'faint'}">${e.error ? 'The README could not be read: ' + esc(e.error) : 'Reading the README…'}</p></section>`;
    const isOpen = open.has(t.id);
    const toggle = `<button class="vt-rd-more" data-act="readme" data-id="${esc(t.id)}" aria-expanded="${isOpen}" aria-controls="vt-rd-body" data-testid="vt-readme-more">${isOpen ? 'Show less' : 'Show all'}</button>`;
    return `<section class="vt-rd${isOpen ? ' open' : ''}" data-testid="vt-readme" data-state="ready" aria-label="README">${head()}
      <div class="vt-rd-body" id="vt-rd-body" data-testid="vt-readme-body">${e.html}</div>${toggle}</section>`;
  }

  /** "Show all" only when the collapsed body hides something. */
  function after(main) {
    const sec = main && main.querySelector('.vt-rd[data-state="ready"]');
    if (!sec) return;
    const body = sec.querySelector('.vt-rd-body');
    const fits = !sec.classList.contains('open') && body.scrollHeight <= body.clientHeight + 2;
    sec.classList.toggle('fits', fits);
  }

  VT.readme = { lib, html, block, after, open };
  VT.actions = VT.actions || {};
  VT.actions.readme = (el) => { const id = el.dataset.id; if (open.has(id)) open.delete(id); else open.add(id); };
})();
