/* Vibe Tracks home · sync status in the settings menu: one line (dot + text) and, when this machine is signed out, a
   Sign in button (sync-contract §9). vt serve's /sync.json is the owner's only: a share's page has no Sync section.
   The line is a pure part (VT.ui.syncLine(status), stories/components/SyncLine); the section reads sync.json while the
   menu is open or a sign-in waits, every 10 s, and re-renders through the page's own overlay (VT.render).
   WHY the Sign in button calls act/signin and shows "Approve <code> at <url>" and nothing else: the person approves on
   vibetracks.dev (a device code, RFC 8628); this page never sees a password, a token or a Google screen. */
(function () {
  'use strict';
  const VT = window.VT;
  const esc = VT.esc;
  const EVERY_MS = 10000;
  const LEAD = '<span class="sd"></span>';   // the dot's slot, so a row without a dot lines up with the rows that have one
  // synced is quiet (the hollow ring), working blinks, a failure is the warning glyph, signed out waits on you (amber)
  const DOT = { synced: 'idle', syncing: 'running', offline: 'error', signed_out: 'awaiting' };

  /** The one line: a dot and "Synced · 2 min ago" / "Syncing…" / "Offline · last synced 12 min ago" / "Sign in to sync".
   *  @param {{state: string, text?: string, last_synced?: string|null}|null} status sync.json; null renders nothing */
  VT.ui.syncLine = (status) => {
    if (!status) return '';
    const last = status.last_synced ? VT.ago(status.last_synced) : null;
    const word = {
      synced: last ? `Synced · ${last}` : status.text || 'Synced',
      syncing: 'Syncing…',
      offline: `Offline · ${last ? `last synced ${last}` : 'never synced'}`,
      signed_out: 'Sign in to sync',
    }[status.state] || status.text || String(status.state);
    return `<div class="mi" data-testid="vt-sync-line" data-state="${esc(status.state)}">${VT.ui.statusDot({ kind: DOT[status.state], title: status.text })}<span class="ell" title="${esc(status.text || word)}">${esc(word)}</span></div>`;
  };

  let doc = null;          // the last sync.json
  let failed = null;       // why it could not be read
  let at = 0;
  let inflight = false;
  let signin = null;       // act/signin's answer: {user_code, url} or {error}
  let timer = null;

  const waiting = () => !!(signin && signin.user_code && (!doc || doc.state === 'signed_out'));
  /** Who the sidebar's account button names: sync.json's user while signed in, else null. */
  const who = (d) => (d && d.state !== 'signed_out' && typeof d.user === 'string' && d.user.includes('@') ? d.user : null);
  // WHY an answer re-renders only while the Sync section is on screen: the fetch outlives the menu that asked for it, and
  // a late answer's whole-page render would replace the New track dialog's name input under the cursor (the
  // "New track" story lost "rist-camera" of "Wrist camera" to it, 1 full run in 4). doc / failed are kept either way,
  // so the next time the menu opens it draws from them.
  const wanted = () => VT.pop === 'acct' || waiting();
  function load(force) {
    if (inflight || !VT.B.onMachine() || (!force && Date.now() - at < EVERY_MS)) return;
    inflight = true;
    at = Date.now();
    fetch('sync.json', { headers: { Accept: 'application/json' }, cache: 'no-store' })
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))))
      .then((next) => {
        const same = JSON.stringify(next) === JSON.stringify(doc) && !failed;
        // the account button changes only on a sign-in or a sign-out: a rare event, so it may re-render a closed menu,
        // never while the New track dialog has the cursor (the WHY above)
        const named = who(next) !== who(doc) || !doc;
        doc = next;
        failed = null;
        if (doc.state !== 'signed_out') signin = null;
        if (!same && (wanted() || (named && VT.pop !== 'newtrack'))) VT.render();
      })
      .catch((err) => { const same = failed === err.message; failed = err.message; if (!same && wanted()) VT.render(); })
      .finally(() => { inflight = false; });
  }
  function watch() {
    if (timer || !wanted()) return;
    timer = setInterval(() => {
      if (!wanted()) { clearInterval(timer); timer = null; return; }
      load(true);
    }, EVERY_MS);
  }

  /** Forget the last sync.json, so the next read is immediate (a story mounts a new page in the same window). */
  VT.ui.syncForget = () => { doc = null; failed = null; at = 0; signin = null; };

  /** Who is signed in on this machine, for the sidebar's account button: {email} once sync.json names a signed-in user,
   *  null otherwise (signed out, not read yet, or not on a machine). Reads sync.json at most every 10 s.
   *  WHY (Zach, 2026-10-28): before sign-in the button showed "Zach", an account name nobody had signed in as; signed
   *  out it must be generic and say what signing in gives you. */
  VT.ui.syncAccount = () => {
    if (!VT.B || !VT.B.onMachine()) return null;
    load(false);
    const email = who(doc);
    return email ? { email } : null;
  };

  /** The settings menu's Sync section: the owner bundle on its own machine only; '' otherwise (a share, and the owner's
   *  view online, which is no machine: vibetracks.dev has its own account pill). */
  VT.ui.syncSection = () => {
    if (!VT.B || !VT.B.onMachine()) return '';
    load(false);
    watch();
    const login = doc && doc.login && doc.login.state === 'waiting' ? doc.login : waiting() ? signin : null;
    const out = [];
    if (doc) out.push(VT.ui.syncLine(doc));
    else out.push(`<div class="mi faint" data-testid="vt-sync-line">${LEAD}<span>${esc(failed ? `Sync status unavailable: ${failed}` : 'Reading sync status…')}</span></div>`);
    if (doc && doc.state === 'signed_out') {
      out.push(`<div class="mi faint" data-testid="vt-sync-pitch">${LEAD}<span>Sync your tracks across your computers and see them online at vibetracks.dev.</span></div>`);
      if (login && /^https?:\/\//.test(login.url || '')) {
        out.push(`<a class="mi" data-testid="vt-sync-approve" href="${esc(login.url)}" target="_blank" rel="noopener"><span class="sd">${VT.ui.icon({ name: 'open' })}</span><span class="ell">Approve ${esc(login.user_code)} at ${esc(login.url)}</span></a>`);
      } else {
        const why = (signin && signin.error) || (doc.login && doc.login.state === 'failed' && doc.login.why) || '';
        if (why) out.push(`<div class="mi faint" data-testid="vt-sync-why">${LEAD}<span>${esc(why)}</span></div>`);
        out.push(`<div class="mi">${LEAD}<button class="btn small" data-act="syncsignin" data-testid="vt-sync-signin">Sign in</button></div>`);
      }
    }
    return `<div class="mh">Sync</div>${out.join('')}<div class="sep"></div>`;
  };

  VT.actions.syncsignin = () => {
    VT.B.act('signin', {})
      .then((r) => {
        signin = r.ok ? { user_code: r.body.user_code, url: r.body.url } : { error: (r.body && r.body.error) || `HTTP ${r.status}` };
        load(true);
        watch();
        VT.render();
      })
      .catch((err) => { signin = { error: String(err && err.message ? err.message : err) }; VT.render(); });
    return false;
  };
})();
