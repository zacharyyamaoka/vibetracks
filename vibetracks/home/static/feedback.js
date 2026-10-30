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
   `issues`, a change goes out as a verb, whichever files lie behind them. WHY: Zach is leaning toward one .md file per row, and that
   swap must touch neither feedback.base nor the views.

   A row opens as a page (data-ui's side peek, CONTRACT §38): the short properties, Observed and Desired under their headings, written
   in right there, and at its foot this tab's own controls (peekExtra): what it became, repeats and conflicts, where it came from,
   where it belongs, withdraw. DISPLAY ONLY for every state: the words are vt state's; text is rendered exactly as typed. */
(function (root) {
  'use strict';
  const VT = (root.VT = root.VT || {});
  const F = (VT.feedback = VT.feedback || {});
  const PROOF = { unguarded: 'unguarded', red: 'red', green: 'watching', closed: 'closed', regressed: 'regressed' };
  const WORK = { ready: 'ready', claimed: 'claimed', in_progress: 'in progress', in_review: 'in review', done: 'done' };
  const MEDIA = ['observed_media', 'desired_media'];
  const names = (list) => (list || []).map((m) => m.name);
  /** A link the page may open: the schemes a record's link may hold, never anything a browser would run. */
  const safeUrl = (url) => (typeof url === 'string' && /^(https?|obsidian):\/\//i.test(url) ? url : null);

  /** One table row from one state.json issue (pure; also runs under node for tests/test_feedback.py). */
  function rowOf(x) {
    const folder = typeof x.folder === 'string' ? x.folder.split('/').filter(Boolean).pop() : null;
    const person = x.filed_as === 'person';
    return {
      key: `${x.track}/${x.id}`, id: x.id, track: x.track,
      polarity: x.polarity === 'positive' ? 'positive' : 'negative',
      // a producer's line with no observed says what it saw in its title (vt-issue/1: "as a person would say it")
      observed: typeof x.observed === 'string' ? x.observed : person ? '' : x.title,
      observedIsTitle: typeof x.observed !== 'string' && !person,
      desired: typeof x.desired === 'string' ? x.desired : '',
      status: `${PROOF[x.proof.state] || x.proof.state} · ${WORK[x.work.state] || x.work.state}`,
      proof: x.proof.state, work: x.work.state, why: `${x.proof.why}; ${x.work.why}`,
      source: person ? (x.filed_by ? x.filed_by.name : 'a person') : x.filed_as === 'core' ? 'vt state' : (folder || x.source || 'a producer'),
      sourceDetail: person ? (x.filed_by && x.filed_by.agent ? 'filed by an agent' : 'filed by a person') : [x.kind, x.source].filter(Boolean).join(' · '),
      kind: x.kind, person, reported: x.reported, edited: x.edited || null,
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
    };
  }
  /** This track's rows, newest first (by when each was filed; an edit never moves a row). */
  function rowsOf(doc, track) {
    const items = ((doc && doc.issues) || {}).items || [];
    return items.filter((x) => x.track === track).map(rowOf)
      .sort((a, b) => (Date.parse(b.reported) - Date.parse(a.reported)) || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
  }
  /** The tab's muted count: the open negatives (not closed on main). */
  const openNegatives = (rows) => rows.filter((r) => r.polarity === 'negative' && r.open).length;
  F.rowsOf = rowsOf;
  F.openNegatives = openNegatives;

  // ------------------------------------------------------------------ the dataset (PEP 0013's seam; pure, tests/test_feedback.py runs it under node)
  const POLARITY = { positive: '+', negative: '−' };
  const withdrawn = (track, doc) => (((doc || (typeof VT !== 'undefined' && VT.doc)) || {}).issues || {}).withdrawn?.filter((x) => x.track === track) || [];
  const box = (words, list, ref) => ({ value: words || '', attachments: (list || []).map((m) => ({ name: m.name, kind: m.kind, ref: m.ref || null, url: m.ref ? ref(m.ref) : null, missing: !m.ref })) });
  const firstLine = (s) => String(s || '').split('\n').find((x) => x.trim()) || '';
  const markWords = (r) => [
    ...(r.repeats ? [`said ${r.repeats.count} times`] : []), ...(r.repeatOf ? [`repeat of ${r.repeatOf}`] : []),
    ...(r.conflicts || []).map((c) => `conflicts with ${c.id}`), ...(r.suggest && (r.suggest.repeat_of || r.suggest.conflicts) ? ['maybe'] : []),
  ];
  const WORD = { pass: 'pass', fail: 'fail', unverified: 'unverified', measured: 'measured', deferred: 'future' };
  /** vt-dataui-feedback/1: one row per feedback row, {type, track, ...}, so the same shape can later hold spec, iterations and
   *  references. The tab hands this and the .base file to data-ui and nothing else. */
  function dataset(doc, track, { rows = null, ref = (x) => x, items = null, ago = (t) => String(t || '').slice(0, 10) } = {}) {
    const list = rows || rowsOf(doc, track);
    const specItems = items || (typeof VT !== 'undefined' && VT.B && VT.B.track ? ((VT.B.track(track).data || {}).spec_items || []) : []);
    const labels = Object.fromEntries(specItems.map((x) => [x.id, `${x.id} · ${x.statement}`]));
    const live = list.map((r) => ({
      id: r.key, type: 'feedback', track: r.track, row: r.id,
      title: firstLine(r.observed) || firstLine(r.desired) || r.id,
      polarity: POLARITY[r.polarity], observed: box(r.observed, r.observed_media, ref), desired: box(r.desired, r.desired_media, ref),
      became: r.became ? { value: r.became, text: `${r.became} · ${r.saving ? 'saving' : r.becameMissing ? 'missing' : (WORD[r.becameResult] || 'unverified')}` } : null,
      status: { value: r.status, note: r.why }, marks: markWords(r), source: r.source,
      filed: { value: r.reported, text: ago(r.reported) }, open: !!r.open, repeated: !!(r.repeats || r.repeatOf), withdrawn: false,
      _readOnly: !!r.saving,
    }));
    const gone = withdrawn(track, doc).map((x) => ({
      id: `${track}/${x.id}`, type: 'feedback', track, row: x.id, title: firstLine(x.observed) || firstLine(x.desired) || x.id,
      polarity: POLARITY[x.polarity === 'positive' ? 'positive' : 'negative'], observed: box(x.observed, [], ref), desired: box(x.desired, [], ref),
      became: null, status: { value: x.moved_to ? `moved to ${x.moved_to}` : 'withdrawn' }, marks: [], source: null, filed: x.reported ? { value: x.reported, text: String(x.reported).slice(0, 10) } : null,
      open: false, repeated: false, withdrawn: true, _readOnly: true,
    }));
    return {
      id: 'vt-feedback',
      title: 'Feedback',
      titleProperty: 'title',
      properties: {
        polarity: { type: 'text', displayName: '±', display: 'badge', cycle: true, constraints: { enum: ['−', '+'] }, colors: { '−': 8, '+': 3 } },
        status: { type: 'text', displayName: 'Status', readOnly: true },
        marks: { type: 'list', displayName: 'Marks', readOnly: true },
        became: Object.assign({ type: 'text', displayName: 'Became', addRow: false }, specItems.length ? { labels } : { readOnly: true }),
        source: { type: 'text', displayName: 'Source', readOnly: true },
        filed: { type: 'date', displayName: 'Filed', readOnly: true },
        observed: { type: 'text', displayName: 'Observed', display: 'media' },
        desired: { type: 'text', displayName: 'Desired', display: 'media' },
        title: { type: 'text', displayName: 'Title', hidden: true, readOnly: true },
        type: { type: 'text', displayName: 'Type', hidden: true, readOnly: true },
        track: { type: 'text', displayName: 'Track', hidden: true, readOnly: true },
        row: { type: 'text', displayName: 'Row', hidden: true, readOnly: true },
        open: { type: 'boolean', displayName: 'Open', hidden: true, readOnly: true },
        repeated: { type: 'boolean', displayName: 'Repeated', hidden: true, readOnly: true },
        withdrawn: { type: 'boolean', displayName: 'Withdrawn', hidden: true, readOnly: true },
      },
      rows: live.concat(gone),
    };
  }
  F.dataset = dataset;
  if (typeof module !== 'undefined' && module.exports) module.exports = { rowsOf, openNegatives, dataset, PROOF, WORK };
  if (typeof document === 'undefined') return;


  // ================================================================== the tab (a browser only)
  const esc = VT.esc;
  const KIT = () => window.VT_KIT_BASE || new URL('vendor/data-ui/', document.baseURI).href;
  const BASE = () => window.VT_FEEDBACK_BASE || new URL('static/feedback.base', document.baseURI).href;
  const E = (F.state = { pending: new Map(), rev: 0, markPick: {}, spec: null, pickValue: '' });
  const PENDING_MS = 120000;   // after this the bundle is the truth again, whatever it says
  F.reset = () => { E.pending.clear(); E.rev += 1; E.markPick = {}; E.spec = null; E.pickValue = ''; for (const part of parts.values()) if (part.el.parentNode) part.el.parentNode.removeChild(part.el); parts.clear(); };
  const canEdit = () => !!(VT.B && VT.B.can && VT.B.can('edit'));

  // ------------------------------------------------------------------ the store: every read and write of a row goes through here
  /* WHY one object: what lies behind the rows is its business. The page asks for verbs; a different store (one note per row) is this
     object and nothing else. Each resolves {ok, status, body}. */
  const store = (F.store = {
    edit: (track, id, fields) => VT.B.act('feedback', Object.assign({ track, id }, fields)),
    add: (track, fields) => VT.B.act('feedback', Object.assign({ track }, fields)),
    attach: (track, file) => VT.B.attach(track, file),
    relation: (body) => VT.B.act('relation', body),
    spec: (body) => VT.B.act('spec', body),
    views: (track, text) => VT.B.act('base', { track, name: 'feedback', text }),
  });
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

  /** The bundle's rows with this viewer's sent writes over them, until the bundle carries each one. */
  function shown(track) {
    const rows = rowsOf(VT.doc, track);
    const now = Date.now();
    const byKey = new Map(rows.map((r) => [r.key, r]));
    for (const [key, p] of [...E.pending]) {
      const row = byKey.get(key);
      const landed = row && Object.keys(p.fields).every((k) => (k === 'withdrawn' ? false
        : MEDIA.includes(k) ? names(row[k]).join() === p.fields[k].join() : row[k] === p.fields[k]));
      const gone = p.fields.withdrawn === true && !row && !p.isNew;
      if (landed || gone || now - p.at > PENDING_MS) { E.pending.delete(key); E.rev += 1; }
    }
    const out = rows.map((r) => {
      const p = E.pending.get(r.key);
      return p ? Object.assign({}, r, p.fields, p.show, { saving: true }) : r;
    }).filter((r) => !(r.saving && r.withdrawn === true));
    for (const [key, p] of E.pending) {
      if (p.isNew && p.track === track && !byKey.has(key)) {
        out.unshift(Object.assign({ key, id: p.id, track, person: true, kind: 'feedback', source: 'you', sourceDetail: 'filed by you',
          status: 'saving…', why: 'sent; vt state shows its states with the next bundle', reported: new Date(p.at).toISOString(), open: true, saving: true, conflicts: [] }, p.fields, p.show));
      }
    }
    return out;
  }
  const findRow = (key) => shown(key.split('/')[0]).find((r) => r.key === key) || null;
  const pend = (key, entry) => { E.pending.set(key, entry); E.rev += 1; };

  /** One edit of one row: refused rows say why (the hook hands that to the cell); a good one shows at once, until the bundle has it. */
  async function edit(key, fields, show = {}) {
    const r = findRow(key);
    if (!r) return { ok: false, reason: 'This row is gone.' };
    const answer = await call(() => store.edit(r.track, r.id, fields));
    if (!answer.ok) return { ok: false, reason: failed(answer) };
    const prev = E.pending.get(key);
    pend(key, { at: Date.now(), track: r.track, id: r.id, isNew: !!(prev && prev.isNew), fields: Object.assign({}, prev ? prev.fields : {}, fields), show: Object.assign({}, prev ? prev.show : {}, show) });
    feed(r.track);
    if (VT.refresh) VT.refresh();
    return { ok: true };
  }
  const polarityOf = (cell) => (cellWords(cell) === '+' ? 'positive' : 'negative');
  const cellWords = (cell) => (cell && typeof cell === 'object' && 'value' in cell ? cell.value : cell);
  /** A media cell back as the two fields a row has: its words, and (when they changed) the names of its files. */
  function boxFields(box, cell, row, fields, show) {
    fields[box] = cellWords(cell) || '';
    const list = (cell && cell.attachments) || [];
    if (row && names(row[`${box}_media`]).join() !== names(list).join()) {
      fields[`${box}_media`] = names(list);
      show[`${box}_media`] = list.map((a) => ({ name: a.name, kind: a.kind, ref: a.ref }));
    }
  }
  /** data-ui's hook: a cell's change, as the row's fields. */
  function acceptEdit({ id, set }) {
    const r = findRow(id);
    const fields = {}, show = {};
    for (const [p, cell] of Object.entries(set)) {
      if (p === 'polarity') fields.polarity = polarityOf(cell);
      else if (p === 'observed' || p === 'desired') boxFields(p, cell, r, fields, show);
      else if (p === 'became') { fields.became = cellWords(cell) || null; if (fields.became) { show.becameResult = null; show.becameMissing = false; } }
      else return { ok: false, reason: `${p} is computed.` };
    }
    return edit(id, fields, show);
  }
  /** data-ui's hook: the add row. */
  async function acceptAdd(t, { set }) {
    const fields = { polarity: polarityOf(set.polarity) }, show = {};
    for (const box of ['observed', 'desired']) {
      fields[box] = cellWords(set[box]) || '';
      const list = (set[box] && set[box].attachments) || [];
      if (list.length) { fields[`${box}_media`] = names(list); show[`${box}_media`] = list.map((a) => ({ name: a.name, kind: a.kind, ref: a.ref })); }
    }
    const answer = await call(() => store.add(t, fields));
    if (!answer.ok) return { ok: false, reason: failed(answer) };
    const id = (answer.body && answer.body.issue) || `pending-${Date.now()}`;
    pend(`${t}/${id}`, { at: Date.now(), track: t, id, isNew: true, fields, show });
    feed(t);
    if (VT.refresh) VT.refresh();
    return { ok: true, id: `${t}/${id}` };
  }
  /** data-ui's hook: a file a media cell took. data-ui keeps no bytes; the store answers with what the row will name. */
  async function acceptFile(t, { file }) {
    const answer = await call(() => store.attach(t, file));
    if (!answer.ok) return { ok: false, reason: failed(answer) };
    const a = answer.body;
    return { ok: true, attachment: { name: a.name, kind: a.kind, ref: a.ref, url: VT.B.ref(a.ref) } };
  }

  // ------------------------------------------------------------------ the row's own controls, at the foot of its page
  const RESULT = { pass: 'pass', fail: 'fail', unverified: 'unverified', measured: 'measured', deferred: 'future' };
  /** The spec items a row can become: the track file's (vt state's), active first. */
  const itemsOf = (track) => {
    const d = VT.B && VT.B.track ? VT.B.track(track).data : null;
    return ((d && d.spec_items) || []).slice().sort((a, b) => (a.status === 'deferred') - (b.status === 'deferred'));
  };
  const VERIFY = ['test', 'kpi', 'analysis', 'inspection', 'demonstration'];
  const shortDate = (iso) => (typeof iso === 'string' ? iso.slice(0, 10) : '');
  const jump = (id, kind, words) => `<button type="button" class="fb-jump" data-act="fbjump" data-id="${esc(id)}" data-kind="${esc(kind)}" title="${esc(words || id)}">${esc(id)}</button>`;
  const textOf = (rows, id) => { const r = rows.find((x) => x.id === id); return r ? (r.observed || r.desired) : ''; };
  /** What vt state says of a row: said N times, a repeat of the anchor, in conflict; and its suggestions, as maybes. */
  function marks(r, rows, editable) {
    const out = [];
    if (r.repeats) out.push(`<span class="fb-mark" data-testid="vt-fb-repeats" title="Said on ${esc(r.repeats.dates.map(shortDate).join(', '))}">said ${r.repeats.count} times</span>`);
    if (r.repeatOf) out.push(`<span class="fb-mark" data-testid="vt-fb-repeat-of">repeat of ${jump(r.repeatOf, 'feedback', textOf(rows, r.repeatOf))}</span>`);
    for (const c of r.conflicts || []) out.push(`<span class="fb-mark conflict" data-testid="vt-fb-conflict" title="${esc(c.why || c.text || '')}">conflicts with ${jump(c.id, c.kind, c.text)}</span>`);
    const maybe = (c, kind, word) => `<span class="fb-maybe" data-testid="vt-fb-suggest" data-kind="${kind}" title="${esc(`Computed from the words, ${Math.round(c.score * 100)} % alike. Not a fact: yes marks it, no dismisses it for good.`)}">maybe ${word} ${jump(c.id, c.kind || 'feedback', c.text)}`
      + (editable ? ` <button type="button" class="fb-yes" data-act="fbmark" data-kind="${kind}" data-a="${esc(r.id)}" data-b="${esc(c.id)}" data-testid="vt-fb-suggest-yes" aria-label="Yes, ${word} ${esc(c.id)}">yes</button>`
        + `<button type="button" class="fb-yes" data-act="fbmark" data-kind="${kind}" data-a="${esc(r.id)}" data-b="${esc(c.id)}" data-clear="1" data-testid="vt-fb-suggest-no" aria-label="No, not ${word} ${esc(c.id)}">no</button>` : '') + '</span>';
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
      return `<p class="fb-line"><button type="button" class="fb-became" data-act="fbbecame" data-id="${esc(r.became)}" data-testid="vt-fb-became" data-result="${esc(word)}" title="${esc(why)} · open it on the Spec tab"><span class="fb-bid">${esc(r.became)}</span> <span class="fb-res ${esc(word)}">${esc(word)}</span></button>`
        + (editable ? ` <button type="button" class="btn ghost small" data-act="fbunbecame" data-key="${esc(r.key)}" data-testid="vt-fb-unbecame">Did not become ${esc(r.became)}</button>` : '') + '</p>';
    }
    if (!editable) return '';
    if (!E.spec || E.spec.key !== r.key) E.spec = { key: r.key, statement: r.desired || r.observed || '', verb: r.polarity === 'positive' ? 'should' : 'shall', verify: 'test' };
    const d = E.spec;
    const items = itemsOf(r.track);
    const link = items.length ? `<label class="fb-pick-l"><span class="faint">Became</span><select class="fb-pick" data-fb="became" data-testid="vt-fb-became-select"><option value="">Pick a spec item…</option>${items.map((x) => `<option value="${esc(x.id)}"${E.pickValue === x.id ? ' selected' : ''}>${esc(x.id)} · ${esc(x.statement)}</option>`).join('')}</select></label><span class="fb-pick-go"><button type="button" class="btn small" data-act="fbbecamesave" data-key="${esc(r.key)}" data-testid="vt-fb-became-save">Link</button></span>` : '';
    return `${link}<div class="fb-new" data-testid="vt-fb-newspec"><span class="faint">${link ? 'Or a new spec item from this row:' : 'A new spec item from this row:'}</span>`
      + `<textarea class="fb-in" data-fb="spec-statement" data-testid="vt-fb-newspec-statement" rows="2" aria-label="The requirement" placeholder="The … shall …">${esc(d.statement)}</textarea>`
      + `<span class="fb-pick-go"><select class="fb-pick fb-small" data-fb="spec-verb" data-testid="vt-fb-newspec-verb" aria-label="Importance">${['shall', 'should'].map((v) => `<option${d.verb === v ? ' selected' : ''}>${v}</option>`).join('')}</select>`
      + `<select class="fb-pick fb-small" data-fb="spec-verify" data-testid="vt-fb-newspec-verify" aria-label="Verified by">${VERIFY.map((v) => `<option${d.verify === v ? ' selected' : ''}>${v}</option>`).join('')}</select>`
      + `<button type="button" class="btn small" data-act="fbnewspec" data-key="${esc(r.key)}" data-testid="vt-fb-newspec-save">Add spec item</button></span></div>`;
  }
  /** Mark a row by hand: a repeat of an earlier one, a conflict, where it came from, and (a person's row) another track. */
  function markHtml(r, rows) {
    const earlier = rows.filter((x) => x.id !== r.id && !x.saving);
    const spec = itemsOf(r.track);
    const option = (id, words, kind) => `<option value="${esc(id)}"${E.markPick[kind] === id ? ' selected' : ''}>${esc(id)} · ${esc(words)}</option>`;
    const repeat = `<label class="fb-pick-l"><span class="faint">Says the same as</span><select class="fb-pick" data-fb="mark-repeat" data-testid="vt-fb-mark-repeat"><option value="">Pick a row…</option>${earlier.map((x) => option(x.id, x.observed || x.desired, 'repeat')).join('')}</select></label>`
      + '<span class="fb-pick-go"><button type="button" class="btn small" data-act="fbmarksave" data-kind="repeat" data-testid="vt-fb-mark-repeat-save">Mark repeat</button></span>';
    const conflict = `<label class="fb-pick-l"><span class="faint">Conflicts with</span><select class="fb-pick" data-fb="mark-conflict" data-testid="vt-fb-mark-conflict"><option value="">Pick a row or a spec item…</option>${earlier.map((x) => option(x.id, x.observed || x.desired, 'conflict')).join('')}${spec.map((x) => option(x.id, x.statement, 'conflict')).join('')}</select></label>`
      + '<span class="fb-pick-go"><button type="button" class="btn small" data-act="fbmarksave" data-kind="conflict" data-testid="vt-fb-mark-conflict-save">Mark conflict</button></span>';
    const clear = [...(r.repeatOf ? [['repeat', r.repeatOf]] : []), ...(r.conflicts || []).map((c) => ['conflict', c.id])].map(([kind, id]) =>
      `<button type="button" class="btn ghost small" data-act="fbmark" data-kind="${kind}" data-a="${esc(r.id)}" data-b="${esc(id)}" data-clear="1" data-testid="vt-fb-mark-clear">Not a ${kind} of ${esc(id)}</button>`).join('');
    const link = E.markPick.link === undefined ? (r.link ? r.link.ref || r.link.url || '' : '') : E.markPick.link;
    const came = `<label class="fb-pick-l"><span class="faint">Came from</span><input class="fb-pick" data-fb="mark-link" data-testid="vt-fb-link-input" value="${esc(link)}" placeholder="A URL or a [[note#^block]]"></label>`
      + `<span class="fb-pick-go"><button type="button" class="btn small" data-act="fblink" data-key="${esc(r.key)}" data-testid="vt-fb-link-save">Save link</button></span>`;
    const tracks = (VT.doc && VT.doc.tracks || []).filter((t) => t.id !== r.track);
    const move = r.person && tracks.length ? `<label class="fb-pick-l"><span class="faint">Belongs on</span><select class="fb-pick" data-fb="mark-move" data-testid="vt-fb-move"><option value="">Pick a track…</option>${tracks.map((t) => `<option value="${esc(t.id)}"${E.markPick.move === t.id ? ' selected' : ''}>${esc(t.title || t.id)}</option>`).join('')}</select></label>`
      + `<span class="fb-pick-go"><button type="button" class="btn small" data-act="fbmove" data-key="${esc(r.key)}" data-testid="vt-fb-move-save">Move</button></span>` : '';
    return `<div class="fb-picker" data-testid="vt-fb-marker" data-a="${esc(r.id)}">${repeat}${conflict}${move}${came}${clear}</div>`;
  }
  /** Where a row came from: the person or agent, the producer, and a link to the very point in a transcript. */
  function sourceHtml(r) {
    const link = r.link;
    if (!link) return '';
    const url = VT.B.can('open_links') ? safeUrl(link.url) : null;
    const word = link.kind === 'transcript' ? 'transcript' : link.kind === 'url' ? 'link' : 'note';
    const title = [link.ref, link.join ? `on this track by ${link.join}` : ''].filter(Boolean).join(' · ') || word;
    const open = url ? `<a class="fb-link" href="${esc(url)}" data-testid="vt-fb-link" title="${esc(title)}">${word}</a>`
      : `<span class="fb-link off" data-testid="vt-fb-link" title="${esc(title)}">${word}</span>`;
    return `<p class="fb-line">From ${esc(r.source)} · ${open}</p>`;
  }
  /** The foot of a row's page: data-ui's peekExtra hook. */
  function rowPage(track, row) {
    const editable = canEdit();
    if (row.withdrawn === true) {
      const gone = withdrawn(track, VT.doc).find((x) => `${track}/${x.id}` === row.id);
      if (!gone || !editable) return '';
      return `<div class="fb-page" data-testid="vt-fb-page">${gone.moved_to ? `<p class="faint">Moved to ${esc(gone.moved_to)}</p>` : `<button type="button" class="btn small" data-act="fbrestore" data-id="${esc(gone.id)}" data-track="${esc(track)}" data-testid="vt-fb-restore">Put back</button>`}</div>`;
    }
    const rows = shown(track);
    const r = rows.find((x) => x.key === row.id);
    if (!r) return '';
    const live = editable && !r.saving;
    return `<div class="fb-page" data-testid="vt-fb-page"><h3>Became</h3>${becameHtml(r, live)}${marks(r, rows, live) ? `<h3>Marks</h3>${marks(r, rows, live)}` : ''}${sourceHtml(r)}${live ? `<h3>Mark it</h3>${markHtml(r, rows)}` : ''}`
      + (live && r.person ? `<p class="fb-line fb-gone"><button type="button" class="btn ghost small" data-act="fbwithdraw" data-key="${esc(r.key)}" data-testid="vt-fb-withdraw" aria-label="Withdraw this feedback">Withdraw</button></p>` : '') + '</div>';
  }

  // ------------------------------------------------------------------ the sheet: one <data-views> per track, kept (VT.keep)
  const kit = { promise: null, core: null, text: null, failed: null, ready: false };
  function load() {
    if (kit.promise) return kit.promise;
    if (!document.querySelector('link[data-dui-css]')) {
      const link = document.createElement('link');
      link.rel = 'stylesheet'; link.href = `${KIT()}data-ui.css`; link.dataset.duiCss = '';
      document.head.appendChild(link);
    }
    kit.promise = Promise.all([
      import(/* @vite-ignore */ `${KIT()}data-ui.js`),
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
  /** The file the space holds, as the bundle carries it; the shipped one on a page with none (an export, a first tick). */
  const fileOf = (t) => (((VT.doc && VT.doc.views) || {})[t.space] || {}).feedback || null;
  const parts = new Map();
  F.element = (track) => (parts.get(track) || {}).el || null;
  /** A hand edit that does not parse: the sheet stays as it was, and the tab says where. */
  function parseFile(part, text) {
    try { part.problem = null; return kit.core.parseBase(text); } catch (err) { part.problem = err && err.message ? err.message : String(err); return null; }
  }
  function feed(track) {
    const part = parts.get(track);
    if (!part) return;
    const data = dataset(VT.doc, track, { rows: shown(track), ref: VT.B.ref, ago: VT.ago });
    const stamp = JSON.stringify(data);
    if (stamp === part.stamp) return;
    part.stamp = stamp;
    part.el.data = data;
    part.el.refreshPeek();
  }
  function make(t, text) {
    const el = document.createElement('data-views');
    const live = canEdit();
    el.id = `vt-feedback-views-${t.id}`;
    el.className = 'vt-feedback-views';
    el.dataset.testid = 'vt-fb-views';
    // no-url: the page's hash is Vibe Tracks' router
    el.setAttribute('no-url', '');
    el.setAttribute('frame', 'flush');
    el.setAttribute('view-counts', '');
    // the count is on the view's own tab; the sheet opens with one line less
    el.setAttribute('status', 'off');
    el.setAttribute(live ? 'editable' : 'persist', live ? '' : 'local');
    if (live) {
      el.acceptEdit = acceptEdit;
      el.acceptAdd = (ask) => acceptAdd(t.id, ask);
      el.acceptFile = (ask) => acceptFile(t.id, ask);
      // every change of the sheet goes into the space's file; a share's viewer keeps theirs in this browser
      el.persistView = async ({ text: next }) => {
        const answer = await call(() => store.views(t.id, next));
        if (!answer.ok) VT.toast(`Views not saved: ${failed(answer)}`);
        return answer.ok ? { ok: true } : { ok: false, reason: failed(answer) };
      };
    }
    el.peekExtra = (row) => rowPage(t.id, row);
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
      if (fn) Promise.resolve(fn(b, ev)).then(() => el.refreshPeek());
    });
    el.baseText = text;
    el.base = parseFile({}, text) || kit.core.parseBase(kit.text);
    return { el, file: text, stamp: null, problem: null };
  }
  /** After a render: the sheet into its kept host, the rows fed, a changed file taken in. */
  function mount(t, tries = 0) {
    if (!kit.ready || !VT.keep) return;
    const slot = `fb:${t.id}`;
    if (!document.querySelector(`[data-keep-slot="${CSS.escape(slot)}"]`)) {
      if (tries < 30 && VT.route && VT.route.name === 'track') requestAnimationFrame(() => mount(t, tries + 1));
      return;
    }
    const held = fileOf(t);
    const text = held ? held.text : kit.text;
    let part = parts.get(t.id);
    if (!part) { part = make(t, text); parts.set(t.id, part); } else if (text !== part.file) {
      // the file changed by a hand or an agent: the sheet follows; our own write comes back equal to baseText and changes nothing
      const was = part.problem;
      const doc = parseFile(part, text);
      if (doc && text !== part.el.baseText) { part.el.baseText = text; part.el.base = doc; }
      if (part.problem !== was) requestAnimationFrame(() => VT.render());
    }
    part.file = text;
    feed(t.id);
    const host = VT.keep.mount(slot, part.el, { mode: 'slot' });
    host.dataset.testid = 'vt-fb-host';
    const r = VT.route;
    if (r && r.query && r.query.row) {
      // a link may name a row (?row=<id>, a spec item's feedback source): its page opens, once
      const key = `${t.id}/${r.query.row}`;
      delete r.query.row;
      try { history.replaceState(null, '', `#/track/${encodeURIComponent(t.id)}?tab=feedback`); } catch (e) { /* file:// */ }
      if (part.el.row && part.el.row(key)) part.el.openPeek(key);
    }
  }

  // ------------------------------------------------------------------ the row controls' verbs
  const track = () => (VT.route && VT.route.name === 'track' ? VT.route.id : null);
  function mark(kind, a, b, clear) {
    const t = track();
    if (!t || !canEdit()) return undefined;
    return act(() => store.relation(Object.assign({ track: t, kind, a, b }, clear ? { clear: true } : {})));
  }
  const noted = async (key, fields) => { const res = await edit(key, fields); if (!res.ok) VT.toast(`Not saved: ${res.reason}`); };
  const toSpec = (id) => {
    const r = VT.route;
    if (!r || r.name !== 'track') return;
    const part = parts.get(r.id);
    if (part) part.el.closePeek();
    r.query = { tab: 'spec', item: id };
    try { history.replaceState(null, '', `#/track/${encodeURIComponent(r.id)}?tab=spec&item=${encodeURIComponent(id)}`); } catch (e) { /* file:// */ }
    VT.render();
  };
  Object.assign(VT.actions, {
    fbwithdraw(el) { if (canEdit()) { const part = parts.get(track()); if (part) part.el.closePeek(); return noted(el.dataset.key, { withdrawn: true }); } return false; },
    /** A withdrawn row, back on the list (act/feedback withdrawn: false; the records never went). */
    fbrestore(el) { return canEdit() ? act(() => store.edit(el.dataset.track, el.dataset.id, { withdrawn: false })) : false; },
    /** Marks two as a repeat or a conflict, or (data-clear) says they are not: confirms or dismisses a suggestion. */
    fbmark(el) { return mark(el.dataset.kind, el.dataset.a, el.dataset.b, el.dataset.clear === '1'); },
    fbmarksave(el) {
      const box = el.closest('[data-testid="vt-fb-marker"]');
      const kind = el.dataset.kind;
      const pick = E.markPick[kind];
      if (!box || !pick) { VT.toast(`Pick the ${kind === 'repeat' ? 'row it repeats' : 'one it conflicts with'} first.`); return false; }
      E.markPick = {};
      return mark(kind, box.dataset.a, pick, false);
    },
    /** Where a row came from, typed by a person: what `vt feedback edit --link` and the row's link say. */
    fblink(el) {
      const r = findRow(el.dataset.key);
      const link = E.markPick.link || '';
      E.markPick = {};
      return r && canEdit() ? act(() => store.edit(r.track, r.id, { link })) : false;
    },
    fbunbecame(el) { return canEdit() ? noted(el.dataset.key, { became: null }) : false; },
    /** A row that belongs elsewhere (an inbox row): act/feedback to, its words and its date with it. */
    fbmove(el) {
      const r = findRow(el.dataset.key);
      const to = E.markPick.move;
      if (!r || !to || !canEdit()) { VT.toast('Pick a track first.'); return false; }
      E.markPick = {};
      return act(() => store.edit(r.track, r.id, { to }));
    },
    /** A mark's id: that row's page here, or that spec item on the Spec tab. */
    fbjump(el) {
      if (el.dataset.kind === 'spec') { toSpec(el.dataset.id); return false; }
      const t = track(), part = parts.get(t);
      if (part) part.el.openPeek(`${t}/${el.dataset.id}`);
      return false;
    },
    /** A new spec item from this row (act/spec, PEP 0019 G-4): the row is its source, and it became the item. */
    fbnewspec(el) {
      const r = findRow(el.dataset.key);
      const d = E.spec;
      if (!r || !d || !d.statement.trim() || !canEdit()) { VT.toast('Say the requirement first.'); return false; }
      E.spec = null;
      return act(() => store.spec({ track: r.track, action: 'add', verb: d.verb, statement: d.statement, verify: d.verify, from_feedback: r.id })).then((body) => { if (body) VT.toast(`Spec item ${body.item} added`); });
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
    fbbecame(el) { toSpec(el.dataset.id); return false; },
  });
  // what is picked in the page's selects lives here, not in the <select>: a redraw of the peek must not lose it
  document.addEventListener('input', (ev) => {
    const t = ev.target;
    if (!t || !t.matches) return;
    if (t.matches('[data-fb="spec-statement"]') && E.spec) E.spec.statement = t.value;
    else if (t.matches('[data-fb="mark-link"]')) E.markPick.link = t.value;
  });
  document.addEventListener('change', (ev) => {
    const t = ev.target;
    if (!t || !t.matches) return;
    if (t.matches('[data-fb="spec-verb"]') && E.spec) E.spec.verb = t.value;
    else if (t.matches('[data-fb="spec-verify"]') && E.spec) E.spec.verify = t.value;
    else if (t.matches('[data-fb="became"]')) E.pickValue = t.value;
    else if (t.matches('[data-fb^="mark-"]')) E.markPick[t.dataset.fb.slice(5)] = t.value;
  });

  // ------------------------------------------------------------------ the tab (track.js's slot)
  /** What the sheet does not say, quiet and under it: the repeat rate (its objective is zero), and the two plain files behind it. */
  function foot(t, doc, raw, part) {
    const rate = ((doc && doc.issues && doc.issues.repeat_rate) || {})[t.id];
    const held = fileOf(t);
    const pct = rate && rate.pct != null ? `<span class="fb-rate" data-testid="vt-fb-rate" title="Of ${rate.rows} rows said, ${rate.repeats} say something already said${rate.last_30d && rate.last_30d.pct != null ? `; last 30 days ${rate.last_30d.pct} %` : ''}. The objective is zero.">Repeat rate ${esc(rate.pct)} %</span>` : '';
    const file = (word, path, id) => (path ? `<span class="fb-raw" data-testid="${id}">${word} <button type="button" class="fb-path" data-act="copy" data-text="${esc(path)}" data-what="the path" title="Copy ${esc(path)}" data-testid="${id}-copy">${esc(path.split('/').slice(-2).join('/'))}</button></span>` : '');
    const bits = [pct, file('Views', held && held.path, 'vt-fb-base'), file('Rows', raw && raw.path, 'vt-fb-raw')].filter(Boolean);
    const bad = raw && (raw.problems || []).length ? `<div class="fb-problems" role="status" data-testid="vt-fb-problems"><b>The raw file needs a look.</b> Nothing was lost: it stays as you left it, and the rows are the last good ones.<ul>${raw.problems.map((p) => `<li data-testid="vt-fb-problem" data-line="${esc(p.line)}">line ${esc(p.line)}: ${esc(p.what)}</li>`).join('')}</ul></div>` : '';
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
    render: (t, d) => {
      load();
      if (kit.failed) return `<div class="fb" data-testid="vt-feedback"><p class="pg-note" data-testid="vt-fb-kit-error">The sheet could not load (${esc(kit.failed)}).</p></div>`;
      const raw = d && d.file && d.file.raw_files ? d.file.raw_files.feedback : null;
      const { top, bottom } = foot(t, VT.doc, raw, parts.get(t.id));
      return `<div class="fb" data-testid="vt-feedback">${top}${VT.keep ? VT.keep.slot(`fb:${t.id}`, { mode: 'slot', cls: 'fb-slot', testid: 'vt-fb-slot' }) : ''}${bottom}</div>`;
    },
    after: (main, t) => { const at = t || (VT.doc && (VT.doc.tracks || []).find((x) => x.id === track())); if (at) mount(at); },
  });
})(typeof window !== 'undefined' ? window : globalThis);
