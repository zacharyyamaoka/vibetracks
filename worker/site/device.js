/* Vibe Tracks on vibetracks.dev · approve a machine (PEP 0011b): the verification page of the device authorization
   grant (RFC 8628). `vt login`, or the page's Sign in button, shows a code and this address; the person signs in
   here and approves. Better Auth's own endpoints:

     GET  /api/auth/device?user_code=…     claims the pending code for the signed-in person; its status
     POST /api/auth/device/approve|deny    {userCode}

   WHY the code is shown again and the warning: a device code is phishable (someone else's code, sent to you, would
   sign THEIR machine into YOUR account), so the page asks the person to approve only a code on their own screen. */
(function () {
  'use strict';
  if (!window.VTSignIn) return;
  const { render, post, esc } = window.VTSignIn;
  const box = document.querySelector('[data-testid="vt-device"] .vt-acct-card');
  const params = new URLSearchParams(location.search);
  const tidy = (code) => String(code || '').toUpperCase().replace(/[^A-Z0-9]/g, '');
  const shown = (code) => (code.length === 8 ? `${code.slice(0, 4)}-${code.slice(4)}` : code);

  async function session() {
    try {
      const r = await fetch('/api/auth/get-session', { credentials: 'same-origin', cache: 'no-store' });
      return r.ok ? await r.json() : null;
    } catch (e) { return null; }
  }

  function askCode(note) {
    box.innerHTML = '<h1>Sign in a machine</h1><p>Enter the code your machine shows (<code>vt login</code>, or Sign in in Vibe Tracks).</p>'
      + '<input data-testid="vt-device-code" autocomplete="off" spellcheck="false" placeholder="ABCD-EFGH">'
      + '<button class="vt-acct-primary" data-testid="vt-device-continue">Continue</button>'
      + (note ? `<p class="vt-acct-error">${esc(note)}</p>` : '');
    const input = box.querySelector('[data-testid="vt-device-code"]');
    const go = () => { const code = tidy(input.value); if (code) step(code); };
    box.querySelector('[data-testid="vt-device-continue"]').onclick = go;
    input.onkeydown = (ev) => { if (ev.key === 'Enter') go(); };
    input.focus();
  }

  async function step(code, user) {
    let status;
    try {
      const r = await fetch(`/api/auth/device?user_code=${encodeURIComponent(code)}`, { credentials: 'same-origin', cache: 'no-store' });
      const data = await r.json().catch(() => null);
      if (!r.ok) throw new Error((data && (data.error_description || data.message)) || `HTTP ${r.status}`);
      status = data.status;
    } catch (e) {
      return askCode(`That code didn't work: ${(e && e.message) || e}. Codes last 15 minutes; run vt login again for a new one.`);
    }
    if (status === 'approved') return done('This machine is already signed in.');
    if (status === 'denied') return askCode('That request was denied. Run vt login again for a new code.');
    box.innerHTML = '<h1>Sign in a machine?</h1>'
      + `<p>A machine asks to sync your Vibe Tracks${user ? ` as <b>${esc(user.email)}</b>` : ''}. Its code:</p>`
      + `<p class="vt-device-code" data-testid="vt-device-shown">${esc(shown(code))}</p>`
      + '<p class="vt-acct-small">Approve only if this exact code is on your own machine\'s screen right now. Someone else\'s code would sign their machine into your account.</p>'
      + '<button class="vt-acct-primary" data-testid="vt-device-approve">Approve</button>'
      + '<button data-testid="vt-device-deny">Deny</button><p class="vt-acct-error" data-testid="vt-device-error" hidden></p>';
    const fail = (e) => { const el = box.querySelector('[data-testid="vt-device-error"]'); el.hidden = false; el.textContent = (e && e.message) || String(e); };
    box.querySelector('[data-testid="vt-device-approve"]').onclick = async () => {
      try { await post('/api/auth/device/approve', { userCode: code }); done('Done. The machine is signed in and starts syncing within a minute. You can close this tab.'); } catch (e) { fail(e); }
    };
    box.querySelector('[data-testid="vt-device-deny"]').onclick = async () => {
      try { await post('/api/auth/device/deny', { userCode: code }); done('Denied. Nothing was signed in.'); } catch (e) { fail(e); }
    };
  }

  function done(text) {
    box.innerHTML = `<h1>Vibe Tracks</h1><p data-testid="vt-device-done">${esc(text)}</p>`;
  }

  async function boot() {
    const code = tidy(params.get('user_code'));
    const current = await session();
    if (!current || !current.user) {
      return render(box, { lead: code ? `Sign in to approve the machine showing <b>${esc(shown(code))}</b>.` : 'Sign in to approve a machine.', back: location.href });
    }
    if (!code) return askCode();
    return step(code, current.user);
  }
  boot();
})();
