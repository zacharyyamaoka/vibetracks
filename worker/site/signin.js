/* Vibe Tracks on vibetracks.dev · the sign-in card (PEP 0011b), shared by the account page (/) and the device page
   (/device). Plain DOM, the page's own tokens, Better Auth's endpoints called directly (no SDK bundle on the page):

     Google (production)   POST /api/auth/sign-in/social {provider: "google", callbackURL} -> {url}; the tab goes there
     email code (dev only) POST /api/auth/email-otp/send-verification-otp, then POST /api/auth/sign-in/email-otp

   WHY a card, not a gate page: it sits on the Vibe Tracks page itself, so signing in reads as the app's own sign-in
   (Zach, Oct 25: "it should probably be integrated like standalone"). */
(function () {
  'use strict';
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const meta = (name) => { const el = document.querySelector(`meta[name="${name}"]`); return el ? el.getAttribute('content') : null; };

  async function post(path, body) {
    const r = await fetch(path, { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', Accept: 'application/json' }, body: JSON.stringify(body || {}) });
    const data = await r.json().catch(() => null);
    if (!r.ok) throw new Error((data && (data.message || data.error_description || data.error)) || `HTTP ${r.status}`);
    return data;
  }

  // WHY no word about a list (Zach, Oct 27: "Can you just make it public? so anyone can join?"): vibetracks.dev takes
  // anyone, so a failed sign-in says only what failed; the one refusal that names new accounts is the server's own
  // (SIGN_UP_CLOSED, when its operator closes sign-up), shown as it says it
  const FAILED = 'Sign-in didn\'t complete. Try again, or choose another Google account.';
  const CLOSED = 'New accounts are not open on this Vibe Tracks right now.';
  /** The links every account page carries: what is stored (Privacy) and the Terms. */
  const LINKS = '<a href="/privacy" data-testid="vt-link-privacy">Privacy</a> · <a href="/terms" data-testid="vt-link-terms">Terms</a>';
  /** Where Google sends the person back when sign-in fails: the same page, marked. */
  const refusedURL = (back) => `${back}${back.includes('?') ? '&' : '?'}signin=refused`;
  const failedWhy = (params) => (/SIGN_UP_CLOSED/i.test(params.get('error') || '') ? CLOSED : FAILED);

  /** Draws the sign-in into `box`; `lead` is the line above the buttons; `back` is where the tab returns. */
  function render(box, { lead, back, error }) {
    const method = meta('vt-signin') || 'none';
    const params = new URLSearchParams(location.search);
    if (!error && (params.get('signin') === 'refused' || params.get('error'))) error = failedWhy(params);
    back = (back || location.href).replace(/[?&]signin=refused/, '').replace(/[?&]error=[^&]*/, '');
    let body;
    if (method === 'google') {
      body = '<button class="vt-acct-primary vt-acct-google" data-testid="vt-signin-google">Continue with Google</button>';
    } else if (method === 'email') {
      body = '<label class="vt-acct-small" for="vt-signin-email">Email (local test sign-in)</label>'
        + '<input id="vt-signin-email" data-testid="vt-signin-email" type="email" autocomplete="email">'
        + '<button class="vt-acct-primary" data-testid="vt-signin-send">Send a code</button>'
        + '<div data-testid="vt-signin-code-step" hidden><input data-testid="vt-signin-code" inputmode="numeric" maxlength="6" placeholder="123456" autocomplete="one-time-code">'
        + '<button class="vt-acct-primary" data-testid="vt-signin-verify">Sign in</button></div>';
    } else {
      body = '<p data-testid="vt-signin-closed">Sign-in isn\'t switched on here yet. Nothing is stored on this site, so nothing is shown.</p>';
    }
    box.innerHTML = `<h1>Vibe Tracks</h1><p>${lead}</p>${body}`
      + `<p class="vt-acct-error" data-testid="vt-signin-error"${error ? '' : ' hidden'}>${esc(error || '')}</p>`
      + `<p class="vt-acct-foot">Your tracks sync between your own machines and are shown only to you. ${LINKS}</p>`;
    const fail = (e) => { const el = box.querySelector('[data-testid="vt-signin-error"]'); el.hidden = false; el.textContent = (e && e.message) || String(e); };
    const google = box.querySelector('[data-testid="vt-signin-google"]');
    if (google) {
      google.onclick = async () => {
        google.disabled = true;
        try {
          const answer = await post('/api/auth/sign-in/social', { provider: 'google', callbackURL: back, errorCallbackURL: refusedURL(back) });
          if (answer && answer.url) location.assign(answer.url); else throw new Error('Google sign-in did not start');
        } catch (e) { google.disabled = false; fail(e); }
      };
    }
    const send = box.querySelector('[data-testid="vt-signin-send"]');
    if (send) {
      const email = () => box.querySelector('[data-testid="vt-signin-email"]').value.trim();
      send.onclick = async () => {
        try {
          await post('/api/auth/email-otp/send-verification-otp', { email: email(), type: 'sign-in' });
          box.querySelector('[data-testid="vt-signin-code-step"]').hidden = false;
          box.querySelector('[data-testid="vt-signin-code"]').focus();
        } catch (e) { fail(e); }
      };
      box.querySelector('[data-testid="vt-signin-verify"]').onclick = async () => {
        try {
          await post('/api/auth/sign-in/email-otp', { email: email(), otp: box.querySelector('[data-testid="vt-signin-code"]').value.trim() });
          location.replace(back);
        } catch (e) { fail(e); }   // the server's own words (a closed sign-up says so itself)
      };
    }
  }

  window.VTSignIn = { render, post, esc, LINKS };
})();
