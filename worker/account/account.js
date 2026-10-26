/* Vibe Tracks on vibetracks.dev · the account (PEP 0011a, docs/peps/0011a-accounts.md).

   The Worker puts this script into the SAME page vt serve shows, right before the page's app.js. It signs the person in
   with Simple Hosted Files (their Google account; the stock SDK and its sign-in flow, never our own), lists the files
   THEIR machines published into THEIR account (app id "vibetracks", one per share: <space>.<share>, a vt-pack/1), and
   hands the page that pack's files through the page's own data seam, VT.B.source and VT.B.urlFor. The page renders a
   share bundle exactly as it would anywhere (P6: display only; nothing here folds, counts or computes a state).

   WHY in the browser, with the person's own session (0011a, "The page on vibetracks.dev"): the Worker holds nobody's
   data, so a signed-out visitor sees the sign-in card and nothing else, and one person's session can only ever list
   their own files (Simple Hosted Files keeps every file private to its account).

   WHY a second check here (vt-mutation: the display check): a pack is shown only when it says it is in THIS person's
   account and its share's audience admits them. vt login refuses to bind a link to the wrong person's file; this is the
   independent other half, so a pack that landed in the wrong account by any route is still never drawn.

   Never as a blob: an .html, .htm or .svg evidence file. A blob: URL runs as this origin, beside the person's session;
   reports and tabs stay on vt serve and on share links (whose Worker sandboxes them). */
(function () {
  'use strict';
  const APP = 'vibetracks';
  const PACK = 'vt-pack/1';
  const FILE = /^([a-z0-9][a-z0-9-]{0,62})\.([a-z0-9][a-z0-9-]{1,62})$/;
  const ACTIVE = /\.(html?|svg)$/i;
  const TYPES = {
    json: 'application/json; charset=utf-8', jsonl: 'application/x-ndjson; charset=utf-8', md: 'text/markdown; charset=utf-8',
    txt: 'text/plain; charset=utf-8', log: 'text/plain; charset=utf-8', csv: 'text/csv; charset=utf-8',
    yaml: 'text/plain; charset=utf-8', yml: 'text/plain; charset=utf-8', png: 'image/png', jpg: 'image/jpeg',
    jpeg: 'image/jpeg', webp: 'image/webp', gif: 'image/gif', mp4: 'video/mp4', webm: 'video/webm', pdf: 'application/pdf',
  };
  const POLL_MS = 60 * 1000;

  // ------------------------------------------------------------------ the rules (pure; worker/test runs them)
  const lower = (s) => String(s || '').trim().toLowerCase();
  /** Whether a share's audience admits this email: public, listed, or of a listed domain (vt's Share.allows_email). */
  function admits(audience, email) {
    const a = audience || {};
    const e = lower(email);
    if (!e) return false;
    if (a.public === true) return true;
    if ((a.emails || []).some((x) => lower(x) === e)) return true;
    const domain = e.split('@').pop();
    return (a.domains || []).some((d) => domain === lower(d) || domain.endsWith('.' + lower(d)));
  }
  /** Whether this pack may be drawn for this person: {ok} or {ok: false, why}. */
  function readable(pack, email, name) {
    if (!pack || pack.schema !== PACK || typeof pack.files !== 'object' || !pack.files) return { ok: false, why: 'not a Vibe Tracks publish file' };
    const named = FILE.exec(String(name || ''));
    if (named && pack.share && pack.share !== `${named[1]}/${named[2]}`) return { ok: false, why: `its name says ${named[1]}/${named[2]} but it holds ${pack.share}` };
    // vt-mutation: the display check
    if (lower(pack.account) !== lower(email)) return { ok: false, why: `it was published for ${pack.account || 'nobody'}, not ${email}` };
    // the file the page made for a new link, before its first publish: it carries no tracks, only whose it is
    if (!Object.keys(pack.files).length) return { ok: true, empty: true };
    if (!admits(pack.audience, email)) return { ok: false, why: `its share (${pack.share || '?'}) is not shared with ${email}` };
    return { ok: true, empty: false };
  }
  /** The packs among a person's files, newest first: [{file, space, share}]. */
  function packsOf(files) {
    return (files || [])
      .map((f) => ({ file: f, m: FILE.exec(f.name || '') }))
      .filter((x) => x.m)
      .sort((a, b) => String(b.file.updatedAt).localeCompare(String(a.file.updatedAt)))
      .map((x) => ({ file: x.file, space: x.m[1], share: x.m[2] }));
  }
  const typeOf = (path) => TYPES[String(path).split('.').pop().toLowerCase()] || 'application/octet-stream';
  function bytesOf(value) {
    if (typeof value === 'string') return new TextEncoder().encode(value);
    if (value && typeof value.base64 === 'string') return Uint8Array.from(atob(value.base64), (c) => c.charCodeAt(0));
    return null;
  }
  /** One bundle file of a pack, as the page's data seam answers (a Response). */
  function answer(pack, path) {
    const body = pack && Object.prototype.hasOwnProperty.call(pack.files, path) ? bytesOf(pack.files[path]) : null;
    if (!body) return new Response(JSON.stringify({ error: `${path} is not in this share` }), { status: 404, headers: { 'Content-Type': 'application/json' } });
    return new Response(body, { status: 200, headers: { 'Content-Type': typeOf(path) } });
  }
  const rules = { admits, readable, packsOf, answer, ACTIVE };
  if (typeof window !== 'undefined') window.VTAccount = rules;

  const VT = typeof window !== 'undefined' ? window.VT : null;
  const B = VT && VT.B;
  if (!B || typeof document === 'undefined') return;   // loaded on its own (a test): the rules only

  // ------------------------------------------------------------------ the page's data, from the chosen pack
  const meta = document.querySelector('meta[name="vt-accounts"]');
  const server = meta ? meta.getAttribute('content') : null;
  const hold = { pack: null, name: null, version: null, release: null, blobs: new Map() };
  const gate = new Promise((resolve) => { hold.release = resolve; });
  // WHY a gate, not an error: until a pack is chosen the page waits ("Reading the bundle…") under the account's card
  B.source = async ({ path }) => { await gate; return answer(hold.pack, path); };
  B.urlFor = (path) => {
    if (!hold.pack || ACTIVE.test(path)) return null;
    if (hold.blobs.has(path)) return hold.blobs.get(path);
    const body = Object.prototype.hasOwnProperty.call(hold.pack.files, path) ? bytesOf(hold.pack.files[path]) : null;
    if (!body) return null;
    const url = URL.createObjectURL(new Blob([body], { type: typeOf(path) }));
    hold.blobs.set(path, url);
    return url;
  };
  function show(pack, name, version) {
    for (const url of hold.blobs.values()) URL.revokeObjectURL(url);
    hold.blobs.clear();
    const first = !hold.pack;
    hold.pack = pack; hold.name = name; hold.version = version;
    if (first) { hold.release(); return; }
    // another pack, or a newer version of this one: the page reads it all again
    if (B.forget) B.forget();
    B.bundle = null; B.state = null;
    if (VT.refresh) VT.refresh();
  }

  // ------------------------------------------------------------------ the account's parts (plain DOM, calm)
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const node = (html) => { const t = document.createElement('template'); t.innerHTML = html.trim(); return t.content.firstElementChild; };
  const cover = node('<div class="vt-acct-cover" data-testid="vt-acct-cover" hidden><div class="vt-acct-card" role="status"></div></div>');
  const pill = node('<div class="vt-acct" data-testid="vt-acct" hidden></div>');
  let hosted = null;
  let user = null;
  let packs = [];
  let opened = false;

  function card(html) {
    cover.querySelector('.vt-acct-card').innerHTML = html;
    cover.hidden = false;
  }
  function uncover() { cover.hidden = true; }

  function signedOutCard(note) {
    card(`<h1>Vibe Tracks</h1><p>Sign in to see the tracks your machines published.</p>`
      + `<button class="vt-acct-primary" data-testid="vt-acct-signin">Sign in</button>`
      + `<p class="vt-acct-small">Your tracks stay in your own Simple Hosted Files account; this site keeps none of them.</p>`
      + (note ? `<p class="vt-acct-error" data-testid="vt-acct-error">${esc(note)}</p>` : ''));
    cover.querySelector('[data-testid="vt-acct-signin"]').onclick = () => signIn();
  }
  function emptyCard(text) {
    card(`<h1>Nothing to show yet</h1><p>${text}</p>`
      + `<button class="vt-acct-primary" data-testid="vt-acct-publish-open">Publish from a machine</button>`);
    cover.querySelector('[data-testid="vt-acct-publish-open"]').onclick = () => publishDialog();
  }

  function renderPill() {
    if (!user) { pill.hidden = true; return; }
    const options = packs.map((p) => `<option value="${esc(p.file.id)}"${p.file.name === hold.name ? ' selected' : ''}>${esc(p.space + '/' + p.share)}</option>`).join('');
    pill.innerHTML = `<span class="vt-acct-who" data-testid="vt-acct-email" title="Signed in as ${esc(user.email)}">${esc(user.email)}</span>`
      + (packs.length > 1 ? `<select data-testid="vt-acct-pick" aria-label="Which share">${options}</select>` : (packs.length ? `<span class="vt-acct-share" data-testid="vt-acct-share">${esc(packs[0].space + '/' + packs[0].share)}</span>` : ''))
      + `<button data-testid="vt-acct-publish-open">Publish from a machine</button>`
      + `<button data-testid="vt-acct-signout">Sign out</button>`;
    pill.hidden = false;
    pill.querySelector('[data-testid="vt-acct-publish-open"]').onclick = () => publishDialog();
    pill.querySelector('[data-testid="vt-acct-signout"]').onclick = async () => {
      try { await hosted.signOut(); } finally {
        // WHY a reload: nothing of one person's pack may outlive their session in this tab (the next person starts clean)
        location.replace(location.pathname);
      }
    };
    const pick = pill.querySelector('[data-testid="vt-acct-pick"]');
    if (pick) pick.onchange = () => { remember(pick.value); open(packs.find((p) => p.file.id === pick.value)); };
  }

  const pickKey = () => `vt:acct:pick:${user && user.id}`;
  function remember(id) { try { localStorage.setItem(pickKey(), id); } catch (e) { /* a private window: not kept */ } }
  function remembered() { try { return localStorage.getItem(pickKey()); } catch (e) { return null; } }

  async function readPack(file) {
    const blob = await hosted.files.read(file.id);
    const text = await new Response(blob.stream().pipeThrough(new DecompressionStream('gzip'))).text();
    return JSON.parse(text);
  }

  async function open(entry) {
    if (!entry) return;
    let pack;
    try { pack = await readPack(entry.file); } catch (e) {
      return card(`<h1>${esc(entry.space + '/' + entry.share)}</h1><p class="vt-acct-error" data-testid="vt-acct-error">This file could not be read as a Vibe Tracks publish file (${esc(e && e.message)}).</p>`);
    }
    const verdict = readable(pack, user.email, entry.file.name);
    if (!verdict.ok) {
      return card(`<h1>Not shown</h1><p data-testid="vt-acct-refused">The file ${esc(entry.file.name)} in your account is not shown: ${esc(verdict.why)}.</p>`);
    }
    if (verdict.empty) {
      return emptyCard(`<b>${esc(entry.space + '/' + entry.share)}</b> is waiting for its first publish. On the machine that writes space <b>${esc(entry.space)}</b>, run the <code>vt login</code> line from Publish from a machine, then <code>vt publish</code>.`);
    }
    uncover();
    show(pack, entry.file.name, entry.file.version);
    opened = true;
    renderPill();
  }

  async function load() {
    packs = packsOf(await hosted.files.list());
    renderPill();
    if (!packs.length) {
      return emptyCard('No share has been published into this account. Make a publish link, run its <code>vt login</code> line on the machine that writes the share, then <code>vt publish</code>.');
    }
    const keep = remembered();
    const current = packs.find((p) => p.file.name === hold.name);
    const chosen = current || packs.find((p) => p.file.id === keep) || packs[0];
    if (!opened || !current || current.file.version !== hold.version) await open(chosen);
  }

  // ------------------------------------------------------------------ sign-in: the SDK's flow, drawn here (UiHost)
  function showSignIn(flow) {
    const back = node('<div class="vt-acct-backdrop"><div class="vt-acct-modal" role="dialog" aria-modal="true" aria-label="Sign in" data-testid="shf-signin-dialog"></div></div>');
    const box = back.firstElementChild;
    function render() {
      const v = flow.getView();
      const m = v.methods || {};
      let body = '';
      if (v.loading) body = '<p class="vt-acct-small">Loading…</p>';
      else if (v.step === 'google') body = '<p>Finish in the Google window.</p><button data-testid="vt-acct-google-cancel">Cancel</button>';
      else if (v.step === 'code') {
        body = `<p>Check your email: we sent a 6-digit code to ${esc(v.email)}.</p>`
          + '<input data-testid="shf-signin-code-input" inputmode="numeric" autocomplete="one-time-code" maxlength="6" placeholder="123456">'
          + `<button class="vt-acct-primary" data-testid="shf-signin-code-verify"${v.busy ? ' disabled' : ''}>Continue</button>`
          + '<div class="vt-acct-row"><button class="vt-acct-link" data-testid="shf-signin-code-back">Use a different email</button><button class="vt-acct-link" data-testid="shf-signin-resend">Send a new code</button></div>';
      } else {
        if (m.google) body += '<button class="vt-acct-primary vt-acct-google" data-testid="shf-signin-google">Sign in with Google</button>';
        if (m.google && m.email) body += '<div class="vt-acct-or">or</div>';
        if (m.email) {
          body += `<label class="vt-acct-small" for="vt-acct-email-input">Email address</label><input id="vt-acct-email-input" data-testid="shf-signin-email-input" type="email" autocomplete="email" value="${esc(v.email)}">`
            + `<button data-testid="shf-signin-email-continue"${v.busy ? ' disabled' : ''}>Continue with email</button>`;
        }
        if (!m.google && !m.email && v.methods) body += '<p>Sign-in isn\'t available on this server yet.</p>';
      }
      box.innerHTML = `<button class="vt-acct-close" data-testid="shf-signin-close" aria-label="Close">×</button>`
        + `<h1>${esc(v.appName || 'Vibe Tracks')}</h1><p class="vt-acct-small">Sign in to see the tracks your machines published.</p>`
        + body
        + (v.error ? `<p class="vt-acct-error" data-testid="shf-signin-error">${esc(v.error)}</p>` : '')
        + (v.notice ? `<p class="vt-acct-small">${esc(v.notice)}</p>` : '')
        + `<p class="vt-acct-foot"><a data-testid="shf-signin-terms" href="${esc(v.termsUrl)}" target="_blank" rel="noopener">Terms of Use</a> · <a data-testid="shf-signin-privacy" href="${esc(v.privacyUrl)}" target="_blank" rel="noopener">Privacy Policy</a> · Accounts by ${esc(v.serviceName)}</p>`;
      const on = (id, fn) => { const el = box.querySelector(`[data-testid="${id}"]`); if (el) el.onclick = fn; };
      on('shf-signin-close', () => flow.cancel());
      on('shf-signin-google', () => flow.google());
      on('vt-acct-google-cancel', () => flow.cancelGoogle());
      on('shf-signin-email-continue', () => flow.startEmail(box.querySelector('[data-testid="shf-signin-email-input"]').value));
      on('shf-signin-code-verify', () => flow.verify(box.querySelector('[data-testid="shf-signin-code-input"]').value));
      on('shf-signin-code-back', () => flow.back());
      on('shf-signin-resend', () => flow.resend());
      const enter = (id, button) => {
        const input = box.querySelector(`[data-testid="${id}"]`);
        if (input) input.onkeydown = (ev) => { if (ev.key === 'Enter') box.querySelector(`[data-testid="${button}"]`).click(); };
      };
      enter('shf-signin-email-input', 'shf-signin-email-continue');
      enter('shf-signin-code-input', 'shf-signin-code-verify');
      const first = box.querySelector('input');
      if (first && document.activeElement !== first) first.focus();
    }
    const unsubscribe = flow.subscribe(render);
    render();
    back.addEventListener('keydown', (ev) => { if (ev.key === 'Escape') flow.cancel(); });
    document.body.append(back);
    return () => { unsubscribe(); back.remove(); };
  }

  async function signIn() {
    try { await hosted.signIn(); } catch (e) { if (!e || (e.code !== 'cancelled' && e.code !== 'popup_closed')) signedOutCard(e && e.message); }
  }

  // ------------------------------------------------------------------ Publish from a machine: one file, one link
  async function gzipText(text) {
    return new Uint8Array(await new Response(new Blob([text]).stream().pipeThrough(new CompressionStream('gzip'))).arrayBuffer());
  }
  function publishDialog() {
    const back = node('<div class="vt-acct-backdrop"><div class="vt-acct-modal" role="dialog" aria-modal="true" aria-label="Publish from a machine" data-testid="vt-acct-publish"></div></div>');
    const box = back.firstElementChild;
    box.innerHTML = '<button class="vt-acct-close" data-testid="vt-acct-publish-close" aria-label="Close">×</button>'
      + '<h1>Publish from a machine</h1>'
      + '<p class="vt-acct-small">Makes a link that lets ONE machine replace ONE file in your account: the share you name, packed by <code>vt publish</code>. It lasts 7 days; revoke it any time on your account page.</p>'
      + '<div class="vt-acct-row"><label>Space <input data-testid="vt-acct-space" value="home" spellcheck="false"></label><label>Share <input data-testid="vt-acct-shareid" value="me" spellcheck="false"></label></div>'
      + '<button class="vt-acct-primary" data-testid="vt-acct-make-link">Make the link</button><div data-testid="vt-acct-publish-out"></div>';
    const out = box.querySelector('[data-testid="vt-acct-publish-out"]');
    box.querySelector('[data-testid="vt-acct-publish-close"]').onclick = () => back.remove();
    back.addEventListener('keydown', (ev) => { if (ev.key === 'Escape') back.remove(); });
    box.querySelector('[data-testid="vt-acct-make-link"]').onclick = async () => {
      const space = lower(box.querySelector('[data-testid="vt-acct-space"]').value);
      const share = lower(box.querySelector('[data-testid="vt-acct-shareid"]').value);
      const name = `${space}.${share}`;
      if (!FILE.test(name)) { out.innerHTML = '<p class="vt-acct-error">A space and a share are ids: lowercase letters, digits and dashes.</p>'; return; }
      out.innerHTML = '<p class="vt-acct-small">Making the link…</p>';
      try {
        let file = packsOf(await hosted.files.list()).map((p) => p.file).find((f) => f.name === name);
        if (!file) {
          // WHY the account in the file: vt login reads it and refuses a machine whose share isn't shared with you
          const placeholder = JSON.stringify({ schema: PACK, account: user.email, share: `${space}/${share}`, title: null, audience: {}, files: {} });
          file = await hosted.files.create(name, await gzipText(placeholder));
        }
        const link = await hosted.createAgentLink(file.id, { mode: 'edit', ttlHours: 168 });
        const line = `vt login ${link.url}`;
        out.innerHTML = '<p>On the machine that writes space <b>' + esc(space) + '</b>, run:</p>'
          + `<pre class="vt-acct-line" data-testid="vt-acct-login-line">${esc(line)}</pre>`
          + '<button data-testid="vt-acct-copy">Copy</button>'
          + `<p class="vt-acct-small">Then <code>vt publish</code> there. Anyone with this link can replace the file ${esc(name)} until ${esc(link.expiresAt)}.</p>`;
        out.querySelector('[data-testid="vt-acct-copy"]').onclick = () => { if (navigator.clipboard) navigator.clipboard.writeText(line).catch(() => {}); };
        await load();
      } catch (e) {
        const limit = e && e.code === 'file_limit';
        out.innerHTML = `<p class="vt-acct-error" data-testid="vt-acct-publish-error">${limit ? 'Your plan holds no more Vibe Tracks files: publish fewer shares, or upgrade on your account page.' : esc((e && e.message) || 'The link could not be made.')}</p>`;
      }
    };
    document.body.append(back);
    box.querySelector('[data-testid="vt-acct-space"]').focus();
  }

  // ------------------------------------------------------------------ boot
  async function boot() {
    document.body.append(cover, pill);
    if (!server) return signedOutCard('Accounts are not set up on this site.');
    card('<p class="vt-acct-small">Loading…</p>');
    let HostedFiles;
    try {
      ({ HostedFiles } = await import(`${server}/sdk/simple-hosted-files.js`));
    } catch (e) {
      return signedOutCard('Sign-in is unavailable right now: the accounts server did not answer.');
    }
    try {
      // WHY ask first: the SDK's code loads from anywhere, but its API answers only the sites registered with it, and
      // "can't reach the server" would send the person to check their network for a missing registration
      await fetch(`${server}/v1/session/methods?app=${APP}`, { credentials: 'omit', cache: 'no-store' });
    } catch (e) {
      return card(`<h1>Vibe Tracks</h1><p data-testid="vt-acct-closed">Sign-in isn't open on this site yet: the accounts server has not accepted ${esc(location.host)}. Nothing is stored here, so nothing is shown.</p>`);
    }
    hosted = new HostedFiles({
      server, app: APP, appName: 'Vibe Tracks', contentType: 'application/gzip',
      getContent: () => '', setContent: () => {}, newDocument: () => {},
      // a viewer: it never edits a document, so none of the editor's machinery runs
      autosave: false, liveUpdates: false, shortcuts: false, warnOnUnsavedClose: false,
    });
    hosted.ui = { promptName: async () => null, showLimit: () => {}, closeLimit: () => {}, showOpen: () => {}, showHistory: () => {}, showSignIn };
    try { await hosted.ready; } catch (e) { /* signed out */ }
    hosted.subscribe((state) => {
      const next = state.user;
      if (next && (!user || next.id !== user.id)) { user = next; load().catch((e) => card(`<p class="vt-acct-error">${esc(e && e.message)}</p>`)); }
      else if (!next && user) location.replace(location.pathname);
    });
    setInterval(() => { if (!document.hidden && user) load().catch(() => {}); }, POLL_MS);
    user = hosted.state.user;
    if (!user) return signedOutCard(null);
    await load().catch((e) => card(`<p class="vt-acct-error" data-testid="vt-acct-error">${esc(e && e.message)}</p>`));
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot); else boot();
})();
