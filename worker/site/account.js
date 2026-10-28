/* Vibe Tracks on vibetracks.dev · your own tracks (PEP 0011b).

   The Worker puts this script into the SAME page vt serve shows, right before the page's app.js. It signs the person
   in (signin.js: Google), asks /api/me which exports their machines synced (each machine's folder-sync copy of
   <space>/exports/<share>/), and points the page's own data seam at one of them: VT.B.base = /me/<space>/<host>/<share>/
   and VT.B.source, which waits until a share is chosen. The page then renders a share bundle exactly as it does
   anywhere (P6: display only; nothing here folds, counts or computes a state).

   WHY nothing to check here (unlike 0011a's display check): every byte /me/ serves was read with a credential R2
   scopes to the signed-in person's own prefix, so the only files this page can ever be handed are theirs.

   Never shown here: .html, .htm or .svg evidence (the Worker refuses them on this origin; they would run beside the
   session). Reports and tabs stay on vt serve and on share links. */
(function () {
  'use strict';
  const VT = typeof window !== 'undefined' ? window.VT : null;
  const B = VT && VT.B;
  if (!B || typeof document === 'undefined' || !window.VTSignIn) return;
  const { render, post, esc } = window.VTSignIn;
  const LINKS = window.VTSignIn.LINKS || '';

  const hold = { release: null, open: null };
  const gate = new Promise((resolve) => { hold.release = resolve; });
  // WHY a gate, not an error: until a share is chosen the page waits ("Reading the bundle…") under the card
  B.source = async ({ path, kind }) => {
    await gate;
    const url = B.ref(path);
    if (!url) throw new Error(`not a bundle path: ${path}`);
    return fetch(url, { headers: { Accept: kind === 'json' ? 'application/json' : '*/*' }, cache: 'no-cache', credentials: 'same-origin' });
  };

  const node = (html) => { const t = document.createElement('template'); t.innerHTML = html.trim(); return t.content.firstElementChild; };
  const cover = node('<div class="vt-acct-cover" data-testid="vt-acct-cover" hidden><div class="vt-acct-card" role="status"></div></div>');
  const pill = node('<div class="vt-acct" data-testid="vt-acct" hidden></div>');
  const cardBox = () => cover.querySelector('.vt-acct-card');
  let me = null;

  function card(html) { cardBox().innerHTML = html; cover.hidden = false; }
  const keyOf = (s) => `${s.space}/${s.host}/${s.share}`;
  const pickKey = () => `vt:acct:pick:${me && me.user && me.user.email}`;
  function remember(key) { try { localStorage.setItem(pickKey(), key); } catch (e) { /* a private window: not kept */ } }
  function remembered() { try { return localStorage.getItem(pickKey()); } catch (e) { return null; } }

  function open(entry) {
    const first = !hold.open;
    hold.open = entry;
    B.base = `/me/${encodeURIComponent(entry.space)}/${encodeURIComponent(entry.host)}/${encodeURIComponent(entry.share)}/`;
    cover.hidden = true;
    renderPill();
    if (first) { hold.release(); return; }
    // another share: the page reads it all again
    if (B.forget) B.forget();
    B.bundle = null; B.state = null;
    if (VT.refresh) VT.refresh();
  }

  function renderPill() {
    if (!me) { pill.hidden = true; return; }
    const shares = me.shares || [];
    const label = (s) => `${s.space}/${s.share}${shares.filter((x) => x.space === s.space && x.share === s.share).length > 1 ? ` · ${s.hostName || s.host.slice(0, 8)}` : ''}`;
    const picked = hold.open ? keyOf(hold.open) : null;
    const pick = shares.length > 1
      ? `<select data-testid="vt-acct-pick" aria-label="Which share">${shares.map((s) => `<option value="${esc(keyOf(s))}"${keyOf(s) === picked ? ' selected' : ''}>${esc(label(s))}</option>`).join('')}</select>`
      : (shares.length ? `<span class="vt-acct-share" data-testid="vt-acct-share">${esc(label(shares[0]))}</span>` : '');
    pill.innerHTML = `<span class="vt-acct-who" data-testid="vt-acct-email" title="Signed in as ${esc(me.user.email)}">${esc(me.user.email)}</span>${pick}`
      + '<button data-testid="vt-acct-devices-open">Devices</button><button data-testid="vt-acct-signout">Sign out</button>';
    pill.hidden = false;
    const select = pill.querySelector('[data-testid="vt-acct-pick"]');
    if (select) select.onchange = () => { remember(select.value); open(shares.find((s) => keyOf(s) === select.value)); };
    pill.querySelector('[data-testid="vt-acct-devices-open"]').onclick = () => devicesDialog();
    pill.querySelector('[data-testid="vt-acct-signout"]').onclick = async () => {
      try { await post('/api/auth/sign-out', {}); } finally {
        // WHY a reload: nothing of one person's tracks may outlive their session in this tab
        location.replace('/');
      }
    };
  }

  function ago(iso) {
    if (VT.ago) return VT.ago(iso);
    return iso ? new Date(iso).toLocaleString() : 'never';
  }

  function devicesDialog() {
    const back = node('<div class="vt-acct-backdrop"><div class="vt-acct-modal" role="dialog" aria-modal="true" aria-label="Devices" data-testid="vt-acct-devices"></div></div>');
    const box = back.firstElementChild;
    const draw = (note) => {
      const rows = (me.devices || []).map((d) => `<div class="vt-acct-device" data-testid="vt-acct-device" data-kind="${esc(d.kind)}" data-id="${esc(d.id)}">`
        + `<div><b>${esc(d.label)}</b>${d.current ? ' <span class="vt-acct-small">· this browser</span>' : ''}<div class="vt-acct-small">signed in ${esc(ago(d.created))} · last used ${esc(ago(d.lastUsed))}</div></div>`
        + `<button data-testid="vt-acct-revoke" data-id="${esc(d.id)}">${d.current ? 'Sign out' : 'Sign out this device'}</button></div>`).join('');
      box.innerHTML = '<button class="vt-acct-close" data-testid="vt-acct-devices-close" aria-label="Close">×</button><h1>Devices</h1>'
        + '<p class="vt-acct-small">Every machine and browser signed in to your account. Signing a machine out stops its syncing within 15 minutes.</p>'
        + (rows || '<p>No devices.</p>') + (note ? `<p class="vt-acct-error">${esc(note)}</p>` : '')
        + `<p class="vt-acct-foot">${LINKS}</p>`;
      box.querySelector('[data-testid="vt-acct-devices-close"]').onclick = () => back.remove();
      for (const button of box.querySelectorAll('[data-testid="vt-acct-revoke"]')) {
        button.onclick = async () => {
          const device = (me.devices || []).find((d) => d.id === button.dataset.id);
          try {
            await post('/api/devices/revoke', { id: button.dataset.id });
            if (device && device.current) return location.replace('/');
            me = await load();
            draw();
          } catch (e) { draw((e && e.message) || 'That device could not be signed out.'); }
        };
      }
    };
    back.addEventListener('keydown', (ev) => { if (ev.key === 'Escape') back.remove(); });
    draw();
    document.body.append(back);
  }

  async function load() {
    const r = await fetch('/api/me', { credentials: 'same-origin', cache: 'no-store', headers: { Accept: 'application/json' } });
    if (r.status === 401) return null;
    if (!r.ok) throw new Error(r.status === 503 ? 'closed' : `HTTP ${r.status}`);
    return r.json();
  }

  async function boot() {
    document.body.append(cover, pill);
    card('<p class="vt-acct-small">Loading…</p>');
    try {
      me = await load();
    } catch (e) {
      if (e && e.message === 'closed') return card(`<h1>Vibe Tracks</h1><p data-testid="vt-acct-closed">Sign-in isn't switched on here yet. Nothing is stored on this site, so nothing is shown.</p><p class="vt-acct-foot">${LINKS}</p>`);
      return card(`<h1>Vibe Tracks</h1><p class="vt-acct-error" data-testid="vt-acct-error">This page could not reach its server (${esc(e && e.message)}).</p>`);
    }
    if (!me) {
      cover.hidden = false;
      return render(cardBox(), { lead: 'Sign in to see your tracks, from every machine you use.', back: '/' });
    }
    renderPill();
    const shares = me.shares || [];
    if (!shares.length) {
      return card(`<h1>Nothing to show yet</h1><p data-testid="vt-acct-empty">Signed in as <b>${esc(me.user.email)}</b>. `
        + (me.storage === 'not_configured' ? 'Sync storage is not switched on here yet.' : 'Your machines have not synced an export yet. On each machine run <code>vt login</code> (or press Sign in in Vibe Tracks); the machine that writes a space with a share, such as <code>shares/me.yaml</code>, sends it here within a minute.')
        + `</p><button data-testid="vt-acct-devices-open-empty">Devices</button><p class="vt-acct-foot">${LINKS}</p>`);
    }
    const keep = remembered();
    open(shares.find((s) => keyOf(s) === keep) || shares.find((s) => s.share === 'me') || shares[0]);
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot); else boot();
  // the empty card's Devices button (the pill has its own)
  document.addEventListener('click', (ev) => {
    const target = ev.target;
    if (target && target.matches && target.matches('[data-testid="vt-acct-devices-open-empty"]')) devicesDialog();
  });
})();
