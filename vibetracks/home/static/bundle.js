/* VT.B · the page's data layer: bundle.json -> state.json -> tracks/<id>.json -> refs (docs/peps/0011 §2.6, §2.7, §6).

   The page reads a BUNDLE and nothing else: the same files locally (vt serve), in an export and online.
     bundle.json      the only entry point and the only file rewritten every pass: audience, capabilities, as_of, and
                      `state` (always "state.json"). A major version this page does not read is refused, plainly.
     state.json       every track's summary (vt-state/1): state word, health, the three answers, headline, rollup.
     tracks/<id>.json one track's file (vt-state-track/1), read when a page needs it.
     refs             bundle-relative paths inside those files (f/<space>/<host|self>/<path> under vt serve, evidence/…
                      in an export), fetched as they are: VT.B.ref(path) is the URL.

   DISPLAY ONLY (P6, Zach Oct 20): nothing here folds events or computes a state word, a headline, a roll-up or a needs
   count. The mappers at the bottom RENAME the bundle's fields into the props the existing parts take (VT.ui.*), and
   format times the bundle gave as ages; a field the bundle does not carry is null and the part says "unknown".

   CAPABILITIES (bundle.capabilities: rerun, stop, rename, answer, edit, open_links, processes): VT.B.can(name) is true
   only when the bundle grants it to its owner. A control whose capability is off is ABSENT, never greyed
   (docs/VIEWS.md, "Rules every part follows"). vt serve checks the same capability again on every POST.

   WRITES go through VT.B.act(verb, body): POST act/<verb> with this launch's token (<meta name="vt-token">, put there
   by vt serve), each writing one spool record or starting / stopping a declared suite. */
(function () {
  'use strict';
  const VT = (window.VT = window.VT || {});
  const B = (VT.B = VT.B || {});
  const MAJOR = { bundle: 'vt-bundle/1', state: 'vt-state/1', track: 'vt-state-track/1' };
  const CAPS = ['rerun', 'stop', 'rename', 'answer', 'edit', 'open_links', 'processes'];

  B.bundle = null;          // bundle.json as read
  B.state = null;           // state.json as read
  B.error = null;           // why the last read failed (plain words), or null
  B.fetchedAt = null;       // when bundle.json was last read here (ms)
  B.base = '';              // where the bundle's files are, relative to the page ('' under vt serve and in an export)
  /** Replaces the network (Storybook): ({path, kind}) => Promise<Response-like {ok, status, json(), text()}>. */
  B.source = null;
  /** Other machines' copies of this person's view the host knows of, [{name, at}] (vibetracks.dev's account.js: when
   *  several machines put a view online, the newest is shown and these are named in the freshness line). */
  B.also = [];
  /** The person the page is for, {name, email}, when its host knows it (vibetracks.dev's account.js, from the signed-in
   *  account); null under vt serve. */
  B.person = null;
  /** What the sidebar's account button reads: the signed-in person's first name (or their email's name part) online.
   *  WHY (sign-up is open, Oct 27): every person online must see themselves there, never the owner of this repo. */
  B.personLabel = (fallback) => {
    const p = B.person;
    const name = p && typeof p.name === 'string' && p.name.trim() ? p.name.trim().split(/\s+/)[0]
      : p && typeof p.email === 'string' && p.email.includes('@') ? p.email.split('@')[0] : null;
    return name || fallback;
  };

  const meta = (name) => { const el = document.querySelector(`meta[name="${name}"]`); return el ? el.getAttribute('content') : null; };
  B.token = () => meta('vt-token');

  // ------------------------------------------------------------------ files
  /** The URL of a bundle-relative path (a ref, a track file). A path that is not bundle-relative is refused (null). */
  B.ref = (path) => {
    if (typeof path !== 'string' || !path || path.startsWith('/') || /(^|\/)\.\.(\/|$)/.test(path) || /^[a-z]+:/i.test(path)) return null;
    // a host that answers refs itself (Storybook: blob: URLs of the fixture's files, for an <iframe> or an <img>)
    const hosted = B.urlFor ? B.urlFor(path) : null;
    if (hosted) return hosted;
    return B.base + path.split('/').map(encodeURIComponent).join('/');
  };
  /** Replaces where refs point (Storybook): (path) => URL | null (null: the normal relative URL). */
  B.urlFor = null;
  /** A ref's directory, for paths written relative to the file (a README's images, a catalog's facet files). */
  B.refDir = (path) => (typeof path === 'string' && path.includes('/') ? path.slice(0, path.lastIndexOf('/') + 1) : '');
  /** A ref joined with a path relative to it ("media/a.png" beside "f/work/self/producers/syn/kpi_catalog.json"). */
  B.refJoin = (ref, rel) => {
    if (typeof rel !== 'string' || !rel || rel.startsWith('/') || /^[a-z]+:/i.test(rel)) return null;
    const parts = (B.refDir(ref) + rel).split('/');
    const out = [];
    for (const p of parts) {
      if (p === '' || p === '.') continue;
      if (p === '..') { if (!out.length) return null; out.pop(); continue; }
      out.push(p);
    }
    return out.join('/');
  };
  function get(path, kind) {
    if (B.source) return B.source({ path, kind });
    const url = B.ref(path);
    if (!url) return Promise.reject(new Error(`not a bundle path: ${path}`));
    // WHY no-cache: vt serve answers an ETag; an unchanged state.json or track file revalidates as a 304 (the browser
    // hands back its copy), so the 10 s poll re-reads only bundle.json's few bytes
    return fetch(url, { headers: { Accept: kind === 'json' ? 'application/json' : '*/*' }, cache: 'no-cache' });
  }
  async function readJson(path) {
    const r = await get(path, 'json');
    if (!r.ok) {
      const body = await r.json().catch(() => null);
      throw new Error((body && body.error) || `${path}: HTTP ${r.status}`);
    }
    return r.json();
  }
  B.text = async (path) => {
    const r = await get(path, 'text');
    if (!r.ok) throw new Error(`${path}: HTTP ${r.status}`);
    return r.text();
  };
  /** A .jsonl ref as rows: one JSON object per line; a last line with no newline (still being written) is skipped,
   *  and a line that is not JSON is counted, never fatal (PEP 0011 §1, "Line checks"). */
  B.jsonl = async (path) => {
    const text = await B.text(path);
    const lines = text.split('\n');
    if (lines.length && lines[lines.length - 1] !== '') lines.pop();
    const rows = [];
    let bad = 0;
    for (const line of lines) {
      if (!line.trim()) continue;
      try { rows.push(JSON.parse(line)); } catch (e) { bad += 1; }
    }
    rows.bad = bad;
    return rows;
  };
  /** The major version check: a document whose schema this page does not read is refused with a plain message. */
  function checkSchema(doc, want, what) {
    const got = doc && doc.schema;
    if (got === want) return doc;
    const fam = want.split('/')[0];
    if (typeof got === 'string' && got.startsWith(fam + '/')) throw new Error(`${what} is ${got}; this page reads ${want}: upgrade vt`);
    throw new Error(`${what} is not a ${want} document`);
  }

  // ------------------------------------------------------------------ the bundle and its state
  /** Read bundle.json; when it is new, read state.json (a 304 when unchanged) and mark the track files to revalidate.
   *  `force` (vt serve pushed a change, push.js): do both even when bundle.json's pass looks the same. WHY: the push can
   *  come between two of a pass's file writes, and the second event names the same bundle.json.
   *  Resolves true when something the page shows changed. */
  B.refresh = async (force) => {
    const bundle = checkSchema(await readJson('bundle.json'), MAJOR.bundle, 'bundle.json');
    if (bundle.state !== 'state.json') throw new Error('bundle.json names no state.json');
    const fresh = !B.bundle || B.bundle.generated_at !== bundle.generated_at || force === true;
    if (!B.state || fresh) {
      const state = checkSchema(await readJson('state.json'), MAJOR.state, 'state.json');
      // WHY keep the old object when nothing changed: the views are cached per state object
      if (!B.state || JSON.stringify(state) !== JSON.stringify(B.state)) B.state = state;
      // WHY revalidate every track file on a new pass: a memory line or a claim changes a track's file even when its
      // summary did not move; an unchanged file answers 304, so this costs a few bytes
      for (const e of tracks.values()) e.stale = true;
      if (shares) shares.stale = true;
    }
    B.bundle = bundle;
    B.fetchedAt = Date.now();
    B.error = null;
    return fresh;
  };
  /** Use documents already in hand (Storybook, a test): no network. */
  B.use = (bundle, state) => {
    B.bundle = checkSchema(bundle, MAJOR.bundle, 'bundle.json');
    B.state = checkSchema(state, MAJOR.state, 'state.json');
    tracks.clear();
    shares = null;
    B.fetchedAt = Date.parse(bundle.generated_at) || Date.now();
    B.error = null;
  };

  /** Whether the bundle grants its owner this capability. A share grants none (PEP 0011 §4, view-only in v1). */
  B.can = (name) => {
    const b = B.bundle;
    if (!b || !CAPS.includes(name)) return false;
    const owner = b.audience && b.audience.kind === 'owner';
    return !!(owner && b.capabilities && b.capabilities[name] === true);
  };
  B.owner = () => !!(B.bundle && B.bundle.audience && B.bundle.audience.kind === 'owner');
  /** The machine an online copy of the owner bundle came from, {host, name}; null under vt serve and in an export
   *  (PEP 0011b, "The owner's view online": vibetracks.dev shows its owner the bundle their machine computed). */
  B.online = () => { const o = B.bundle && B.bundle.online; return o && typeof o === 'object' ? o : null; };
  /** Whether the owner's machine-only parts are drawn (the Sync section, Sharing): they belong to the machine vt serve
   *  runs on. WHY not a capability: they write nothing to the bundle's tracks; an online copy simply has no machine (its
   *  owner signs in on vibetracks.dev itself, and shares from the machine). */
  B.onMachine = () => B.owner() && !B.online();
  /** The words for the machine the bundle was computed on: "this machine" under vt serve, its name online. */
  B.machine = () => { const o = B.online(); return o ? (o.name || 'its machine') : 'this machine'; };
  // ------------------------------------------------------------------ ref names (polish W-08, K-09)
  /** Whether a ref is host-local: a {local} or {repo, path} root vt serve maps on this machine only (f/local/<key>…). */
  B.isLocal = (ref) => typeof ref === 'string' && ref.startsWith('f/local/');
  /** A ref's file name for a reader: a host-local ref's from the track file's refs.names (its own file name, never a
   *  path), else its last segment when it has one past the key; null for a host-local FILE root with no name given.
   *  WHY: a FILE root's ref ends in its 16-hex key, which means nothing to a reader (grasping's README panel read
   *  its f/local/<key>; detection's reports were two keys). */
  B.refName = (ref, refs) => {
    if (typeof ref !== 'string' || !ref) return null;
    const names = (refs && refs.names) || {};
    if (B.isLocal(ref)) {
      if (typeof names[ref] === 'string' && names[ref]) return names[ref];
      const rest = ref.split('/').slice(3);
      return rest.length ? rest[rest.length - 1] : null;
    }
    return ref.split('/').pop() || null;
  };
  /** What a part prints for a ref: its file name, and "on this machine only" for a host-local one (online: "on desktop
   *  only", the machine the copy came from, which alone holds it); never the key. */
  B.refLabel = (ref, refs) => {
    const name = B.refName(ref, refs);
    if (!B.isLocal(ref)) return name || '';
    return name ? `${name} · on ${B.machine()} only` : `a file on ${B.machine()} only`;
  };
  /** A vt-state problem as words: "where: what" (vt-state-1 and vt-state-track-1 problems are {where, what}); a plain
   *  string as written. WHY (polish W-07): the track page printed the object with JSON.stringify, so a reader saw
   *  {"where":…,"what":…}; the page shows words, never a data structure. */
  B.problemText = (p) => {
    if (p == null) return '';
    if (typeof p !== 'object') return String(p);
    const where = typeof p.where === 'string' && p.where ? p.where : null;
    const what = typeof p.what === 'string' && p.what ? p.what : null;
    if (where || what) return [where, what].filter(Boolean).join(': ');
    return Object.entries(p).filter(([, v]) => v != null && typeof v !== 'object').map(([k, v]) => `${k} ${v}`).join(', ');
  };
  /** Whether this machine has ingested any agent event (V-10, contract F): false when state.json's inputs is [] (no
   *  events folder in any space and no pending.jsonl), true when it lists one, null when the bundle does not say (an
   *  export drops inputs). WHY: an empty inputs list is "not observed", never "no agent worked" (null, never 0). */
  B.ingested = (state) => {
    const s = state && state.schema ? state : B.state;
    return s && Array.isArray(s.inputs) ? s.inputs.length > 0 : null;
  };
  /** Whether a track's agent sessions were never observed here: state.json's inputs [] (above), or the track summary's
   *  own word for it, sessions.total_7d null (contract F: null only when nothing was ingested). WHY the summary too
   *  (polish W-10): an export, or a state.json without its inputs list, still carries the summary's null, and the page
   *  said "No agent matched this track" for agents nobody observed. */
  B.notIngested = (t) => {
    if (B.ingested() === false) return true;
    const s = t && (t.summary || t).sessions;
    return !!(s && typeof s === 'object' && Object.prototype.hasOwnProperty.call(s, 'total_7d') && s.total_7d === null);
  };
  /** Why a track's live count is unknown, in vt state's words (sessions.why, K-07), or null when it is known. */
  B.liveWhy = (t) => {
    const s = t && (t.summary || t).sessions;
    return s && typeof s === 'object' && s.live === null ? (s.why || 'live unknown') : null;
  };

  // ------------------------------------------------------------------ track files
  const tracks = new Map();   // id -> {data, error, inflight, at, status, stale}
  /** One track's file, read when first asked and revalidated after each new bundle pass; the last good copy stays on
   *  screen meanwhile. Re-renders only when what arrived differs from what is shown. */
  B.track = (id) => {
    let e = tracks.get(id);
    if (e && (!e.stale || e.inflight)) return e;
    if (!e) { e = { data: null, error: null, inflight: false, at: 0, status: null, stale: false }; tracks.set(id, e); }
    e.inflight = true;
    e.stale = false;
    let same = false;
    readJson(`tracks/${id}.json`)
      .then((doc) => {
        const next = checkSchema(doc, MAJOR.track, `tracks/${id}.json`);
        same = !!e.data && !e.error && JSON.stringify(e.data) === JSON.stringify(next);
        // WHY keep the old object when nothing changed: the parts and caches that read it (the KPI chart) key on it
        if (!same) e.data = next;
        e.status = 200; e.error = null;
      })
      .catch((err) => { e.error = err && err.message ? err.message : String(err); })
      .finally(() => { e.inflight = false; e.at = Date.now(); if (!same && VT.render) VT.render(); });
    return e;
  };
  /** Hand a track file in directly (Storybook). */
  B.provideTrack = (id, doc) => { tracks.set(id, { data: doc, error: null, inflight: false, at: Date.now(), status: 200, stale: false }); };
  /** Forget every track file (a story mounting another bundle). */
  B.forget = () => { tracks.clear(); };
  // ------------------------------------------------------------------ shares (the Sharing part, owner only)
  let shares = null;   // {data, error, inflight, stale}
  /** The share list vt serve answers (shares.json: each share of the pinned writer, its audience, include levels and the
   *  tracks it covers, worked out by vt serve, never here). Null when this bundle is a share: a share's viewer sees only
   *  what it carries (PEP 0011 §4), so the Sharing part is absent, not greyed. */
  B.shares = () => {
    // WHY onMachine: the share list is vt serve's (it reads the writer's share files); an online copy carries none
    if (!B.onMachine()) return null;
    if (shares && (!shares.stale || shares.inflight)) return shares;
    if (!shares) shares = { data: null, error: null, inflight: false, stale: false };
    const e = shares;
    e.inflight = true;
    e.stale = false;
    let same = false;
    readJson('shares.json')
      .then((doc) => {
        same = !!e.data && JSON.stringify(e.data) === JSON.stringify(doc);
        if (!same) e.data = doc && Array.isArray(doc.shares) ? doc : { shares: [], problems: ['shares.json holds no share list'] };
        e.error = null;
      })
      .catch((err) => { e.error = err && err.message ? err.message : String(err); })
      .finally(() => { e.inflight = false; if (!same && VT.render) VT.render(); });
    return e;
  };
  /** The shares that cover one track (vt serve's `covers`), as given. */
  B.sharesOf = (id) => { const e = B.shares(); return e && e.data ? e.data.shares.filter((s) => (s.covers || []).includes(id)) : null; };

  /** Every listed track's file, read in parallel (Review lists needs across tracks). */
  B.allTracks = () => (B.state ? B.state.tracks.map((t) => [t.id, B.track(t.id)]) : []);

  // ------------------------------------------------------------------ writes
  /** POST act/<verb> with this launch's token. Resolves {ok, status, body}; never throws for an HTTP refusal. */
  B.act = async (verb, body) => {
    if (B.actHook) return B.actHook(verb, body);
    const token = B.token();
    const r = await fetch(`act/${encodeURIComponent(verb)}`, {
      method: 'POST',
      headers: Object.assign({ 'Content-Type': 'application/json', Accept: 'application/json' }, token ? { 'X-VT-Token': token } : {}),
      body: JSON.stringify(body || {}),
    });
    const answer = await r.json().catch(() => ({}));
    return { ok: r.ok, status: r.status, body: answer };
  };

  /** POST act/attach?track=<id> (PEP 0020): one image or video, its raw bytes as the body, this launch's token as every
   *  write. Resolves {ok, status, body: {name, kind, ref, size}}: the row then names it in act/feedback. */
  B.attach = async (track, file) => {
    if (B.attachHook) return B.attachHook(track, file);
    const token = B.token();
    const r = await fetch(`act/attach?track=${encodeURIComponent(track)}`, {
      method: 'POST',
      headers: Object.assign({ 'Content-Type': file.type || 'application/octet-stream', Accept: 'application/json' }, token ? { 'X-VT-Token': token } : {}),
      body: file,
    });
    const answer = await r.json().catch(() => ({}));
    return { ok: r.ok, status: r.status, body: answer };
  };

  // ------------------------------------------------------------------ freshness
  /** "computed on ws as of 22:45 · laptop as of 18:02" (owner) or "as of 22:45" (an export). Never "live".
   *  The computing machine's "as of" is the later of its live file (bundle.as_of) and the newest input behind the
   *  bundle (bundle.newest_input, K-12: the newest event, record, producer write or test run), named when it is the
   *  later. WHY (round 3, fivebar, kincal, tycoon-crm): the line read the live file's 06:10 PM above a page holding a
   *  producer write of 06:13 PM; the bundle said when its newest input was, and no view read it. */
  B.freshness = () => {
    const b = B.bundle;
    if (!b) return '';
    const list = (b.as_of || []).filter((x) => x && x.as_of);
    const host = B.state && B.state.generated_on && B.state.generated_on.host_name;
    const at = (iso) => (VT.fmtTime ? `${VT.fmtTime(iso)} (${VT.ago(iso)})` : iso);
    const input = b.newest_input && typeof b.newest_input.t === 'string' && !isNaN(Date.parse(b.newest_input.t)) ? b.newest_input : null;
    const later = (iso) => (input && (!iso || Date.parse(input.t) > Date.parse(iso)) ? input : null);
    const asOf = (iso) => { const i = later(iso); return i ? `${at(i.t)}${i.what ? `, ${i.what}` : ''}` : at(iso); };
    const away = B.online();
    if (away) {
      // the owner's view online (PEP 0011b): "as of 22:45 (2 min ago), from desktop · laptop as of 18:02", then any other
      // machine's copy the host knows of ("also from a-mac, sent 22:50"). WHY its own words: the page is not on that
      // machine, so nothing here is "computed on" where it is read
      const mine = list.find((x) => x.name && x.name === away.name) || null;
      const t = mine ? (later(mine.as_of) || { t: mine.as_of }).t : (input ? input.t : b.generated_at);
      const parts = [`as of ${t ? at(t) : 'an unknown time'}, from ${away.name || 'your machine'}`];
      for (const x of list) if (x.name && x !== mine) parts.push(`${x.name} as of ${at(x.as_of)}`);
      for (const c of B.also || []) if (c && c.name) parts.push(`also from ${c.name}, sent ${c.at ? at(c.at) : 'at an unknown time'}`);
      return parts.join(' · ');
    }
    if (!list.length) return input ? `as of ${asOf(null)}` : `computed ${b.generated_at ? 'as of ' + at(b.generated_at) : 'at an unknown time'}`;
    const named = list.filter((x) => x.name);
    if (!named.length) return `as of ${asOf(list[0].as_of)}`;
    return named.map((x, i) => (i === 0 && host === x.name ? `computed on ${x.name} as of ${asOf(x.as_of)}` : `${x.name} as of ${at(x.as_of)}`)).join(' · ');
  };

  // ------------------------------------------------------------------ the mappers: bundle fields -> the parts' props
  // Each is a renaming of fields the bundle carries; nothing is computed here (see the header).
  /** A track summary (state.json tracks[]) as the views read it: the summary's own fields, plus the old names the
   *  parts take, each one a field of the summary. */
  B.view = (t) => {
    const a = t.answer || {}, mv = a.moving || {}, wt = a.waiting || {}, hl = t.headline || null, dest = t.destination || {};
    const s = t.sessions || {};
    return Object.assign({}, t, {
      summary: t,
      health: { color: t.health || 'none' },
      tree: { parent: t.parent || null, children: t.children || [], group: false },
      rollup: t.rollup ? Object.assign({}, t.rollup, { from: null, sessions_live: null }) : null,
      progress: hl ? { value: hl.value, of: null, unit: hl.unit || null, label: hl.title || hl.kpi, source: hl.kpi,
        unknown: hl.value == null ? 'not measured' : null } : { value: null, unknown: 'no headline KPI' },
      worked: { h24_s: mv.worked_s_24h == null ? null : mv.worked_s_24h, d7_s: mv.worked_s_7d == null ? null : mv.worked_s_7d },
      last_action: mv.last_activity ? { ts: mv.last_activity } : null,
      last_loop_write: t.last_producer_write ? { ts: t.last_producer_write } : null,
      needs_you: { open: wt.count || 0, blocking: wt.blocking || 0, open_questions: [], waiting_sessions: 0, oldest_ts: wt.oldest || null,
        unknown_ages: 0, why: wt.why || null },
      sessions: [],
      sessions_live: s.live == null ? null : s.live,
      sessions_working: s.working == null ? null : s.working,
      target: dest.due || null,
      hosts: [],
    });
  };
  // Every helper below takes the state document it reads (a part passes its own `doc` prop, so it stays a pure function
  // of its props: Storybook's convention); the B.x() forms read the page's own state.json.
  const byState = new WeakMap();   // state.json document -> Map(id -> view)
  /** Every track of `state` as a view, in state.json's order (waiting on you first, then priority, then title). */
  B.viewsOf = (state) => {
    if (!state) return [];
    let map = byState.get(state);
    if (!map) { map = new Map((state.tracks || []).map((t) => [t.id, B.view(t)])); byState.set(state, map); }
    return [...map.values()];
  };
  B.findIn = (state, id) => { B.viewsOf(state); const map = state ? byState.get(state) : null; return (map && map.get(id)) || null; };
  B.views = () => B.viewsOf(B.state);
  B.find = (id) => B.findIn(B.state, id);
  /** A track's ancestors, top-level first: the parent chain state.json gives (a guard stops a cycle). */
  B.ancestorsIn = (state, id) => {
    const out = [];
    const seen = new Set([id]);
    let t = B.findIn(state, id);
    while (t && t.parent && !seen.has(t.parent)) {
      seen.add(t.parent);
      const p = B.findIn(state, t.parent);
      if (!p) break;
      out.unshift(p);
      t = p;
    }
    return out;
  };
  B.ancestors = (id) => B.ancestorsIn(B.state, id);
  /** Its whole subtree below it (children before grandchildren, in state.json's order). */
  B.descendantsIn = (state, id) => {
    const out = [];
    const seen = new Set([id]);
    const all = B.viewsOf(state);
    const walk = (pid) => {
      for (const t of all) if (t.parent === pid && !seen.has(t.id)) { seen.add(t.id); out.push(t); walk(t.id); }
    };
    walk(id);
    return out;
  };
  B.descendants = (id) => B.descendantsIn(B.state, id);
  /** The top-level tracks of `state`, in its order: the tracks with no parent in it, the roots of the one tree.
   *  WHY no wrapper object around them (PEP 0011 §14, Zach Oct 25: "one concept. that of a track"): a top-level track is
   *  read like any other track; a part that wants its whole tree asks B.descendantsIn. */
  B.topsOf = (state) => B.viewsOf(state).filter((t) => !t.parent || !B.findIn(state, t.parent));
  B.tops = () => B.topsOf(B.state);

  /** A session of a track file as the parts take it (agentsTable, openLinks): sid -> id, rule -> join.value. */
  B.session = (s, state) => {
    const st = state && state.schema ? state : B.state;   // (a map's index is not a state)
    const self = st && st.generated_on ? st.generated_on.host : null;
    const elsewhere = s.host && self && s.host !== self;
    return {
      id: s.sid, sid: s.sid, title: s.title || null, live: s.live, status: null, waiting_for: null, branch: s.branch || null,
      cwd: null, account: s.account || null, entrypoint: null, subagent_files: 0, kind: s.kind || null,
      join: { by: (s.join || {}).by || null, value: (s.join || {}).rule || null },
      // worked_s_7d and parent (contract F): a subagent row folds under its parent's row (track.js agentsTable)
      worked: { h24_s: s.worked_s_24h == null ? null : s.worked_s_24h, d7_s: s.worked_s_7d == null ? null : s.worked_s_7d },
      parent: s.parent || null,
      // K-06 (round 3's view): a copy (a fork, an account move) folds under the session it copies; a subagent row
      // names the copies folded into it
      copy_of: s.copy_of || null, copies: Array.isArray(s.copies) ? s.copies : [],
      last_action: s.as_of ? { ts: s.as_of } : null,
      state: { word: s.word },
      open: Array.isArray(s.open) ? s.open : [],
      model: s.model || null, agent: s.agent || null, host_name: s.host_name || null,
      // WHY "as of" for another machine's session: it is never observed live from here (PEP 0003)
      remote: elsewhere ? { host: s.host_name || 'another machine', as_of: s.as_of, current: s.live === true, last_event_ts: s.as_of,
        model: s.model || null, agent: s.agent || null } : null,
    };
  };
})();
