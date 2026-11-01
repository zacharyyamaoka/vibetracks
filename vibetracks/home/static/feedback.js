/* Vibe Tracks · a track's Feedback tab (docs/peps/0018, 2026-10-29; 0020, 2026-10-30; 0021, 2026-10-30).

   Zach, 2026-10-29: "Feedback is basically how we kinda iteratively stay on course." "I think it was important to state what the
   desired was." Zach, 2026-10-30: "screw all of this stuff I want to start very simple here with just a feedback page", "I would like
   a bit more control. Liek the ability to resize columsn, reorder things etc..", "lets make this the last time I design a data UI...
   I am just repating the exact same things Over and over agian!!!" and "there are many possible good views, and filters, etc. and I
   often will want to quickly switch between them".

   So this file holds no table. PEP 0013's seam, as issues.js has it: one DATASET built here from state.json (dataset(), pure) and one
   .BASE file (the space's views/feedback.base, carried in the bundle; static/feedback.base until the first tick). <data-views> draws
   them: cells that edit in place, media cells, the add row, drag to resize and reorder, the view tabs, the side page. Width, order,
   sort, grouping, filters and the view picked go into that file (persistView), and a hand edit of it shows here.

   Every write goes through STORE below and nothing else, and the page knows no row format: the dataset comes from state.json's
   `issues`, a change goes out as a verb, whichever files lie behind them.

   PEP 0023, Zach 2026-10-31: "for me vibe tracks is essentially like a folder, and then in that folder I have a folder for feedback and in
   that feedback folder I have files, one per piece of feedback." So behind the store each row is a Markdown note; Observed, Desired and Why
   are data-ui's markdown cells, a summary that edits raw; the top-level Feedback page is this same sheet over the whole folder, and a
   track's tab is that sheet filtered by the note's `tracks`.

   A row opens in the side panel as the note itself, in Zach's Obsidian-parity viewer (vendor/like-obsidian, mounted through data-ui's
   el.pageRenderer): "The side panel should look exactly like obsidan. Use my like obsidan md preview." Its foot keeps this tab's own
   controls (peekExtra): what it became, and withdraw. DISPLAY ONLY for every state: the words are vt state's; text is shown as typed. */
(function (root) {
  'use strict';
  const VT = (root.VT = root.VT || {});
  const F = (VT.feedback = VT.feedback || {});
  const PROOF = { unguarded: 'unguarded', red: 'red', green: 'watching', closed: 'closed', regressed: 'regressed' };
  const WORK = { ready: 'ready', claimed: 'claimed', in_progress: 'in progress', in_review: 'in review', done: 'done' };
  /** A link the page may open: the schemes a record's link may hold, never anything a browser would run. */
  const safeUrl = (url) => (typeof url === 'string' && /^(https?|obsidian):\/\//i.test(url) ? url : null);
  const NOT_SURE = /^not sure\.?$/i;

  /** One table row from one state.json issue (pure; also runs under node for tests/test_feedback.py). */
  function rowOf(x) {
    const folder = typeof x.folder === 'string' ? x.folder.split('/').filter(Boolean).pop() : null;
    const person = x.filed_as === 'person';
    return {
      key: x.id, id: x.id, track: x.track, tracks: x.tracks || (x.track ? [x.track] : []), tags: x.tags || [], title: x.title,
      // a note that says no polarity says none: nothing here makes one up
      polarity: x.polarity === 'positive' ? 'positive' : x.polarity === 'negative' || !person ? 'negative' : '',
      // a producer's line with no observed says what it saw in its title (vt-issue/1: "as a person would say it")
      observed: typeof x.observed === 'string' ? x.observed : person ? '' : x.title,
      observedIsTitle: typeof x.observed !== 'string' && !person,
      desired: typeof x.desired === 'string' ? x.desired : '', why: typeof x.why === 'string' ? x.why : '',
      status: `${PROOF[x.proof.state] || x.proof.state} · ${WORK[x.work.state] || x.work.state}`,
      proof: x.proof.state, work: x.work.state, why_state: `${x.proof.why}; ${x.work.why}`,
      from: x.from || null, filed_by: x.filed_by ? x.filed_by.name : null, words: x.words || null,
      source: person ? (x.filed_by ? x.filed_by.name : 'a person') : x.filed_as === 'core' ? 'vt state' : (folder || x.source || 'a producer'),
      kind: x.kind, person, reported: x.reported, edited: x.edited || null, note: x.note || null, links: x.links || [],
      open: x.proof.state !== 'closed',
      // PEP 0019 §3.2: the spec item the row became (vt state's `became`: its id, result, and `missing` when no item of
      // the track has that id)
      became: x.became && x.became.id ? x.became.id : null,
      becameResult: x.became ? x.became.result || null : null,
      becameMissing: !!(x.became && x.became.missing),
      becameStatement: x.became && x.became.statement ? x.became.statement : null,
      // PEP 0020: what each box holds, where the row came from, and what vt state says of it
      observed_media: x.observed_media || [], desired_media: x.desired_media || [], link: x.link || null,
      repeatOf: x.repeat_of || null, repeats: x.repeats || null, conflicts: x.conflicts || [], suggest: x.suggest || null,
      problems: x.problems || [],
    };
  }
  /** A track's rows, or the whole registry with no track, newest first (by when each was filed; an edit never moves a row). */
  function rowsOf(doc, track) {
    const items = ((doc && doc.issues) || {}).items || [];
    const rows = items.filter((x) => !track || x.track === track || (x.tracks || []).includes(track)).map(rowOf);
    // WHY parsed once: a sort of 600 rows parses 12,000 dates, 300 ms of every draw of the sheet (measured, PEP 0023)
    const when = new Map(rows.map((r) => [r, Date.parse(r.reported)]));
    return rows.sort((a, b) => (when.get(b) - when.get(a)) || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
  }
  /** The tab's muted count: the open negatives (not closed on main). */
  const openNegatives = (rows) => rows.filter((r) => r.polarity === 'negative' && r.open).length;
  F.rowsOf = rowsOf;
  F.openNegatives = openNegatives;

  // ------------------------------------------------------------------ the dataset (PEP 0013's seam; pure, tests/test_feedback.py runs it under node)
  const POLARITY = { positive: '+', negative: '−' };
  const withdrawn = (track, doc) => (((doc || (typeof VT !== 'undefined' && VT.doc)) || {}).issues || {}).withdrawn?.filter((x) => !track || (x.tracks || [x.track]).includes(track)) || [];
  const markWords = (r) => [
    ...(r.repeats ? [`said ${r.repeats.count} times`] : []), ...(r.repeatOf ? [`repeat of ${r.repeatOf}`] : []),
    ...(r.conflicts || []).map((c) => `conflicts with ${c.id}`),
    ...((r.suggest && r.suggest.repeat_of) || []).map((c) => `maybe a repeat of ${c.id}`),
    ...((r.suggest && r.suggest.conflicts) || []).map((c) => `maybe conflicts with ${c.id}`),
  ];
  const WORD = { pass: 'pass', fail: 'fail', unverified: 'unverified', measured: 'measured', deferred: 'future' };
  const shortDay = (t) => String(t || '').slice(0, 10);
  /** The first words of a box: what a person reads, with no embed, heading mark or link in it. */
  const firstWords = (text) => String(text || '').replace(/!\[\[[^\]]*\]\]|!\[[^\]]*\]\([^)]*\)/g, ' ').replace(/^\s*#+\s*/gm, '').replace(/\s+/g, ' ').trim().slice(0, 80).trim();
  /** The Name column. Zach, 2026-10-31: the column read "2026-10-31 eve…": the date is the Added column's, so the note's filename goes without
   *  it, and a filename that says nothing (fb-1a2b3c4d) gives way to the first words the row holds. The file keeps its name. */
  function nameOf(r) {
    // WHY the fullwidth marks: a note's filename holds ？ and ： because a Windows path cannot hold ? and :; the sentence had the plain ones
    const stem = String(r.title || '').replace(/\.md$/i, '').replace(/^\d{4}-\d{2}-\d{2}[\s_-]*/, '').replace(/？/g, '?').replace(/：/g, ':').trim();
    if (stem && !/^fb-[0-9a-f]+$/i.test(stem)) return stem;
    return firstWords(r.observed) || firstWords(r.desired) || 'Untitled';
  }
  /** One word for a row in a per-track count: Zach, 2026-10-31: "if multiple than perhaps it only count's for like half, or simplker it just shows
   *  up as a mixed thing". So a row counts once: its track, `mixed` with several, `none` with no track. */
  const trackWord = (tracks) => (tracks.length > 1 ? 'mixed' : tracks[0] || 'none');
  const CAPITAL = (word) => (word ? word[0].toUpperCase() + word.slice(1) : word);
  /** vt-dataui-feedback/2: one row per feedback row, {type, track, ...}, over a track or the whole folder. The sheet hands this and the
   *  .base file to data-ui and nothing else. Computed words (status, marks) are vt state's and live here, never in a note. */
  function dataset(doc, track, { rows = null, items = null, ago = shortDay } = {}) {
    const list = rows || rowsOf(doc, track);
    const specItems = items || (track && typeof VT !== 'undefined' && VT.B && VT.B.track ? ((VT.B.track(track).data || {}).spec_items || []) : []);
    const labels = Object.fromEntries(specItems.map((x) => [x.id, `${x.id} · ${x.statement}`]));
    const trackIds = (((doc && doc.tracks) || []).map((t) => t.id));
    const tags = [...new Set(list.flatMap((r) => r.tags || []))].sort();
    const row = (r) => {
      const said = (r.desired || '').trim();
      return {
        id: r.key, type: 'feedback', track: r.track, row: r.id, title: nameOf(r), byTrack: trackWord(r.tracks || []),
        polarity: POLARITY[r.polarity] || null, observed: r.observed, desired: r.desired, why: r.why || '', notSure: NOT_SURE.test(said),
        tracks: r.tracks, tags: r.tags, from: r.from, filed_by: r.filed_by, words: r.words, kind: r.kind,
        became: r.became ? { value: r.became, text: `${r.became} · ${r.saving ? 'saving' : r.becameMissing ? 'missing' : (WORD[r.becameResult] || 'unverified')}` } : null,
        status: { value: r.status, note: r.why_state }, proof: CAPITAL(PROOF[r.proof] || r.proof), work: CAPITAL(WORK[r.work] || r.work), marks: markWords(r), source: r.source,
        added: { value: r.reported, text: ago(r.reported) }, open: !!r.open,
        repeated: !!(r.repeats || r.repeatOf || (r.suggest && r.suggest.repeat_of)), conflicted: !!((r.conflicts || []).length || (r.suggest && r.suggest.conflicts)),
        // WHY only a row not yet filed: the Sheet saves as you type and moves between rows, so a row that is merely showing its latest save stays
        // editable (the server refuses a stale one, `was`); one with no note yet has nothing to write to
        withdrawn: false, _readOnly: (!!r.saving && String(r.id).startsWith('pending-')) || r.kind !== 'feedback',
      };
    };
    const live = list.map(row);
    const gone = withdrawn(track, doc).map((x) => ({
      id: x.id, type: 'feedback', track: x.track, row: x.id, title: nameOf({ ...x, id: x.id }), byTrack: trackWord(x.tracks || []), polarity: POLARITY[x.polarity] || null,
      observed: x.observed || '', desired: x.desired || '', why: x.why || '', notSure: false, tracks: x.tracks || [], tags: x.tags || [], from: x.from || null,
      filed_by: x.filed_by ? x.filed_by.name : null, words: x.words || null, kind: 'feedback', became: null, status: { value: 'withdrawn' }, proof: null, work: null, marks: [], source: null,
      added: x.reported ? { value: x.reported, text: shortDay(x.reported) } : null, open: false, repeated: false, conflicted: false, withdrawn: true, _readOnly: true,
    }));
    return {
      id: 'vt-feedback',
      title: 'Feedback',
      titleProperty: 'title',
      // WHY in the data too: newest first holds on a view file that names a column that is gone (PEP 0023; data-ui §46)
      defaultSort: [{ property: 'added', direction: 'DESC' }],
      properties: {
        title: { type: 'text', displayName: 'Name', readOnly: true },
        polarity: { type: 'text', displayName: '±', display: 'badge', cycle: true, constraints: { enum: ['−', '+'] }, colors: { '−': 8, '+': 3 } },
        observed: { type: 'text', kind: 'markdown', displayName: 'Observed', long: true },
        desired: { type: 'text', kind: 'markdown', displayName: 'Desired', long: true },
        why: { type: 'text', kind: 'markdown', displayName: 'Why', long: true },
        tracks: { type: 'list', kind: 'multi_select', displayName: 'Tracks', constraints: { enum: trackIds } },
        tags: { type: 'list', kind: 'multi_select', displayName: 'Tags', options: tags.map((name) => ({ name })) },
        from: { type: 'text', displayName: 'From' },
        filed_by: { type: 'text', displayName: 'Filed by', readOnly: true },
        words: { type: 'text', displayName: 'Words', constraints: { enum: ['exact', 'ai'] } },
        status: { type: 'text', displayName: 'Status', readOnly: true },
        marks: { type: 'list', displayName: 'Repeats and conflicts', readOnly: true },
        became: Object.assign({ type: 'text', displayName: 'Became', addRow: false }, specItems.length ? { labels } : { readOnly: true }),
        source: { type: 'text', displayName: 'Source', readOnly: true },
        added: { type: 'date', displayName: 'Added', readOnly: true },
        kind: { type: 'text', displayName: 'Kind', readOnly: true },
        proof: { type: 'text', displayName: 'Proof', readOnly: true },
        work: { type: 'text', displayName: 'Work', readOnly: true },
        type: { type: 'text', displayName: 'Type', hidden: true, readOnly: true },
        track: { type: 'text', displayName: 'Track', hidden: true, readOnly: true },
        byTrack: { type: 'text', displayName: 'Track', hidden: true, readOnly: true },
        row: { type: 'text', displayName: 'Row', hidden: true, readOnly: true },
        open: { type: 'boolean', displayName: 'Open', hidden: true, readOnly: true },
        repeated: { type: 'boolean', displayName: 'Repeated', hidden: true, readOnly: true },
        conflicted: { type: 'boolean', displayName: 'Conflicted', hidden: true, readOnly: true },
        notSure: { type: 'boolean', displayName: 'Not sure', hidden: true, readOnly: true },
        withdrawn: { type: 'boolean', displayName: 'Withdrawn', hidden: true, readOnly: true },
      },
      rows: live.concat(gone),
    };
  }
  F.dataset = dataset;
  if (typeof module !== 'undefined' && module.exports) module.exports = { rowsOf, openNegatives, dataset, PROOF, WORK };
  if (typeof document === 'undefined') return;


  // ================================================================== the sheet (a browser only)
  const esc = VT.esc;
  const BASE = () => window.VT_FEEDBACK_BASE || new URL('static/feedback.base', document.baseURI).href;
  const E = (F.state = { pending: new Map(), rev: 0, spec: null, pickValue: '' });
  const PENDING_MS = 120000;   // after this the bundle is the truth again, whatever it says
  const ALL = '*';             // the sheet of the whole folder, the top-level Feedback page
  F.reset = () => { E.pending.clear(); E.rev += 1; E.spec = null; E.pickValue = ''; for (const part of parts.values()) if (part.el.parentNode) part.el.parentNode.removeChild(part.el); parts.clear(); };
  const canEdit = () => !!(VT.B && VT.B.can && VT.B.can('edit'));

  // ------------------------------------------------------------------ the store: every read and write of a row goes through here
  /* WHY one object: what lies behind the rows is its business (PEP 0021): since PEP 0023, one Markdown note per row. The page asks for
     verbs. Each resolves {ok, status, body}. */
  const store = (F.store = {
    edit: (track, id, fields) => VT.B.act('feedback', Object.assign(track ? { track, id } : { id }, fields)),
    add: (track, fields) => VT.B.act('feedback', Object.assign(track ? { track } : {}, fields)),
    attach: (track, file) => VT.B.attach(track || '', file),
    spec: (body) => VT.B.act('spec', body),
    views: (space, text) => VT.B.act('base', { space, name: 'feedback', text }),
    /** A note's raw text: {text, rev}; rev is what act/note checks, so a save never lands on a file that moved. */
    async read(note) {
      const r = await fetch(VT.B.ref(note.ref), { cache: 'no-cache' });
      if (!r.ok) throw new Error(`${note.file}: HTTP ${r.status}`);
      const text = await r.text();
      return { text, rev: await sha256(text) };
    },
    write: (id, text, rev) => VT.B.act('note', { id, text, rev }),
  });
  async function sha256(text) {
    const bytes = new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text)));
    return [...bytes].map((b) => b.toString(16).padStart(2, '0')).join('');
  }
  const failed = (answer) => (answer && answer.body && answer.body.error) || (answer ? `HTTP ${answer.status}` : 'not sent');
  async function call(run) {
    try { return await run(); } catch (err) { return { ok: false, body: { error: err && err.message ? err.message : String(err) } }; }
  }
  async function act(run) {
    const answer = await call(run);
    if (!answer.ok) { VT.toast(`Not saved: ${failed(answer)}`); return null; }
    if (VT.refresh) VT.refresh();
    return answer.body || {};
  }
  const same = (a, b) => (Array.isArray(a) || Array.isArray(b) ? JSON.stringify(a || []) === JSON.stringify(b || []) : (a ?? '') === (b ?? ''));

  /** The bundle's rows with this viewer's sent writes over them, until the bundle carries each one. */
  function shown(track) {
    const rows = rowsOf(VT.doc, track);
    const all = track ? rowsOf(VT.doc, null) : rows;
    const now = Date.now();
    const byKey = new Map(all.map((r) => [r.key, r]));
    for (const [key, p] of [...E.pending]) {
      const row = byKey.get(key);
      // WHY trimmed: a note keeps a section without the blank lines around it, so text typed with a trailing newline never reads back the same,
      // and the Sheet (which saves as you type) would hold the row "saving" for the whole PENDING_MS
      const landed = row && Object.keys(p.fields).every((k) => (k === 'withdrawn' ? false : same(row[k], p.fields[k]) || (typeof row[k] === 'string' && typeof p.fields[k] === 'string' && row[k].trim() === p.fields[k].trim())));
      const gone = p.fields.withdrawn === true && !row && !p.isNew;
      if (landed || gone || now - p.at > PENDING_MS) { E.pending.delete(key); E.rev += 1; }
    }
    const out = rows.map((r) => {
      const p = E.pending.get(r.key);
      return p ? Object.assign({}, r, p.fields, p.show, { saving: true }) : r;
    }).filter((r) => !(r.saving && r.withdrawn === true));
    for (const [key, p] of E.pending) {
      if (p.isNew && !byKey.has(key) && (!track || (p.fields.tracks || [p.track]).includes(track))) {
        out.unshift(Object.assign({ key, id: p.id, track: p.track, tracks: p.track ? [p.track] : [], tags: [], title: '', person: true, kind: 'feedback', source: 'you',
          status: 'saving…', why_state: 'sent; vt state shows its states with the next bundle', reported: new Date(p.at).toISOString(), open: true, saving: true, conflicts: [] }, p.fields, p.show));
      }
    }
    return out;
  }
  const findRow = (key) => shown(null).find((r) => r.key === key) || null;
  const pend = (key, entry) => { E.pending.set(key, entry); E.rev += 1; };
  const feedAll = () => { for (const key of parts.keys()) feed(key); };

  /** One edit of one row: refused rows say why (the hook hands that to the cell); a good one shows at once, until the bundle has it. */
  async function edit(key, fields, show = {}, was = null) {
    const r = findRow(key);
    if (!r) return { ok: false, reason: 'This row is gone.' };
    // WHY `was` (data-ui's Sheet saves as you type): the server refuses a section the note holds differently now, so an autosave never
    // writes over a change made in Obsidian or by an agent a moment ago. Only a note's row has a file to check.
    const answer = await call(() => store.edit(r.note ? null : r.track, r.id, r.note && was ? Object.assign({ was }, fields) : fields));
    if (!answer.ok) {
      // WHY the overlay goes: a stale refusal means the file holds something this page has not seen, and the overlay (our last save) would hide it
      if (answer.status === 409) { E.pending.delete(key); E.rev += 1; feedAll(); if (VT.refresh) VT.refresh(); }
      return { ok: false, reason: failed(answer) };
    }
    const prev = E.pending.get(key);
    pend(key, { at: Date.now(), track: r.track, id: r.id, isNew: !!(prev && prev.isNew), fields: Object.assign({}, prev ? prev.fields : {}, fields), show: Object.assign({}, prev ? prev.show : {}, show) });
    feedAll();
    if (VT.refresh) VT.refresh();
    return { ok: true };
  }
  const cellWords = (cell) => (cell && typeof cell === 'object' && 'value' in cell ? cell.value : cell);
  const polarityOf = (cell) => (cellWords(cell) === '+' ? 'positive' : 'negative');
  /** data-ui's hook: a cell's change, as the row's fields. */
  function acceptEdit({ id, set, row }) {
    const fields = {}, show = {}, was = {};
    for (const [p, cell] of Object.entries(set)) {
      if (p === 'polarity') fields.polarity = polarityOf(cell);
      else if (['observed', 'desired', 'why', 'from', 'words'].includes(p)) {
        fields[p] = cellWords(cell) || '';
        if (row && ['observed', 'desired', 'why'].includes(p)) was[p] = cellWords(row[p]) || '';
      }
      else if (p === 'tracks' || p === 'tags') fields[p] = cell || [];
      else if (p === 'became') { fields.became = cellWords(cell) || null; if (fields.became) { show.becameResult = null; show.becameMissing = false; } }
      else return { ok: false, reason: `${p} is computed.` };
    }
    return edit(id, fields, show, Object.keys(was).length ? was : null);
  }
  /** data-ui's hook: New. A new note, with whatever words come with it, tagged with the track it was added on. */
  async function acceptAdd(t, { set }) {
    const fields = {};
    if (cellWords(set.polarity)) fields.polarity = polarityOf(set.polarity);
    for (const box of ['observed', 'desired', 'why']) if (cellWords(set[box])) fields[box] = cellWords(set[box]);
    // WHY by name: New is an empty row with its first box open; a row that says nothing is refused otherwise
    const answer = await call(() => store.add(t, Object.keys(fields).length ? fields : { blank: true }));
    if (!answer.ok) return { ok: false, reason: failed(answer) };
    const id = (answer.body && answer.body.issue) || `pending-${Date.now()}`;
    pend(id, { at: Date.now(), track: t, id, isNew: true, fields, show: {} });
    feedAll();
    if (VT.refresh) VT.refresh();
    return { ok: true, id };
  }
  /** data-ui's hook: a file a markdown cell took: stored beside the notes; `embed` is what the note says of it. */
  async function acceptFile(t, { file }) {
    const answer = await call(() => store.attach(t, file));
    if (!answer.ok) return { ok: false, reason: failed(answer) };
    const a = answer.body;
    return { ok: true, attachment: { name: a.name, kind: a.kind, ref: a.ref, url: VT.B.ref(a.ref), embed: a.embed } };
  }

  // ------------------------------------------------------------------ the panel: the note itself, in Zach's viewer
  const viewer = { promise: null };
  function loadViewer() {
    if (viewer.promise) return viewer.promise;
    const base = VT.viewerBase();
    if (!document.querySelector('link[data-note-css]')) {
      const link = document.createElement('link');
      link.rel = 'stylesheet'; link.href = `${base}like-obsidian.css`; link.dataset.noteCss = '';
      document.head.appendChild(link);
    }
    viewer.promise = import(/* @vite-ignore */ `${base}like-obsidian.js`);
    // WHY here: the server's first read of a big vault takes seconds (PEP 0023), so it starts beside the viewer's download, not at the first click; the answer is dropped, the server keeps it
    vaultGet('properties');
    return viewer.promise;
  }
  const themeNow = () => { const t = document.documentElement.dataset.theme; return t === 'light' || t === 'dark' ? t : matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'; };
  const vaultUrl = (what, target, note) => `api/vault/${what}?target=${encodeURIComponent(target)}&from=${encodeURIComponent((note && note.file) || '')}`;
  const vaultGet = (what, params) => fetch(`api/vault/${what}${params ? `?${params}` : ''}`, { cache: 'no-cache' }).then((x) => (x.ok ? x.json() : null)).catch(() => null);
  /** Obsidian's name for the vault, as the server wrote it into a link of this row (its note, else a producer's obsidian:// link): never typed here. */
  function vaultNameOf(r) {
    const uri = r && ((r.note && r.note.uri) || (r.links || []).map((l) => l.url).find((u) => /^obsidian:/.test(u)));
    try { return uri ? new URL(uri).searchParams.get('vault') : null; } catch (e) { return null; }
  }
  /** PEP 0023: what only the host knows of the vault, for the viewer's Properties panel and `[[` completion. Each read is made when the viewer first
   *  asks (the types, which it needs to draw, when it opens) and kept for this panel's life; the server answers from one index of the vault. */
  function vaultOptions(r, canWrite) {
    const types = {};   // the viewer's `types`; filled when the vault answers, and kept in step with a change made here
    let known = null;
    const loaded = () => (known = known || vaultGet('properties').then((p) => { if (p) Object.assign(types, p.types); return p; }));
    const values = new Map();
    const links = new Map();
    const vault = vaultNameOf(r);
    const properties = {
      types,
      suggestKeys: async () => { const p = await loaded(); return p ? p.keys.map(({ key, type }) => ({ key, type })) : []; },
      suggestValues: (key) => {
        if (!values.has(key)) values.set(key, vaultGet('property-values', `key=${encodeURIComponent(key)}`).then((v) => v || []));
        return values.get(key);
      },
    };
    if (canWrite) {
      // WHY the vault's own file and an `auto` that removes the key: Obsidian's Automatic leaves no entry (core/properties.py)
      properties.onTypeChange = async (key, type) => {
        const answer = await call(() => VT.B.act('property', { key, type: type || 'auto' }));
        if (!answer.ok) { VT.toast(`Not saved: ${failed(answer)}`); return; }
        if (type) types[key] = type; else delete types[key];
        const p = await loaded();
        const hit = p && p.keys.find((k) => k.key === key);
        if (hit && type) hit.type = type;
      };
    }
    // WHY the search URI and the same gate as openLink: a tag opens in Obsidian's own search, which only a page that may open links can reach
    if (vault) properties.onTagClick = (tag) => { if (VT.B.can('open_links')) window.location.href = `obsidian://search?vault=${encodeURIComponent(vault)}&query=tag:%23${encodeURIComponent(tag)}`; };
    const suggestLinks = (query) => {
      if (!links.has(query)) links.set(query, vaultGet('links', `q=${encodeURIComponent(query)}`).then((v) => v || []));
      return links.get(query);
    };
    return { loaded, options: { properties, suggestLinks } };
  }
  // Obsidian's way into Source mode is the view menu; here one control in the panel head. A view preference, kept per browser, never in the vault (core/parity.py VIEW_PREFERENCES).
  const SOURCE_KEY = 'vt-note-source-mode';
  const sourceWanted = () => { try { return localStorage.getItem(SOURCE_KEY) === '1'; } catch (e) { return false; } };
  const sourceKeep = (on) => { try { localStorage.setItem(SOURCE_KEY, on ? '1' : '0'); } catch (e) { /* no storage: it holds for this panel only */ } };
  const VISIBLE_MEDIA = /\.(png|jpe?g|gif|webp|svg|bmp|avif|mp4|webm|mov|m4v|ogv)$/i;
  /** Everything `![[note]]` in the text says, fetched first: the viewer asks for it synchronously (see its dev/main.js). */
  async function embedsOf(text, note) {
    const out = new Map();
    const targets = [...text.matchAll(/!\[\[([^\]\n|#]+)/g)].map((m) => m[1].trim()).filter((t) => !VISIBLE_MEDIA.test(t));
    await Promise.all([...new Set(targets)].map(async (target) => {
      try { const r = await fetch(vaultUrl('file', target, note), { cache: 'no-cache' }); out.set(target, r.ok ? await r.text() : null); } catch (e) { out.set(target, null); }
    }));
    return out;
  }
  /** Where a row's source note is: a producer's row keeps its own file (a /rate note), and this reads that file, never a copy of it. */
  function vaultPathOf(r) {
    const url = (r.links || []).map((l) => l.url).find((u) => /^obsidian:/.test(u));
    if (!url) return null;
    try { const q = new URL(url).searchParams; return q.get('filepath') || q.get('file'); } catch (e) { return null; }
  }
  /** A row with no file of its own: its words, as the note it would be. */
  function synthetic(r) {
    const lines = [`kind: ${r.kind}`, `status: ${r.status}`, `source: ${JSON.stringify(r.source || '')}`];
    return `---\n${lines.join('\n')}\n---\n\n# Observed\n\n${r.observed || ''}\n\n# Desired\n\n${r.desired || ''}\n`;
  }
  /** Zach: "what did AI do intially and then what did I add or edit": who said it first, and what changed it, quiet above the note. All of
   *  it is computed as the panel opens; none of it is in the note. An edit in Obsidian has no author: the line says so, and says who that
   *  normally is, because that is an assumption. */
  function trailHtml(trail, open, isSource) {
    if (!trail || !trail.captured) return '';
    const first = trail.captured;
    const words = trail.words === 'ai' ? ` · ${esc(first.by)}'s words` : '';
    const names = [...new Set((trail.edits || []).filter((e) => e.by).map((e) => e.by))];
    const edited = [...(names.length ? [`edited by ${names.join(', ')}`] : []), ...(trail.outside || (trail.edits || []).some((e) => !e.by) ? ['edited outside vt, normally Zach in Obsidian'] : [])];
    const say = `<span>Captured by ${esc(first.by)} · ${esc(shortDay(first.at))}${words}${edited.length ? ` · ${esc(edited.join(', '))}` : ''}</span>`;
    const source = `<button type="button" class="fb-compare" data-act="fbsource" data-testid="vt-fb-source" aria-pressed="${isSource ? 'true' : 'false'}">${isSource ? 'Back to the note' : 'Source'}</button>`;
    const compare = trail.changed ? ` <button type="button" class="fb-compare" data-act="fbcompare" data-testid="vt-fb-compare" aria-expanded="${open ? 'true' : 'false'}">${open ? 'Hide' : 'Compare with the original'}</button>` : '';
    const rows = open && trail.diff ? `<div class="fb-diff" data-testid="vt-fb-diff">${trail.diff.map((d) => `<div class="fb-diff-${esc(d.op)}">${esc(d.text) || ' '}</div>`).join('')}</div>` : '';
    return `${say}${compare} · ${source}${rows}`;
  }
  /** data-ui's el.pageRenderer: the note in the side panel. Saves as you type, and a file saved elsewhere comes in unless you are mid-edit. */
  function notePage(host, { row }) {
    const box = document.createElement('div');
    box.className = 'fb-note';
    box.dataset.testid = 'vt-fb-note';
    const bar = document.createElement('div');
    bar.className = 'fb-note-bar';
    bar.hidden = true;
    const told = document.createElement('div');
    told.className = 'fb-trail';
    told.dataset.testid = 'vt-fb-trail';
    host.append(bar, told, box);
    const state = { view: null, rev: null, dirty: false, timer: 0, gone: false, note: null, lastUpdate: 0, source: sourceWanted() };
    const r = findRow(row.id) || null;
    state.note = r ? r.note : null;
    const say = (html) => { bar.innerHTML = html || ''; bar.hidden = !html; };
    const save = async () => {
      state.timer = 0;
      if (!state.view || !state.dirty) return;
      const text = state.view.doc();
      const answer = await call(() => store.write(row.id, text, state.rev));
      if (state.gone) return;
      if (answer.ok) {
        state.rev = answer.body.rev;
        state.dirty = state.view.doc() !== text;
        if (state.dirty) state.timer = setTimeout(save, 400);
        say('');
        return;
      }
      if (answer.status === 409 && answer.body && typeof answer.body.text === 'string') {
        state.theirs = answer.body;
        say(`<span>This note changed on disk.</span> <button type="button" class="btn small" data-fb-note="theirs">Use the file</button> <button type="button" class="btn ghost small" data-fb-note="mine">Keep mine</button>`);
        return;
      }
      say(`<span class="warn">Not saved: ${esc(failed(answer))}</span>`);
    };
    bar.addEventListener('click', (ev) => {
      const b = ev.target.closest('[data-fb-note]');
      if (!b || !state.theirs) return;
      if (b.dataset.fbNote === 'theirs') { state.view.setDoc(state.theirs.text); state.dirty = false; } else { state.dirty = true; state.timer = setTimeout(save, 0); }
      state.rev = state.theirs.rev;
      state.theirs = null;
      say('');
    });
    const followTheme = () => { if (state.view) state.view.setTheme(themeNow()); box.dataset.theme = themeNow(); };
    const media = matchMedia('(prefers-color-scheme: dark)');
    const watch = new MutationObserver(followTheme);
    watch.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
    media.addEventListener('change', followTheme);
    followTheme();
    const mount = async () => {
      let text, rev = null, readOnly = !canEdit() || !state.note, note = state.note;
      if (note) ({ text, rev } = await store.read(note));
      else {
        const path = r ? vaultPathOf(r) : null;
        const got = path ? await fetch(vaultUrl('file', path, null), { cache: 'no-cache' }).catch(() => null) : null;
        text = got && got.ok ? await got.text() : synthetic(r || {});
      }
      const kit = vaultOptions(r, !readOnly);
      // WHY a wait of 1.5 s at most for the types: the first read of a big vault takes seconds, and the note must not wait for it
      const [mod, embeds] = await Promise.all([loadViewer(), embedsOf(text, note), Promise.race([kit.loaded(), new Promise((done) => setTimeout(done, 1500))])]);
      if (state.gone) return;
      state.rev = rev;
      const known = new Map();
      state.view = mod.mountNote(box, {
        ...kit.options, sourceMode: state.source,
        doc: text, title: (r && r.title) || row.title || '', theme: themeNow(), readOnly,
        onChange: () => { state.dirty = true; clearTimeout(state.timer); state.timer = setTimeout(save, 500); },
        resolveLink: async (target) => {
          if (!known.has(target)) known.set(target, fetch(vaultUrl('resolve', target, note)).then((x) => (x.ok ? x.json() : null)).catch(() => null));
          return known.get(target);
        },
        // WHY a click in the note leaves the page only for a note that is not a row: a row opens right here
        openLink: async (target) => {
          const hit = await fetch(vaultUrl('resolve', target, note)).then((x) => (x.ok ? x.json() : null)).catch(() => null);
          if (!hit || !hit.exists) return;
          const own = rowsOf(VT.doc, null).find((x) => x.note && hit.path.endsWith(`/${x.note.file}`));
          if (own) { const el = host.closest('data-views'); if (el) el.openPeek(own.key); return; }
          if (hit.uri && VT.B.can('open_links')) window.location.href = hit.uri;
        },
        openUrl: (url) => { const safe = safeUrl(url); if (safe) window.open(safe, '_blank', 'noopener'); },
        resolveMedia: (target) => vaultUrl('file', target, note),
        resolveEmbed: (target) => embeds.get(target) ?? null,
      });
      followTheme();
      sourceControl();
    };
    /** The toggle, beside "Open in Obsidian": its label says what a click does. Put back if the panel's head is drawn again. */
    const sourceControl = () => {
      const head = host.closest('.dv-open-rec') && host.closest('.dv-open-rec').querySelector('.dv-open-actions');
      if (!head || !state.view) return;
      let b = head.querySelector('[data-fb-source]');
      if (!b) {
        b = document.createElement('button');
        b.type = 'button'; b.className = 'dv-btn fb-source-mode'; b.dataset.fbSource = ''; b.dataset.testid = 'vt-fb-source-mode';
        b.addEventListener('click', () => {
          state.source = !state.source;
          sourceKeep(state.source);
          // WHY guarded: a viewer built before Source mode has no setSourceMode, and the choice is still kept
          if (typeof state.view.setSourceMode === 'function') state.view.setSourceMode(state.source);
          b.textContent = state.source ? 'Live Preview' : 'Source mode';
        });
        head.insertBefore(b, head.querySelector('.dv-open-else'));
      }
      b.textContent = state.source ? 'Live Preview' : 'Source mode';
    };
    const tell = async () => {
      if (!state.note) return;
      const r2 = await fetch(`api/feedback/trail?id=${encodeURIComponent(row.id)}`, { cache: 'no-cache' }).catch(() => null);
      const trail = r2 && r2.ok ? await r2.json() : null;
      if (!state.gone) told.innerHTML = trailHtml(trail, state.open, state.source);
    };
    told.addEventListener('click', (ev) => {
      // WHY a word here: the note's properties are the panel in every other mode, so this is the one way to their raw YAML (Zach: "You only see the raw propreties in source mode")
      if (ev.target.closest('[data-act="fbsource"]')) { state.source = !state.source; if (state.view) state.view.setSource(state.source); tell(); return; }
      if (!ev.target.closest('[data-act="fbcompare"]')) return;
      state.open = !state.open;
      tell();
    });
    mount().then(tell).catch((err) => { say(`<span class="warn">This note could not be read: ${esc(err && err.message ? err.message : String(err))}</span>`); });
    return {
      /** The bundle moved: a save elsewhere comes in, unless this panel holds words of its own. */
      async update() {
        sourceControl();
        if (!state.view || !state.note || state.dirty) return;
        const now = findRow(row.id);
        if (now && now.note) state.note = now.note;
        const held = await call(async () => ({ ok: true, body: await store.read(state.note) }));
        tell();
        if (state.gone || !held.ok || state.dirty || held.body.rev === state.rev) return;
        state.view.setDoc(held.body.text);
        state.rev = held.body.rev;
      },
      destroy() {
        if (state.dirty) save();
        state.gone = true;
        clearTimeout(state.timer);
        watch.disconnect();
        media.removeEventListener('change', followTheme);
        if (state.view) state.view.destroy();
      },
    };
  }

  // ------------------------------------------------------------------ the row's own controls, at the foot of its panel
  const RESULT = { pass: 'pass', fail: 'fail', unverified: 'unverified', measured: 'measured', deferred: 'future' };
  /** The spec items a row can become: the track file's (vt state's), active first. */
  const itemsOf = (track) => {
    const d = VT.B && VT.B.track && track ? VT.B.track(track).data : null;
    return ((d && d.spec_items) || []).slice().sort((a, b) => (a.status === 'deferred') - (b.status === 'deferred'));
  };
  const VERIFY = ['test', 'kpi', 'analysis', 'inspection', 'demonstration'];
  const shortDate = (iso) => (typeof iso === 'string' ? iso.slice(0, 10) : '');
  const jump = (id, kind, words) => `<button type="button" class="fb-jump" data-act="fbjump" data-id="${esc(id)}" data-kind="${esc(kind)}" title="${esc(words || id)}">${esc(id)}</button>`;
  const textOf = (rows, id) => { const r = rows.find((x) => x.id === id); return r ? (r.observed || r.desired) : ''; };
  /** What vt state computes of a row: said N times, a repeat, a conflict, and its maybes. Read-only: a computed view, never a mark on a note. */
  function marks(r, rows) {
    const out = [];
    if (r.repeats) out.push(`<span class="fb-mark" data-testid="vt-fb-repeats" title="Said on ${esc(r.repeats.dates.map(shortDate).join(', '))}">said ${r.repeats.count} times</span>`);
    if (r.repeatOf) out.push(`<span class="fb-mark" data-testid="vt-fb-repeat-of">repeat of ${jump(r.repeatOf, 'feedback', textOf(rows, r.repeatOf))}</span>`);
    for (const c of r.conflicts || []) out.push(`<span class="fb-mark conflict" data-testid="vt-fb-conflict" title="${esc(c.why || c.text || '')}">conflicts with ${jump(c.id, c.kind, c.text)}</span>`);
    const maybe = (c, kind, word) => `<span class="fb-maybe" data-testid="vt-fb-suggest" data-kind="${kind}" title="${esc(`Computed from the words, ${Math.round(c.score * 100)} % alike.`)}">maybe ${word} ${jump(c.id, c.kind || 'feedback', c.text)}</span>`;
    if (r.suggest) {
      for (const c of r.suggest.repeat_of || []) out.push(maybe(c, 'repeat', 'a repeat of'));
      for (const c of r.suggest.conflicts || []) out.push(maybe(c, 'conflict', 'in conflict with'));
    }
    return out.length ? `<div class="fb-marks" data-testid="vt-fb-marks">${out.join('')}</div>` : '';
  }
  /** Which spec item a row became: one that exists, or a new one made here (act/spec, PEP 0019 G-4), its source the row. */
  function becameHtml(r, editable) {
    if (r.became) {
      const word = r.saving ? 'saving' : r.becameMissing ? 'missing' : (RESULT[r.becameResult] || 'unverified');
      const why = r.becameMissing ? `No spec item ${r.became} on this track` : r.becameStatement || r.became;
      return `<p class="fb-line"><button type="button" class="fb-became" data-act="fbbecame" data-id="${esc(r.became)}" data-track="${esc(r.track || '')}" data-testid="vt-fb-became" data-result="${esc(word)}" title="${esc(why)} · open it on the Spec tab"><span class="fb-bid">${esc(r.became)}</span> <span class="fb-res ${esc(word)}">${esc(word)}</span></button>`
        + (editable ? ` <button type="button" class="btn ghost small" data-act="fbunbecame" data-key="${esc(r.key)}" data-testid="vt-fb-unbecame">Did not become ${esc(r.became)}</button>` : '') + '</p>';
    }
    const track = r.tracks[0] || r.track;
    if (!editable || !track) return '';
    if (!E.spec || E.spec.key !== r.key) E.spec = { key: r.key, statement: r.desired || r.observed || '', verb: r.polarity === 'positive' ? 'should' : 'shall', verify: 'test' };
    const d = E.spec;
    const items = itemsOf(track);
    const link = items.length ? `<label class="fb-pick-l"><span class="faint">Became</span><select class="fb-pick" data-fb="became" data-testid="vt-fb-became-select"><option value="">Pick a spec item…</option>${items.map((x) => `<option value="${esc(x.id)}"${E.pickValue === x.id ? ' selected' : ''}>${esc(x.id)} · ${esc(x.statement)}</option>`).join('')}</select></label><span class="fb-pick-go"><button type="button" class="btn small" data-act="fbbecamesave" data-key="${esc(r.key)}" data-testid="vt-fb-became-save">Link</button></span>` : '';
    return `${link}<div class="fb-new" data-testid="vt-fb-newspec"><span class="faint">${link ? 'Or a new spec item from this row:' : 'A new spec item from this row:'}</span>`
      + `<textarea class="fb-in" data-fb="spec-statement" data-testid="vt-fb-newspec-statement" rows="2" aria-label="The requirement" placeholder="The … shall …">${esc(d.statement)}</textarea>`
      + `<span class="fb-pick-go"><select class="fb-pick fb-small" data-fb="spec-verb" data-testid="vt-fb-newspec-verb" aria-label="Importance">${['shall', 'should'].map((v) => `<option${d.verb === v ? ' selected' : ''}>${v}</option>`).join('')}</select>`
      + `<select class="fb-pick fb-small" data-fb="spec-verify" data-testid="vt-fb-newspec-verify" aria-label="Verified by">${VERIFY.map((v) => `<option${d.verify === v ? ' selected' : ''}>${v}</option>`).join('')}</select>`
      + `<button type="button" class="btn small" data-act="fbnewspec" data-key="${esc(r.key)}" data-testid="vt-fb-newspec-save">Add spec item</button></span></div>`;
  }
  /** Where a row came from: the file, or the producer's own note it links to. */
  function sourceHtml(r) {
    const links = [...(r.link ? [{ name: r.link.kind === 'transcript' ? 'transcript' : r.link.kind === 'url' ? 'link' : 'note', url: r.link.url, title: r.link.ref }] : []), ...(r.links || []).map((l) => ({ name: l.name || 'note', url: l.url, title: l.url }))];
    if (!links.length) return '';
    const can = VT.B.can('open_links');
    const open = (l) => { const url = can ? safeUrl(l.url) : null; return url ? `<a class="fb-link" href="${esc(url)}" data-testid="vt-fb-link" title="${esc(l.title || '')}">${esc(l.name)}</a>` : `<span class="fb-link off" data-testid="vt-fb-link" title="${esc(l.title || '')}">${esc(l.name)}</span>`; };
    return `<p class="fb-line">From ${esc(r.source)} · ${links.map(open).join(' · ')}</p>`;
  }
  /** The foot of a row's panel: data-ui's peekExtra hook. */
  function rowPage(row) {
    const editable = canEdit();
    if (row.withdrawn === true) return editable ? `<div class="fb-page" data-testid="vt-fb-page"><button type="button" class="btn small" data-act="fbrestore" data-id="${esc(row.row)}" data-testid="vt-fb-restore">Put back</button></div>` : '';
    const rows = shown(null);
    const r = rows.find((x) => x.key === row.id);
    if (!r) return '';
    const live = editable && !r.saving;
    const said = marks(r, rows);
    return `<div class="fb-page" data-testid="vt-fb-page"><p class="fb-line fb-state" data-testid="vt-fb-status" title="${esc(r.why_state || '')}">${esc(r.status)}</p><h3>Became</h3>${becameHtml(r, live)}${said ? `<h3>Repeats and conflicts</h3>${said}` : ''}${sourceHtml(r)}`
      + (live && r.note ? `<p class="fb-line fb-gone"><button type="button" class="btn ghost small" data-act="fbwithdraw" data-key="${esc(r.key)}" data-testid="vt-fb-withdraw" aria-label="Withdraw this feedback">Withdraw</button></p>` : '') + '</div>';
  }

  // ------------------------------------------------------------------ the sheet: one <data-views>, for a track or for the whole folder, kept (VT.keep)
  const kit = { promise: null, core: null, text: null, failed: null, ready: false };
  function load() {
    if (kit.promise) return kit.promise;
    if (!document.querySelector('link[data-dui-css]')) {
      const link = document.createElement('link');
      link.rel = 'stylesheet'; link.href = `${VT.kitBase()}data-ui.css`; link.dataset.duiCss = '';
      document.head.appendChild(link);
    }
    kit.promise = Promise.all([
      import(/* @vite-ignore */ `${VT.kitBase()}data-ui.js`),
      fetch(BASE(), { cache: 'no-cache' }).then((r) => { if (!r.ok) throw new Error(`feedback.base: HTTP ${r.status}`); return r.text(); }),
    ]).then(([core, text]) => {
      kit.core = core; kit.text = text; kit.ready = true;
      if (VT.render) VT.render();
    }).catch((err) => {
      kit.failed = err && err.message ? err.message : String(err);
      if (VT.render) VT.render();
    });
    return kit.promise;
  }
  F.load = load;
  F.ready = () => kit.ready;
  F.failed = () => kit.failed;
  /** The space whose view file a sheet reads: a track's own, and for the whole folder the first that has one. */
  const spaceOf = (t) => (t && t.space) || (VT.doc && VT.doc.views_home) || Object.keys((VT.doc && VT.doc.views) || {})[0] || null;
  /** The file the space holds, as the bundle carries it; the shipped one on a page with none (an export, a first tick). */
  const fileOf = (t) => (((VT.doc && VT.doc.views) || {})[spaceOf(t)] || {}).feedback || null;
  const parts = new Map();
  F.element = (track) => (parts.get(track || ALL) || {}).el || null;
  /** A hand edit that does not parse: the sheet stays as it was, and the tab says where. */
  function parseFile(part, text) {
    try { part.problem = null; return kit.core.parseBase(text); } catch (err) { part.problem = err && err.message ? err.message : String(err); return null; }
  }
  function feed(key) {
    const part = parts.get(key);
    if (!part) return;
    const track = key === ALL ? null : key;
    const data = dataset(VT.doc, track, { rows: shown(track) });
    const stamp = JSON.stringify(data);
    if (stamp === part.stamp) return;
    part.stamp = stamp;
    part.el.data = data;
    part.el.refreshPeek();
  }
  /** Where a thumbnail in a cell is: the row's own ref, else the vault's answer for the text as written. */
  function mediaUrl(src, { row }) {
    const r = findRow(row.id);
    const base = decodeURI(String(src)).split('/').pop();
    const found = r ? [...r.observed_media, ...r.desired_media].find((m) => m.name === base && m.ref) : null;
    return found ? VT.B.ref(found.ref) : vaultUrl('file', src, r && r.note);
  }
  function make(t, text) {
    const el = document.createElement('data-views');
    const track = t ? t.id : null;
    const live = canEdit();
    el.id = track ? `vt-feedback-views-${track}` : 'vt-issues-views';
    el.className = track ? 'vt-feedback-views' : 'vt-feedback-views vt-issues-views';
    el.dataset.testid = track ? 'vt-fb-views' : 'vt-issues-views';
    // no-url: the page's hash is Vibe Tracks' router
    el.setAttribute('no-url', '');
    el.setAttribute('frame', 'flush');
    el.setAttribute('view-counts', '');
    // the count is on the view's own tab; the sheet opens with one line less
    el.setAttribute('status', 'off');
    // WHY toolbar="bar": data-ui's own one-row bar, tabs left and tools right, as Robot Parts has it and Notion draws it (Zach: "It looks ok in Robot Parts..")
    el.setAttribute('toolbar', 'bar');
    el.setAttribute('views', 'tabs');
    el.setAttribute('labels', 'icons');
    el.setAttribute('search', 'icon');
    // WHY fill: the sheet runs to the window's bottom whatever stands above it, so its scrollbars are on screen and the page itself never scrolls
    // (the gap on a track's tab is the quiet line under the sheet and the page's foot)
    el.setAttribute('fill', track ? '60' : '8');
    el.setAttribute(live ? 'editable' : 'persist', live ? '' : 'local');
    if (live) {
      el.acceptEdit = acceptEdit;
      el.acceptAdd = (ask) => acceptAdd(track, ask);
      el.acceptFile = (ask) => acceptFile(track, ask);
      // every change of the sheet goes into the space's file; a share's viewer keeps theirs in this browser
      el.persistView = async ({ text: next }) => {
        const answer = await call(() => store.views(spaceOf(t), next));
        if (!answer.ok) VT.toast(`Views not saved: ${failed(answer)}`);
        return answer.ok ? { ok: true } : { ok: false, reason: failed(answer) };
      };
    }
    el.peekExtra = (row) => rowPage(row);
    el.resolveMedia = mediaUrl;
    // WHY only under vt serve: an export or a share has no file to open, and data-ui's own page shows the row's words
    if (document.querySelector('meta[name="vt-serve"]')) {
      el.pageRenderer = notePage;
      // WHY now and not at the first open: the viewer is a large bundle, and a first click should open a note, not wait for it (measured in PEP 0023)
      if (window.requestIdleCallback) requestIdleCallback(loadViewer, { timeout: 2000 }); else setTimeout(loadViewer, 500);
      // Zach: "One of theoptoins should be open in... side peek or obsidan". Only where a vault holds the file; a producer's row, its own note
      el.openElsewhere = (row) => {
        const r = findRow(row.id);
        const uri = r && ((r.note && r.note.uri) || (r.links || []).map((l) => l.url).find((u) => /^obsidian:/.test(u)));
        return uri ? { label: 'Obsidian', href: uri } : null;
      };
    }
    // WHY the page's viewer: its zoom, its arrows, one lightbox across the app
    el.addEventListener('data-views-media', (ev) => {
      ev.preventDefault();
      VT.media.open(ev.detail.list.map((a) => ({ kind: a.kind, url: a.url, caption: a.name })), ev.detail.index);
    });
    // the peek's own controls live with the sheet on <body>, outside #vt-home's delegation
    el.addEventListener('click', (ev) => {
      const b = ev.target.closest && ev.target.closest('.dv-peek-extra [data-act]');
      if (!b) return;
      ev.preventDefault();
      const fn = VT.actions[b.dataset.act];
      if (fn) Promise.resolve(fn(b, ev, el)).then(() => el.refreshPeek());
    });
    el.baseText = text;
    el.base = parseFile({}, text) || kit.core.parseBase(kit.text);
    return { el, file: text, stamp: null, problem: null };
  }
  /** After a render: the sheet into its kept host, the rows fed, a changed file taken in. `t` is a track, or null for the whole folder. */
  function mount(t, slot, tries = 0) {
    if (!kit.ready || !VT.keep) return;
    if (!document.querySelector(`[data-keep-slot="${CSS.escape(slot)}"]`)) {
      if (tries < 30) requestAnimationFrame(() => mount(t, slot, tries + 1));
      return;
    }
    const key = t ? t.id : ALL;
    const held = fileOf(t);
    const text = held ? held.text : kit.text;
    let part = parts.get(key);
    if (!part) { part = make(t, text); parts.set(key, part); } else if (text !== part.file) {
      // the file changed by a hand or an agent: the sheet follows; our own write comes back equal to baseText and changes nothing
      const was = part.problem;
      const doc = parseFile(part, text);
      if (doc && text !== part.el.baseText) { part.el.baseText = text; part.el.base = doc; }
      if (part.problem !== was) requestAnimationFrame(() => VT.render());
    }
    part.file = text;
    feed(key);
    const host = VT.keep.mount(slot, part.el, { mode: 'host' });
    part.el.fit();
    host.dataset.testid = t ? 'vt-fb-host' : 'vt-issues-host';
    const r = VT.route;
    if (t && r && r.query && r.query.row) {
      // a link may name a row (?row=<id>, a spec item's feedback source): its page opens, once
      const id = r.query.row;
      delete r.query.row;
      try { history.replaceState(null, '', `#/track/${encodeURIComponent(t.id)}?tab=feedback`); } catch (e) { /* file:// */ }
      if (part.el.row && part.el.row(id)) part.el.openPeek(id);
    }
  }
  /** The top-level page's sheet (issues.js): the whole folder. */
  F.mountAll = (slot) => mount(null, slot);

  // ------------------------------------------------------------------ the row controls' verbs
  const track = () => (VT.route && VT.route.name === 'track' ? VT.route.id : null);
  const noted = async (key, fields) => { const res = await edit(key, fields); if (!res.ok) VT.toast(`Not saved: ${res.reason}`); };
  const toSpec = (id, on) => {
    const r = VT.route;
    const t = on || (r && r.name === 'track' ? r.id : null);
    if (!t) return;
    const part = parts.get(r && r.name === 'track' ? r.id : ALL);
    if (part) part.el.closePeek();
    if (r && r.name === 'track' && r.id === t) {
      r.query = { tab: 'spec', item: id };
      try { history.replaceState(null, '', `#/track/${encodeURIComponent(r.id)}?tab=spec&item=${encodeURIComponent(id)}`); } catch (e) { /* file:// */ }
      VT.render();
      return;
    }
    location.hash = `#/track/${encodeURIComponent(t)}?tab=spec&item=${encodeURIComponent(id)}`;
  };
  Object.assign(VT.actions, {
    fbwithdraw(el, ev, sheet) { if (canEdit()) { if (sheet) sheet.closePeek(); return noted(el.dataset.key, { withdrawn: true }); } return false; },
    /** A withdrawn row, back on the list (the note's `withdrawn` goes). */
    fbrestore(el) { return canEdit() ? act(() => store.edit(null, el.dataset.id, { withdrawn: false })) : false; },
    fbunbecame(el) { return canEdit() ? noted(el.dataset.key, { became: null }) : false; },
    /** A mark's id: that row's panel, or that spec item on the Spec tab. */
    fbjump(el, ev, sheet) {
      if (el.dataset.kind === 'spec') { toSpec(el.dataset.id); return false; }
      if (sheet) sheet.openPeek(el.dataset.id);
      return false;
    },
    /** A new spec item from this row (act/spec, PEP 0019 G-4): the row is its source, and it became the item. */
    fbnewspec(el) {
      const r = findRow(el.dataset.key);
      const d = E.spec;
      if (!r || !d || !d.statement.trim() || !canEdit()) { VT.toast('Say the requirement first.'); return false; }
      E.spec = null;
      return act(() => store.spec({ track: r.tracks[0] || r.track, action: 'add', verb: d.verb, statement: d.statement, verify: d.verify, from_feedback: r.id })).then((body) => { if (body) VT.toast(`Spec item ${body.item} added`); });
    },
    /** Links the picked spec item (act/feedback `became`, PEP 0019 §3.4); vt serve refuses an id this bundle lacks. */
    fbbecamesave(el) {
      const id = E.pickValue;
      if (!id) { VT.toast('Pick a spec item first.'); return false; }
      if (!canEdit()) return false;
      E.pickValue = '';
      return noted(el.dataset.key, { became: id });
    },
    /** A row's Became: the Spec tab, on that item. */
    fbbecame(el) { toSpec(el.dataset.id, el.dataset.track); return false; },
  });
  // what is picked in the page's selects lives here, not in the <select>: a redraw of the peek must not lose it
  document.addEventListener('input', (ev) => {
    const t = ev.target;
    if (t && t.matches && t.matches('[data-fb="spec-statement"]') && E.spec) E.spec.statement = t.value;
  });
  document.addEventListener('change', (ev) => {
    const t = ev.target;
    if (!t || !t.matches) return;
    if (t.matches('[data-fb="spec-verb"]') && E.spec) E.spec.verb = t.value;
    else if (t.matches('[data-fb="spec-verify"]') && E.spec) E.spec.verify = t.value;
    else if (t.matches('[data-fb="became"]')) E.pickValue = t.value;
  });

  // ------------------------------------------------------------------ the tab (track.js's slot)
  /** What the sheet does not say, quiet and under it: the repeat rate (its objective is zero), and the plain files behind it. */
  function foot(t, doc, part) {
    const rate = ((doc && doc.issues && doc.issues.repeat_rate) || {})[t.id];
    const held = fileOf(t);
    const pct = rate && rate.pct != null ? `<span class="fb-rate" data-testid="vt-fb-rate" title="Of ${rate.rows} rows said, ${rate.repeats} say something already said${rate.last_30d && rate.last_30d.pct != null ? `; last 30 days ${rate.last_30d.pct} %` : ''}. The objective is zero.">Repeat rate ${esc(rate.pct)} %</span>` : '';
    const file = (word, path, id) => (path ? `<span class="fb-raw" data-testid="${id}">${word} <button type="button" class="fb-path" data-act="copy" data-text="${esc(path)}" data-what="the path" title="Copy ${esc(path)}" data-testid="${id}-copy">${esc(path.split('/').slice(-2).join('/'))}</button></span>` : '');
    const bits = [pct, file('Views', held && held.path, 'vt-fb-base')].filter(Boolean);
    const rows = rowsOf(doc, t.id).filter((r) => (r.problems || []).length);
    const bad = rows.length ? `<div class="fb-problems" role="status" data-testid="vt-fb-problems"><b>A note needs a look.</b> Nothing was lost: each stays as you left it.<ul>${rows.map((r) => `<li data-testid="vt-fb-problem">${esc(r.title)}: ${esc(r.problems.join('; '))}</li>`).join('')}</ul></div>` : '';
    const viewsBad = part && part.problem ? `<div class="fb-problems" role="status" data-testid="vt-fb-base-problem"><b>The views file needs a look.</b> The sheet stays as it was: ${esc(part.problem)}</div>` : '';
    return { top: bad + viewsBad, bottom: bits.length ? `<div class="fb-foot" data-testid="vt-fb-foot">${bits.join('<span aria-hidden="true">·</span>')}</div>` : '' };
  }
  VT.trackTabs = VT.trackTabs || [];
  VT.trackTabs.push({
    id: 'feedback',
    label: 'Feedback',
    // WHY every track (Zach: "each track should have a tab"): an empty one is where the first row is written
    when: () => true,
    note: (t) => { const n = openNegatives(rowsOf(VT.doc, t.id)); return n ? String(n) : null; },
    render: (t) => {
      load();
      if (kit.failed) return `<div class="fb" data-testid="vt-feedback"><p class="pg-note" data-testid="vt-fb-kit-error">The sheet could not load (${esc(kit.failed)}).</p></div>`;
      const { top, bottom } = foot(t, VT.doc, parts.get(t.id));
      return `<div class="fb" data-testid="vt-feedback">${top}${VT.keep ? VT.keep.slot(`fb:${t.id}`, { mode: 'host', cls: 'fb-slot', testid: 'vt-fb-slot' }) : ''}${bottom}</div>`;
    },
    after: (main, t) => { const at = t || (VT.doc && (VT.doc.tracks || []).find((x) => x.id === track())); if (at) mount(at, `fb:${at.id}`); },
  });
})(typeof window !== 'undefined' ? window : globalThis);
