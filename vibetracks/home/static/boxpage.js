/* Vibe Tracks home · the page of a box's site a track shows, and the address that names it (PEP 0028 §8).

   Zach, 2026-11-25: "In vibe tracks I like how when you go to the track it opens straight on the dashboard page."

   The address names the track and the page in its site:
     #/track/<id>               the page the track opens on: its dashboard (dashboard/) when the site has one, else
                                its landing (GET tree.json's site_default)
     #/track/<id>/landing       the landing (the site's index.html, or the README of a box with no site)
     #/track/<id>/<path>        any other page of the site, as its own path (#/track/<id>/comparison/)
   The frame host (box-frame.html) says which page the frame is on; boxes.js puts it in the address with replaceState,
   so the frame's own navigation is the one history entry, and Back, Forward and a reload keep the page.

   Pure functions only. Loaded by the page as a plain script (VT.boxPage) and by node as a module
   (tests/test_box_dashboard_first.py). */
(function (root) {
  'use strict';
  /** The route's word for the landing. WHY a word and not "index.html": it reads as what it is in the address bar, and a
   *  box's own top-level folder named like it is still reachable as "landing/" (a path ends in "/" or a file name). */
  const LANDING = 'landing';
  const DEFAULT_REQUEST = '__vt_default';
  const EARLY_REQUEST = '__vt_early';

  /** A path in a box's site as two are compared: no leading "/", no trailing "index.html" ("dashboard/index.html" and
   *  "dashboard/" are one page, so are "index.html" and ""). */
  const norm = (path) => String(path || '').replace(/^\/+/, '').replace(/(^|\/)index\.html$/, '$1');

  /** The site path a route's page names: "" the page the track opens on (`home`, its site_default), "landing" the
   *  landing, anything else itself. */
  function pathOf(page, home) {
    const p = String(page || '');
    if (!p) return norm(home);
    if (p === LANDING) return '';
    return norm(p);
  }

  /** The route's page for the site path the frame is on: the page the track opens on is "" (the bare address), the
   *  landing "landing", anything else its own path. pathOf(pageOf(p, h), h) is p, normalised. */
  function pageOf(path, home) {
    const p = norm(path);
    if (p === norm(home)) return '';
    if (p === '') return LANDING;
    return p;
  }

  /** The address of a track's page, with the route's query (the side peek's) when there is one. */
  function hashOf(id, page, query) {
    const tail = page ? `/${String(page).split('/').map(encodeURIComponent).join('/')}` : '';
    return `#/track/${encodeURIComponent(id)}${tail}${query ? `?${query}` : ''}`;
  }

  /** What the frame host reports, read: the box and the page of its site an href on the box's origin is
   *  ({box, path, search, hash}; internal reload and default selection stamps dropped), or null off the box's site. */
  function at(href) {
    const m = /^\/box\/([^/?#]+)\/([^?#]*)(\?[^#]*)?(#.*)?$/.exec(String(href || ''));
    if (!m) return null;
    let box, path;
    try { box = decodeURIComponent(m[1]); path = decodeURIComponent(m[2]); } catch (e) { return null; }
    const params = new URLSearchParams((m[3] || '').slice(1));
    params.delete('v');
    params.delete(DEFAULT_REQUEST);
    params.delete(EARLY_REQUEST);
    const search = params.toString();
    return { box, path: norm(path), search: search ? `?${search}` : '', hash: m[4] && m[4] !== '#' ? m[4] : '' };
  }

  function defaultKeyOf(href) {
    const params = new URLSearchParams(href.split('#')[0].split('?')[1]);
    const early = params.get(EARLY_REQUEST);
    if (/^[0-9a-f]{40}$/.test(early)) return early;
    const key = params.get(DEFAULT_REQUEST);
    return /^[0-9a-f]{40}(?:\+[0-9]+(?:\.[0-9]+)+)?$/.test(key) ? key : '';
  }

  /** The href of a page of a box's site, on the box's origin: `path` from pathOf, `version` its reload stamp, `keep`
   *  the search and hash the frame was on (a live reload stays on the dashboard's open tab). */
  function hrefOf(id, path, version, keep, implicit = false, early = '') {
    const params = new URLSearchParams(keep && keep.search ? keep.search.slice(1) : '');
    if (version) params.set('v', version);
    if (implicit) params.set(DEFAULT_REQUEST, '1');
    if (early) params.set(EARLY_REQUEST, early);
    const search = params.toString();
    const enc = String(path || '').split('/').map(encodeURIComponent).join('/');
    return `/box/${encodeURIComponent(id)}/${enc}${search ? `?${search}` : ''}${keep && keep.hash ? keep.hash : ''}`;
  }

  const api = { LANDING, norm, pathOf, pageOf, hashOf, at, hrefOf, defaultKeyOf };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  if (root && root.VT) root.VT.boxPage = api;
  else if (root) root.VTBoxPage = api;
})(typeof window !== 'undefined' ? window : globalThis);
