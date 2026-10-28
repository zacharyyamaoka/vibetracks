/* Vibe Tracks on vibetracks.dev · your own view (PEP 0011b, amended 2026-10-27: the owner's view online, one identity).

   Zach, Oct 27: "I should be able to like login to vibetracks.dev into my account and see what I see locally". The
   machine that writes your home space puts the owner bundle it computes (the very bundle vt serve shows) into your own
   prefix, as the folder-sync project vibetracks (vibetracks/core/online.py). The Worker puts this script into the SAME
   page vt serve shows, right before the page's app.js, and this script reads that copy through the one account's own
   API, mounted on this site at /fs/ (folder-sync-accounts, PEP 0003 §3.3), with this site's cookie:

     GET /fs/v1/me                                             who is signed in (401: nobody)
     GET /fs/v1/folders/vibetracks?owner=<id>                  the machines that put your view online
     GET /fs/v1/folders/vibetracks/files/<host>/bundle/<p>     that machine's owner bundle: bundle.json, state.json, …
     GET /fs/v1/folders/<space>/files/<host>/<path>            a file its refs name, f/<space>/<self|host>/<path>

   and points the page's own data seam at it (VT.B.base, VT.B.urlFor, VT.B.source). The page then renders exactly as on
   vt serve, display only (P6: the copy carries no capability, so no control is drawn). Signing in is the account's own
   page (/fs/signin); signing out is POST /fs/v1/sign-out. Every request carries X-Folder-Sync: 1 and
   X-Folder-Sync-User, the user this page shows (PEP 0003 §3.3).

   WHY every read also names ?owner=<that user>: one browser has one cookie, so a tab opened as A would read B's files
   once B signs in elsewhere; a read that names A is refused to B's session (404), never shown under A's name.
   WHY nothing else to check here: the account service reads only the session's own folder, with a key it scopes to it,
   so the only files this page can ever be handed are the signed-in person's own.
   Never asked for: f/local/… (a {local} or {repo, path} file stays on its machine; the page says "on <it> only"). */
(function () {
  'use strict';
  const VT = typeof window !== 'undefined' ? window.VT : null;
  const B = VT && VT.B;
  if (!B || typeof document === 'undefined') return;
  /** The copy's folder-sync project and its folder there (vibetracks/core/online.py PROJECT and BUNDLE). */
  const PROJECT = 'vibetracks';
  const BUNDLE = 'bundle/';
  const SPACE = /^[a-z0-9][a-z0-9-]{0,62}$/;
  const HOST = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
  const LINKS = '<a href="/privacy" data-testid="vt-link-privacy">Privacy</a> · <a href="/terms" data-testid="vt-link-terms">Terms</a>';
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const enc = (path) => path.split('/').map(encodeURIComponent).join('/');

  let me = null;       // /fs/v1/me: {user: {id, email, name}}
  let views = [];      // [{host, name, updated}], newest first
  let shown = null;    // the view on screen

  const hold = { release: null, open: false };
  const gate = new Promise((resolve) => { hold.release = resolve; });
  const asked = (accept) => ({ Accept: accept, 'X-Folder-Sync': '1', 'X-Folder-Sync-User': me ? me.user.id : '' });
  // WHY a gate, not an error: until there is something to show the page waits ("Reading the bundle…") under the card
  B.source = async ({ path, kind }) => {
    await gate;
    const url = B.ref(path);
    if (!url) throw new Error(`not a bundle path: ${path}`);
    return fetch(url, { headers: asked(kind === 'json' ? 'application/json' : '*/*'), cache: 'no-cache', credentials: 'same-origin' });
  };
  /** A bundle path as the account service's URL: the copy's own files, and the space files its refs name. */
  B.urlFor = (path) => {
    if (!shown || !me || typeof path !== 'string') return null;
    const owner = `?owner=${encodeURIComponent(me.user.id)}`;
    if (path.startsWith('f/')) {
      const [, space, holder, ...rest] = path.split('/');
      const host = holder === 'self' ? shown.host : holder;
      // a host-local ref (f/local/…) or anything not a space's file: the copy's own folder, where it answers 404
      if (space === 'local' || !SPACE.test(space || '') || !HOST.test(host || '') || !rest.length) return null;
      return `/fs/v1/folders/${encodeURIComponent(space)}/files/${host}/${enc(rest.join('/'))}${owner}`;
    }
    return `/fs/v1/folders/${PROJECT}/files/${shown.host}/${BUNDLE}${enc(path)}${owner}`;
  };

  const node = (html) => { const t = document.createElement('template'); t.innerHTML = html.trim(); return t.content.firstElementChild; };
  const cover = node('<div class="vt-acct-cover" data-testid="vt-acct-cover" hidden><div class="vt-acct-card" role="status"></div></div>');
  const pill = node('<div class="vt-acct" data-testid="vt-acct" hidden></div>');
  const cardBox = () => cover.querySelector('.vt-acct-card');
  function card(html) { cardBox().innerHTML = `${html}<p class="vt-acct-foot">${LINKS}</p>`; cover.hidden = false; }
  const pickKey = () => `vt:acct:view:${me && me.user && me.user.id}`;
  function remember(host) { try { localStorage.setItem(pickKey(), host); } catch (e) { /* a private window: not kept */ } }
  function remembered() { try { return localStorage.getItem(pickKey()); } catch (e) { return null; } }

  function open(view) {
    const first = !hold.open;
    shown = view;
    hold.open = true;
    B.base = `/fs/v1/folders/${PROJECT}/files/${view.host}/${BUNDLE}`;
    // the other machines' copies, named in the freshness line (bundle.js B.freshness), never shown at once
    B.also = views.filter((v) => v.host !== view.host).map((v) => ({ name: v.name, at: v.updated }));
    cover.hidden = true;
    renderPill();
    if (first) { hold.release(); return; }
    if (B.forget) B.forget();
    B.bundle = null; B.state = null;
    if (VT.refresh) VT.refresh();
  }

  function renderPill() {
    if (!me) { pill.hidden = true; return; }
    const pick = views.length > 1
      ? `<select data-testid="vt-acct-pick" aria-label="Whose computer's view">${views.map((v) => `<option value="${esc(v.host)}"${shown && v.host === shown.host ? ' selected' : ''}>${esc(`from ${v.name}`)}</option>`).join('')}</select>`
      : '';
    pill.innerHTML = `<span class="vt-acct-who" data-testid="vt-acct-email" title="Signed in as ${esc(me.user.email)}">${esc(me.user.email)}</span>${pick}`
      + '<button data-testid="vt-acct-signout">Sign out</button>';
    pill.hidden = false;
    const select = pill.querySelector('[data-testid="vt-acct-pick"]');
    if (select) select.onchange = () => { remember(select.value); open(views.find((v) => v.host === select.value)); };
    pill.querySelector('[data-testid="vt-acct-signout"]').onclick = async () => {
      try {
        await fetch('/fs/v1/sign-out', { method: 'POST', credentials: 'same-origin', headers: { ...asked('application/json'), 'Content-Type': 'application/json' }, body: '{}' });
      } finally {
        // WHY a reload: nothing of one person's tracks may outlive their session in this tab
        location.replace('/');
      }
    };
  }

  async function getJson(url) {
    const r = await fetch(url, { credentials: 'same-origin', cache: 'no-store', headers: asked('application/json') });
    const body = await r.json().catch(() => null);
    return { status: r.status, body };
  }

  /** The machines that put this person's view online, newest first: each host whose folder holds bundle/bundle.json. */
  async function loadViews() {
    const { status, body } = await getJson(`/fs/v1/folders/${PROJECT}?owner=${encodeURIComponent(me.user.id)}`);
    if (status === 404 || status === 401) return [];
    if (status !== 200 || !body) throw new Error(`HTTP ${status}`);
    // WHY the owner check: a page's read can come back for another person who signed in meanwhile (PEP 0003 review r2 #1)
    if (body.owner !== me.user.id) throw new Error('signed in as someone else now: reload the page');
    const names = new Map((body.hosts || []).map((h) => [h.id, h.name || String(h.id).slice(0, 8)]));
    return (body.files || []).filter((f) => f.path === `${BUNDLE}bundle.json` && HOST.test(f.host))
      .map((f) => ({ host: f.host, name: names.get(f.host) || f.host.slice(0, 8), updated: f.writtenAt }))
      .sort((a, b) => (a.updated < b.updated ? 1 : a.updated > b.updated ? -1 : 0));
  }

  async function boot() {
    document.body.append(cover, pill);
    card('<p class="vt-acct-small">Loading…</p>');
    let answer;
    try {
      answer = await getJson('/fs/v1/me');
    } catch (e) {
      return card(`<h1>Vibe Tracks</h1><p class="vt-acct-error" data-testid="vt-acct-error">This page could not reach its server (${esc(e && e.message)}).</p>`);
    }
    if (answer.status === 503 || answer.status === 404) {
      return card('<h1>Vibe Tracks</h1><p data-testid="vt-acct-closed">Sign-in isn\'t switched on here yet. Nothing is stored on this site, so nothing is shown.</p>');
    }
    if (answer.status !== 200 || !answer.body || !answer.body.user) {
      card('<h1>Vibe Tracks</h1><p>Sign in to see your tracks, from every machine you use.</p>'
        + '<button class="vt-acct-primary" data-testid="vt-signin">Sign in</button>'
        + '<p class="vt-acct-small">One account for Vibe Tracks, Robot Parts and folder-sync. Your tracks are shown only to you.</p>');
      cardBox().querySelector('[data-testid="vt-signin"]').onclick = () => location.assign(`/fs/signin?return=${encodeURIComponent('/')}`);
      return;
    }
    me = answer.body;
    B.person = { name: me.user.name || null, email: me.user.email };
    renderPill();
    try {
      views = await loadViews();
    } catch (e) {
      return card(`<h1>Vibe Tracks</h1><p class="vt-acct-error" data-testid="vt-acct-error">Your view could not be read (${esc(e && e.message)}).</p>`);
    }
    if (!views.length) {
      // WHY these words: sign-up is open (Oct 27), so this card is a new person's first page; it says the one thing to do
      return card(`<h1>Nothing to show yet</h1><p data-testid="vt-acct-empty">Signed in as <b>${esc(me.user.email)}</b>. `
        + 'Your tracks show here about a minute after the computer that keeps them syncs. On that computer, press <b>Sign in</b> '
        + 'in Vibe Tracks\' settings menu, or run <code>vt login</code>.</p>');
    }
    const keep = remembered();
    renderPill();
    open(views.find((v) => v.host === keep) || views[0]);
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot); else boot();
})();
