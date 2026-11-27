/* VT.push · the page hears vt serve say "state changed" as it lands, instead of waiting for the next poll (PEP 0017).

   Zach, 2026-10-28: "why updated every 15 minutes? I feel while its open.. and its react.. and its using data-ui.. as soon
   as new data is added it should be able to just like repaint in an intelligent way no?" and "its helpful for all the
   data to be as current as possible like the 15 min delay doesn't seem smart".

   vt serve's GET api/events (views/live.py) is a Server-Sent Events stream: `hello` with the bundle's version, then
   `state` {version, at, changed} each time state.json or a track file changes, and a comment every 15 s. On each it
   reads the bundle again (VT.refresh(true): state.json and every track file revalidated, an unchanged one a 304), and
   the page redraws as it always does: the kept parts (the live chart, data-ui's views) update in place.
   - Read with fetch, not EventSource: the stream needs this launch's token in X-VT-Token, the rule act/* has, and an
     EventSource cannot send a header.
   - Only under vt serve (<meta name="vt-serve">): an export or vibetracks.dev has no stream, and polls as before.
   - The poll stays the fallback: while the stream is down (refused, cut, or silent past QUIET_MS) app.js polls every
     10 s, and this reconnects with a growing pause. VT.push.live() says which; the page's words follow it ("live" or
     "updated N ago"), so "live" is never shown while nothing is listening. */
(function () {
  'use strict';
  const VT = (window.VT = window.VT || {});
  const P = (VT.push = VT.push || {});
  /** No frame (not even the 15 s comment) for this long: the stream is dead even if the socket says nothing */
  P.QUIET_MS = 40000;
  P.RETRY_MS = [1000, 2000, 5000, 10000, 30000];
  P.state = 'off';          // 'off' (no vt serve here) | 'connecting' | 'live' | 'down'
  P.why = null;             // why it is down, in plain words
  P.version = null;         // the bundle's version vt serve last said
  P.lastAt = null;          // when the last frame arrived here (ms)
  P.events = 0;             // state events heard (tests, the title of the "live" word)
  P.live = () => P.state === 'live';

  const meta = (name) => { const el = document.querySelector(`meta[name="${name}"]`); return el ? el.getAttribute('content') : null; };
  let tries = 0, timer = null, ctrl = null, quiet = null, treeSerial = 0;

  function set(state, why) {
    const was = P.state;
    P.state = state;
    P.why = why || null;
    if (was !== state && VT.doc && VT.render) VT.render();   // the "live" / "updated N ago" words follow
  }
  function hush() {
    clearTimeout(quiet);
    quiet = setTimeout(() => { if (ctrl) ctrl.abort(new Error(`no word from vt serve for ${P.QUIET_MS / 1000} s`)); }, P.QUIET_MS);
  }
  function frame(name, data) {
    P.lastAt = Date.now();
    hush();
    if (name === 'tree-ready') {
      if (Number.isSafeInteger(data?.serial) && data.serial > treeSerial && Array.isArray(data.ready)) {
        treeSerial = data.serial;
        VT.boxes?.treeReady?.(data);
      }
      return;
    }
    if (name !== 'hello' && name !== 'state') return;
    if (name === 'hello') treeSerial = 0;
    if (data && typeof data.version === 'number') P.version = data.version;
    if (name === 'state') P.events += 1;
    tries = 0;
    set('live');
    // hello too: whatever landed while the stream was down is read now
    if (VT.refresh) VT.refresh(true);
  }
  /** One SSE frame's lines (event:, data:, a comment); its data parsed as JSON. */
  function parse(block) {
    let name = 'message';
    const data = [];
    for (const line of block.split('\n')) {
      if (!line || line.startsWith(':')) continue;
      const i = line.indexOf(':');
      const key = i < 0 ? line : line.slice(0, i);
      const value = i < 0 ? '' : line.slice(i + 1).replace(/^ /, '');
      if (key === 'event') name = value;
      else if (key === 'data') data.push(value);
    }
    if (!data.length) return null;
    try { return [name, JSON.parse(data.join('\n'))]; } catch (e) { return null; }
  }
  async function connect() {
    clearTimeout(timer);
    ctrl = new AbortController();
    set(P.state === 'live' ? 'live' : 'connecting');
    hush();
    try {
      const r = await fetch('api/events', { headers: { Accept: 'text/event-stream', 'X-VT-Token': (VT.B && VT.B.token()) || '' },
        cache: 'no-store', signal: ctrl.signal });
      if (!r.ok || !r.body) {
        const body = await r.json().catch(() => null);
        throw new Error((body && body.error) || `api/events: HTTP ${r.status}`);
      }
      const reader = r.body.getReader();
      const decoder = new TextDecoder();
      let buf = '';
      for (;;) {
        const { value, done } = await reader.read();
        if (done) throw new Error('vt serve closed the stream');
        P.lastAt = Date.now();
        hush();
        buf += decoder.decode(value, { stream: true }).replace(/\r\n?/g, '\n');
        let cut;
        while ((cut = buf.indexOf('\n\n')) >= 0) {
          const got = parse(buf.slice(0, cut));
          buf = buf.slice(cut + 2);
          if (got) frame(got[0], got[1]);
        }
      }
    } catch (e) {
      clearTimeout(quiet);
      const why = (e && e.message) || String(e);
      set('down', why);
      const wait = P.RETRY_MS[Math.min(tries, P.RETRY_MS.length - 1)];
      tries += 1;
      timer = setTimeout(connect, wait);
    }
  }
  /** Starts listening (app.js, at boot). A page not served by vt serve stays 'off' and polls. */
  P.start = () => {
    if (P.state !== 'off' || !meta('vt-serve') || !window.fetch || !window.TextDecoder) return;
    connect();
  };
  /** The words for how current the page is: "live" while the stream is up, else "updated N ago" from the last read. */
  P.words = () => {
    if (P.live()) return { text: 'live', title: `vt serve pushes each change as it lands (version ${P.version})`, live: true };
    const at = VT.fetchedAt ? `updated ${VT.ago(new Date(VT.fetchedAt).toISOString())}` : '';
    const why = P.state === 'down' ? `the live stream is down (${P.why}); reading the bundle every ${VT.POLL_MS / 1000} s`
      : `reading the bundle every ${VT.POLL_MS / 1000} s`;
    return { text: at, title: why, live: false };
  };
  /** Those words as the page's freshness mark (the Home bar, a track's foot); '' before the first read. */
  P.html = () => {
    const w = P.words(), b = (VT.B && VT.B.bundle) || {};
    if (!w.text) return '';
    const title = `${w.title} · bundle generated ${b.generated_at || 'unknown'}`;
    return `<span class="fresh${w.live ? ' live' : ''}" data-testid="vt-fresh" data-live="${w.live}" title="${VT.esc(title)}">${w.live ? '<i class="vt-live-dot" aria-hidden="true"></i>' : ''}${VT.esc(w.text)}</span>`;
  };
})();
