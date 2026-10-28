/* VT.readme · the track README at the top of its Overview (2026-10-14; docs/peps/0006, "README").

   Zach, Oct 14: "Important on the overview, we need like a 'README' as well. The numbers are good for quantitative,
   but how to communicate the qualitative". The note says `vibe-readme: <abs .md>`; the track's own loop keeps the file.

   STOCK PARTS: marked 18.1.1 (MIT) parses, DOMPurify 3.4.17 (Apache-2.0 / MPL-2.0) sanitises, both vendored under
   static/vendor/ and loaded lazily the first time a page has a README. Nothing is ever put on the page unsanitised.
   WHY not a hand-written parser: Markdown has a long tail (tables, nested lists, code fences) and HTML in Markdown is
   an injection path; both are solved problems.

   CONTRACT
     VT.readme.block(track, info, opts) -> HTML string (a part: it survives the home's whole-page re-render)
       info = {path: the README's bundle ref (refs.readme), href: its URL, mtime: null}, or null (track.js); with
       note: true it is the track's own note (refs.note): no vibe-readme means the note's body is the README (PEP 0011
       §2.1), shown without its front matter, and nothing at all when the body is empty
       opts.lead === 'hero': the README without its first paragraph, which the page's hero shows (VT.readme.lead)
     VT.readme.lead(track, info) -> the sanitised inline HTML of the intro's first paragraph (only when the README's
       first block is a <p> before any heading), '' while the README is still being read, null when there is none
     VT.readme.after(main): after each render, the README's videos the page drew first are put back (a re-render never
       restarts a clip); nothing is measured any more since the per-section collapse
     VT.readme.lib() -> Promise<{marked, DOMPurify}>   VT.readme.html(markdown, {track, dir, ref}) -> sanitised HTML string
   The file is fetched from info.href (the bundle ref, f/… or evidence/…) once per bundle.

   Zach, Oct 27: "these README's are like really really dense text that I cannot read anything at a glance. They should
   instead be like media rich, using headers, etc. so I can at a glance quickly get a sense for what is going on". So the
   README is cut into FLAT sections, one at each heading (h2, h3, h4; the intro before the first heading is its own).
   Each shows its heading and first block; anything more sits behind that section's own "Show more".
   WHY flat, not nested: an h2's button would otherwise hide its sub-sections' headings, the very thing a reader scans;
   flat keeps every heading on the page. WHY a Set of keys, not the DOM: the page re-renders its whole HTML every 10 s.
   Headings move one level down (the README's # is the page's h2), since the track title is the page's h1. An image
   whose file is .mp4/.webm/.mov becomes a muted, looping <video> with controls. Relative images are bundle refs beside
   the README; relative links are not followed (they would land on the page's own routes) and keep their target in a
   title. */
(function () {
  'use strict';
  const VT = (window.VT = window.VT || {});
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const SCRIPT = document.currentScript && document.currentScript.src;
  const LIBS = [['marked', 'vendor/marked/marked.umd.js'], ['DOMPurify', 'vendor/dompurify/purify.min.js']];
  const docs = {};           // href -> {key, html, model, error, inflight}
  const open = new Set();    // `<track id>#<section key>` of every section expanded on this visit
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

  const VIDEO = /\.(mp4|webm|mov)(?:[?#].*)?$/i;
  /** Sanitised HTML with each <img> that names a video file turned into a <video> (and scrollable boxes focusable). The element is built here from the
   *  sanitised img's resolved src and alt (a scheme-less bundle ref, or http(s)/blob), never from the README's markup. */
  function videos(sanitised) {
    const tpl = document.createElement('template');
    tpl.innerHTML = sanitised;
    for (const img of tpl.content.querySelectorAll('img[src]')) {
      const src = img.getAttribute('src');
      if (!VIDEO.test(src) || (/^[a-z][a-z0-9+.-]*:/i.test(src) && !/^(https?|blob):/i.test(src))) continue;
      const video = document.createElement('video');
      video.setAttribute('src', src);
      for (const flag of ['controls', 'muted', 'loop', 'playsinline']) video.setAttribute(flag, '');
      video.setAttribute('preload', 'metadata');
      video.setAttribute('aria-label', img.getAttribute('alt') || 'video');
      img.replaceWith(video);
    }
    // WHY tabindex: a code block or table wider than the card scrolls inside its own box, and a keyboard reader must be
    // able to focus that box to scroll it (axe: scrollable-region-focusable)
    for (const box of tpl.content.querySelectorAll('pre, table')) box.setAttribute('tabindex', '0');
    return tpl.innerHTML;
  }

  /** Markdown -> sanitised HTML (lib() must have resolved). opts.ref (the README's bundle ref) resolves relative images. */
  function html(markdown, opts) {
    const m = window.marked, purify = window.DOMPurify;
    if (!m || !purify) throw new Error('marked and DOMPurify are not loaded');
    const p = setup(m, purify);
    context = { track: (opts && opts.track) || null, dir: (opts && opts.dir) || null, ref: (opts && opts.ref) || null };
    try {
      return videos(purify.sanitize(p.parse(String(markdown || '')), {
        USE_PROFILES: { html: true },
        FORBID_TAGS: ['style', 'form', 'input', 'button', 'textarea', 'select', 'iframe', 'object', 'embed'],
        FORBID_ATTR: ['style', 'id', 'name'],
      }));
    } finally { context = null; }
  }

  const slug = (s) => String(s || '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
  /** The sanitised HTML cut into flat sections at h2, h3 and h4; the intro (before the first heading) is section 0 when
   *  it has content. A section is {key, head, title, blocks}; a block {tag, html, inner}. key = heading slug + the
   *  section's position, stable while the README's headings are. */
  function sections(sanitised) {
    const tpl = document.createElement('template');
    tpl.innerHTML = sanitised;
    const out = [];
    let cur = { key: 'intro-0', head: '', title: '', blocks: [] };
    const flush = () => { if (cur.head || cur.blocks.length) out.push(cur); };
    let n = 0;
    for (const node of tpl.content.childNodes) {
      if (node.nodeType === 1 && /^H[234]$/.test(node.tagName)) {
        flush();
        cur = { key: `${slug(node.textContent)}-${++n}`, head: node.outerHTML, title: node.textContent.trim(), blocks: [] };
        continue;
      }
      if (node.nodeType === 3 && !node.textContent.trim()) continue;
      cur.blocks.push(node.nodeType === 1 ? { tag: node.tagName, html: node.outerHTML, inner: node.innerHTML } : { tag: '#text', html: esc(node.textContent), inner: esc(node.textContent) });
    }
    flush();
    return out;
  }
  const norm = (s) => String(s || '').replace(/\s+/g, ' ').trim().toLowerCase();
  /** The intro's first block when it is a paragraph with words in it (a lone image is not a lead), else null. The intro
   *  is the text before the first heading, or under a first heading that only repeats the track's title (`# ClaudeParty`
   *  atop the note): the page's h1 already says it. */
  function leadOf(secs, title) {
    const intro = secs[0];
    const titled = intro && intro.head && title != null && norm(intro.title) === norm(title);
    const first = intro && (!intro.head || titled) && intro.blocks[0];
    return first && first.tag === 'P' && first.inner.replace(/<[^>]*>/g, '').trim() ? first : null;
  }

  function load(t, info) {
    const key = `${info.href}@${info.mtime}`;
    let e = docs[info.href];
    if (e && (e.key === key || e.inflight)) return e;
    e = docs[info.href] = { key, html: e ? e.html : null, model: e ? e.model : null, error: null, inflight: true };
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
      e.model = sections(e.html);
      e.error = null;
    })
      .catch((err) => { e.error = err && err.message ? err.message : String(err); })
      .finally(() => { e.inflight = false; if (VT.render) VT.render(); });
    return e;
  }

  /** The README's lead paragraph (inline HTML) for the page's hero: '' while it is being read, null when there is none. */
  function lead(t, info) {
    if (!info || info.missing || info.too_big) return null;
    const e = load(t, info);
    if (e.html == null) return e.error ? null : '';
    if (e.empty) return null;
    const first = leadOf(e.model, t.title);
    return first ? first.inner : null;
  }

  /** One section: heading, first block, and the rest behind its own button. */
  function sectionHtml(t, sec, index, blocks) {
    const [first, ...rest] = blocks;
    const key = `${t.id}#${sec.key}`;
    const isOpen = rest.length > 0 && open.has(key);
    const restId = `vt-rd-${slug(t.id)}-${index}`;
    const more = !rest.length ? '' : `<div class="vt-rd-rest" id="${esc(restId)}" data-testid="vt-readme-rest"${isOpen ? '' : ' hidden'}>${rest.map((b) => b.html).join('')}</div>`
      + `<button class="vt-rd-more" data-act="readme" data-key="${esc(key)}" aria-expanded="${isOpen}" aria-controls="${esc(restId)}"${sec.title ? ` aria-label="${isOpen ? 'Show less' : 'Show more'} of ${esc(sec.title)}"` : ''} data-testid="vt-readme-more">${isOpen ? 'Show less' : 'Show more'}</button>`;
    return `<div class="vt-rd-s" data-testid="vt-readme-section" data-open="${isOpen}">${sec.head}${first ? first.html : ''}${more}</div>`;
  }

  /** The README block of a track's Overview, or '' when its note declares none. */
  function block(t, info, opts) {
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
    // WHY the hero's paragraph is dropped here, not hidden: it must not be on the page twice (and not in the a11y tree)
    // (a first heading that only repeats the title goes with it: the hero sits under the page's h1)
    const hero = !!(opts && opts.lead === 'hero') && !!leadOf(e.model, t.title);
    const model = hero && e.model[0].head ? [Object.assign({}, e.model[0], { head: '', title: '' })].concat(e.model.slice(1)) : e.model;
    const parts = model.map((sec, i) => sectionHtml(t, sec, i, hero && i === 0 ? sec.blocks.slice(1) : sec.blocks))
      .filter((_, i) => !(hero && i === 0 && model[0].blocks.length === 1));
    if (!parts.length) return '';
    return `<section class="vt-rd" data-testid="vt-readme" data-state="ready" aria-label="README">${head()}
      <div class="vt-rd-body" data-testid="vt-readme-body">${parts.join('')}</div></section>`;
  }

  /** After each render: a README's videos are the ones the page drew first, put back in place. WHY: the page redraws
   *  its whole HTML every 10 s, and a fresh <video> would start over (a clip playing, or paused by the reader mid-way,
   *  jumped back to 0); the same element moved back within the render keeps its time, its sound and its play state. */
  const kept = new Map();      // `${src}|${n}` -> the first <video> drawn for that source (the n-th of that source)
  function after(main) {
    const box = main && main.querySelector('[data-testid="vt-readme"]');
    if (!box) return;
    const seen = new Map();
    for (const v of box.querySelectorAll('video[src]')) {
      const src = v.getAttribute('src'), n = seen.get(src) || 0;
      seen.set(src, n + 1);
      const key = `${src}|${n}`, old = kept.get(key);
      if (old && old !== v) v.replaceWith(old);
      else kept.set(key, v);
    }
  }

  VT.readme = { lib, html, block, lead, after, open };
  VT.actions = VT.actions || {};
  VT.actions.readme = (el) => { const key = el.dataset.key; if (open.has(key)) open.delete(key); else open.add(key); };
})();
