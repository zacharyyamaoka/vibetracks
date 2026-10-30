/* Vibe Tracks · a track's Feedback tab (docs/peps/0018, 2026-10-29; 0020, 2026-10-30).

   Zach, 2026-10-29: "Ok I like the word feedback ... Feedback is basically how we kinda iteratively stay on course."
   "lets please add a tab for Feedback. In there is like a table: Positive/Negative, Observed, Desired." "I think it was
   important to state what the desired was. just saying something is bad is not enough. you need to say how it should be
   different..." and "I as a human should be able to edit it as well."

   Every track has the tab (track.js's slot, VT.trackTabs), its muted count the open negatives. One plain table, newest
   first: ± · Observed · Desired · Status (vt state's proof · work words) · Source · Filed. The rows are state.json's
   `issues.items` on this track: a person's own (filed_as person, vt-record/1 feedback records) and every producer's
   (vt-issue/1, vt-bug/1, vt state's stale producers), each with its states as vt state computed them.

   WRITES are one act/feedback each (views/act.py): the Add row (polarity, Observed, Desired; Enter in Desired or the
   button saves), a click on a cell to edit it in place (Enter or leaving the cell saves, Escape cancels; Shift+Enter is a
   new line), the ± of a person's row, and Withdraw (a record, never a hard delete). A sent row or edit shows at once,
   marked "saving" until the next bundle carries it (the push, PEP 0017), in the place it will keep: no page jump.
   WHY a plain <table> and not data-ui's Table: the vendored kit's table has no inline edit (its edits go through the
   record peek), and the kit stays vendored whole and unpatched (PEP 0013).

   PEP 0020. Zach, 2026-10-30: "just two empty multi media boxes I think would be far more general", "very oftena picture
   is worth 100% words", "Yes lets track repeats and conflicts" and "Its just I kinda want to like just jump in there and
   start adding this feedback". So Observed and Desired are two plain boxes: words and any number of images or video,
   pasted, dropped or picked, in any mix, both optional. A file goes to act/attach (stored once in the space) and the row
   names it. A row can be marked a repeat of an earlier row or in conflict with a row or a spec item (act/relation, shown
   on both sides); vt state's suggestions are shown as maybes, never as fact. The raw file's path is one click away: it
   is the same data, and a person can do everything there too. A row found in a transcript links back to that point.

   DISPLAY ONLY for every state: the words are vt state's; text is rendered exactly as typed (wrapped, never clipped). */
(function (root) {
  'use strict';
  const VT = (root.VT = root.VT || {});
  const F = (VT.feedback = VT.feedback || {});
  const PROOF = { unguarded: 'unguarded', red: 'red', green: 'watching', closed: 'closed', regressed: 'regressed' };
  const WORK = { ready: 'ready', claimed: 'claimed', in_progress: 'in progress', in_review: 'in review', done: 'done' };
  const FILTERS = [['all', 'All'], ['negative', 'Negative'], ['positive', 'Positive'], ['open', 'Open']];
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
  const pass = (filter) => (r) => (filter === 'negative' ? r.polarity === 'negative' : filter === 'positive' ? r.polarity === 'positive'
    : filter === 'open' ? r.open : true);
  F.rowsOf = rowsOf;
  F.openNegatives = openNegatives;
  F.filter = (rows, filter) => rows.filter(pass(filter));
  if (typeof module !== 'undefined' && module.exports) module.exports = { rowsOf, openNegatives, filter: F.filter, PROOF, WORK };
  if (typeof document === 'undefined') return;

  // ================================================================== the tab (a browser only)
  const esc = VT.esc;
  /** What this viewer is doing: the cell being edited, what is typed, and the writes not in the bundle yet. */
  const blank = (polarity = 'negative') => ({ polarity, observed: '', desired: '', observed_media: [], desired_media: [] });
  const E = (F.state = { edit: null, add: blank(), pending: new Map(), focus: null, pick: null, pickValue: '', hit: null, mark: null, markPick: {}, spec: null, uploading: 0, fileFor: null });
  const PENDING_MS = 120000;   // after this the bundle is the truth again, whatever it says
  F.reset = () => { E.edit = null; E.add = blank(); E.pending.clear(); E.focus = null; E.pick = null; E.pickValue = ''; E.hit = null; E.mark = null; E.markPick = {}; E.spec = null; E.uploading = 0; E.fileFor = null; };
  const canEdit = () => !!(VT.B && VT.B.can && VT.B.can('edit'));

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
      if (landed || gone || now - p.at > PENDING_MS) E.pending.delete(key);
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

  const pol = (r, editable) => {
    const plus = r.polarity === 'positive';
    const word = plus ? 'Positive' : 'Negative';
    const glyph = `<span aria-hidden="true">${plus ? '+' : '−'}</span>`;
    return editable
      ? `<button type="button" class="fb-pol ${plus ? 'pos' : 'neg'}" data-act="fbpol" data-key="${esc(r.key)}" data-testid="vt-fb-pol" aria-label="${word}: make it ${plus ? 'negative' : 'positive'}" title="${word} · click to make it ${plus ? 'negative' : 'positive'}">${glyph}</button>`
      : `<span class="fb-pol ${plus ? 'pos' : 'neg'}" role="img" aria-label="${word}" title="${word}" data-testid="vt-fb-pol">${glyph}</span>`;
  };
  /** What a box holds, as the media viewer takes it: a thumbnail opens full size; a file a peer's sync has not brought yet
   *  says so, its row intact. */
  function thumbs(list) {
    const here = list.filter((m) => m.ref);
    const away = list.length - here.length;
    return (here.length ? `<div class="fb-media" data-testid="vt-fb-media">${VT.media.thumbs(here.map((m) => ({ kind: m.kind, url: VT.B.ref(m.ref), caption: m.kind === 'video' ? 'Video' : 'Image' })), { size: 84, max: 12, aspect: '4 / 3' })}</div>` : '')
      + (away ? `<small class="faint" data-testid="vt-fb-media-away">${away} attachment${away === 1 ? '' : 's'} not on this machine yet</small>` : '');
  }
  /** A draft's attachments, each with its remove button (a box being written or edited). */
  const draftMedia = (list, where, box) => (list.length ? `<div class="fb-drafts" data-testid="vt-fb-draft-media">${list.map((m) =>
    `<span class="fb-draft" data-kind="${esc(m.kind)}">${m.kind === 'video' ? '<span class="fb-draft-v">video</span>' : `<img src="${esc(VT.B.ref(m.ref))}" alt="" loading="lazy">`}<button type="button" class="fb-unattach" data-act="fbunattach" data-where="${where}" data-box="${box}" data-name="${esc(m.name)}" aria-label="Remove this attachment" title="Remove">×</button></span>`).join('')}</div>` : '');
  /** The Attach button of a box: a click opens the file picker; pasting and dropping work on the whole box. */
  const attachButton = (where, box) => `<button type="button" class="fb-attach" data-act="fbfile" data-where="${where}" data-box="${box}" data-testid="vt-fb-attach" title="Attach an image or a video (or paste, or drop it here)">Attach</button>`;
  /** One box: the words as typed, or the open editor; editable words are buttons, so a keyboard reaches them. */
  function textCell(r, field, editable) {
    const editing = E.edit && E.edit.key === r.key && E.edit.field === field;
    const label = field === 'observed' ? 'Observed' : 'Desired';
    const media = r[`${field}_media`] || [];
    if (editing) {
      return `<td class="fb-c fb-${field} fb-editing" data-label="${label}"><div class="fb-box" data-fb-box="edit" data-box="${field}"><textarea class="fb-in" data-testid="vt-fb-edit" data-fb="edit" rows="2" aria-label="${label}" spellcheck="true">${esc(E.edit.value)}</textarea>${draftMedia(E.edit.media, 'edit', field)}<div class="fb-tools">${attachButton('edit', field)}<small class="faint fb-keys">Enter saves · Shift+Enter new line · Esc cancels</small></div></div></td>`;
    }
    const text = r[field] || '';
    const inner = text ? `<span class="fb-text${field === 'observed' && r.observedIsTitle ? ' fb-title' : ''}">${esc(text)}</span>` : `<span class="faint">${media.length && !editable ? '' : '—'}</span>`;
    const body = editable
      ? `<button type="button" class="fb-txt" data-act="fbedit" data-key="${esc(r.key)}" data-field="${field}" data-testid="vt-fb-cell-${field}" aria-label="Edit ${label.toLowerCase()}">${inner}</button>`
      : `<span data-testid="vt-fb-cell-${field}">${inner}</span>`;
    return `<td class="fb-c fb-${field}" data-label="${label}">${body}${thumbs(media)}</td>`;
  }
  // ------------------------------------------------------------------ Became (PEP 0019): the spec item a row became
  const RESULT = { pass: 'pass', fail: 'fail', unverified: 'unverified', measured: 'measured', deferred: 'future' };
  /** The spec items a row can become: the track file's (vt state's), active first. */
  const itemsOf = (track) => {
    const d = VT.B && VT.B.track ? VT.B.track(track).data : null;
    return ((d && d.spec_items) || []).slice().sort((a, b) => (a.status === 'deferred') - (b.status === 'deferred'));
  };
  const VERIFY = ['test', 'kpi', 'analysis', 'inspection', 'demonstration'];
  /** The draft of a new spec item from a row: its statement starts from the row's own words. */
  const specDraft = (r) => {
    if (!E.spec || E.spec.key !== r.key) E.spec = { key: r.key, statement: r.desired || r.observed || '', verb: r.polarity === 'positive' ? 'should' : 'shall', verify: 'test' };
    return E.spec;
  };
  /** Which spec item a row became: one that exists, or a new one made here (act/spec, PEP 0019 G-4), its source the row. */
  function picker(r, editable) {
    const items = itemsOf(r.track);
    const link = editable && items.length
      ? `<label class="fb-pick-l"><span class="vh">Spec item this row became</span><select class="fb-pick" data-fb="became" data-testid="vt-fb-became-select">`
        + `<option value="">Pick a spec item…</option>${items.map((x) => `<option value="${esc(x.id)}"${E.pickValue === x.id ? ' selected' : ''}>${esc(x.id)} · ${esc(x.statement)}</option>`).join('')}</select></label>`
        + `<span class="fb-pick-go"><button type="button" class="btn small" data-act="fbbecamesave" data-key="${esc(r.key)}" data-testid="vt-fb-became-save">Link</button></span>`
      : '';
    const d = editable ? specDraft(r) : null;
    const make = d ? `<div class="fb-new" data-testid="vt-fb-newspec"><span class="faint">${link ? 'Or a new one from this row:' : 'A new spec item from this row:'}</span>`
      + `<textarea class="fb-in" data-fb="spec-statement" data-testid="vt-fb-newspec-statement" rows="2" aria-label="The requirement" placeholder="The … shall …">${esc(d.statement)}</textarea>`
      + `<span class="fb-pick-go"><select class="fb-pick fb-small" data-fb="spec-verb" data-testid="vt-fb-newspec-verb" aria-label="Importance">${['shall', 'should'].map((v) => `<option${d.verb === v ? ' selected' : ''}>${v}</option>`).join('')}</select>`
      + `<select class="fb-pick fb-small" data-fb="spec-verify" data-testid="vt-fb-newspec-verify" aria-label="Verified by">${VERIFY.map((v) => `<option${d.verify === v ? ' selected' : ''}>${v}</option>`).join('')}</select>`
      + `<button type="button" class="btn small" data-act="fbnewspec" data-key="${esc(r.key)}" data-testid="vt-fb-newspec-save">Add spec item</button></span></div>` : '';
    return `<div class="fb-picker" data-testid="vt-fb-picker">${link}${make}<button type="button" class="btn ghost small" data-act="fbpick" data-key="${esc(r.key)}" data-testid="vt-fb-became-cancel">Close</button></div>`;
  }
  function becameCell(r, editable) {
    let inner;
    if (r.became) {
      const word = r.saving ? 'saving' : r.becameMissing ? 'missing' : (RESULT[r.becameResult] || 'unverified');
      const why = r.becameMissing ? `No spec item ${r.became} on this track` : r.becameStatement || r.became;
      inner = `<button type="button" class="fb-became" data-act="fbbecame" data-id="${esc(r.became)}" data-testid="vt-fb-became" data-result="${esc(word)}" title="${esc(why)} · open it on the Spec tab">`
        + `<span class="fb-bid">${esc(r.became)}</span> <span class="fb-res ${esc(word)}">${esc(word)}</span></button>`;
    } else {
      const open = E.pick === r.key;
      inner = `<button type="button" class="fb-tospec${open ? ' open' : ''}" data-act="fbpick" data-key="${esc(r.key)}" data-testid="vt-fb-tospec" aria-expanded="${open}" title="Which spec item did this become?">→ spec?</button>`;
    }
    return `<td class="fb-c fb-became-c" data-label="Became">${inner}</td>`;
  }
  // ------------------------------------------------------------------ repeats and conflicts (PEP 0020)
  const shortDate = (iso) => (typeof iso === 'string' ? iso.slice(0, 10) : '');
  /** A jump to a row or a spec item a mark names. */
  const jump = (id, kind, words) => `<button type="button" class="fb-jump" data-act="fbjump" data-id="${esc(id)}" data-kind="${esc(kind)}" title="${esc(words || id)}">${esc(id)}</button>`;
  const textOf = (rows, id) => { const r = rows.find((x) => x.id === id); return r ? (r.observed || r.desired) : ''; };
  /** What vt state says of a row: said N times, a repeat of the anchor, in conflict; and its suggestions, as maybes. */
  function marks(r, rows, editable) {
    const out = [];
    if (r.repeats) out.push(`<span class="fb-mark" data-testid="vt-fb-repeats" title="Said on ${esc(r.repeats.dates.map(shortDate).join(', '))}">said ${r.repeats.count} times</span>`);
    if (r.repeatOf) out.push(`<span class="fb-mark" data-testid="vt-fb-repeat-of">repeat of ${jump(r.repeatOf, 'feedback', textOf(rows, r.repeatOf))}</span>`);
    for (const c of r.conflicts) out.push(`<span class="fb-mark conflict" data-testid="vt-fb-conflict" title="${esc(c.why || c.text || '')}">conflicts with ${jump(c.id, c.kind, c.text)}</span>`);
    const maybe = (c, kind, word) => `<span class="fb-maybe" data-testid="vt-fb-suggest" data-kind="${kind}" title="${esc(`Computed from the words, ${Math.round(c.score * 100)} % alike. Not a fact: yes marks it, no dismisses it for good.`)}">maybe ${word} ${jump(c.id, c.kind || 'feedback', c.text)}`
      + (editable ? ` <button type="button" class="fb-yes" data-act="fbmark" data-kind="${kind}" data-a="${esc(r.id)}" data-b="${esc(c.id)}" data-testid="vt-fb-suggest-yes" aria-label="Yes, ${word} ${esc(c.id)}">yes</button>`
        + `<button type="button" class="fb-yes" data-act="fbmark" data-kind="${kind}" data-a="${esc(r.id)}" data-b="${esc(c.id)}" data-clear="1" data-testid="vt-fb-suggest-no" aria-label="No, not ${word} ${esc(c.id)}">no</button>` : '') + '</span>';
    if (r.suggest) {
      for (const c of r.suggest.repeat_of || []) out.push(maybe(c, 'repeat', 'a repeat of'));
      for (const c of r.suggest.conflicts || []) out.push(maybe(c, 'conflict', 'in conflict with'));
    }
    return out.length ? `<div class="fb-marks" data-testid="vt-fb-marks">${out.join('')}</div>` : '';
  }
  /** Mark a row by hand, under its row: a repeat of an earlier one, a conflict, and (a person's row) another track. */
  function markRow(r, rows, editable) {
    if (!editable) return '';
    const earlier = rows.filter((x) => x.id !== r.id && !x.saving);
    const spec = itemsOf(r.track);
    // WHY what is picked lives here and not in the <select>: a push redraws the table, and a pick must survive it
    const option = (id, words, kind) => `<option value="${esc(id)}"${E.markPick[kind] === id ? ' selected' : ''}>${esc(id)} · ${esc(words)}</option>`;
    const repeat = `<label class="fb-pick-l"><span class="faint">Says the same as</span><select class="fb-pick" data-fb="mark-repeat" data-testid="vt-fb-mark-repeat"><option value="">Pick a row…</option>${earlier.map((x) => option(x.id, x.observed || x.desired, 'repeat')).join('')}</select></label>`
      + '<span class="fb-pick-go"><button type="button" class="btn small" data-act="fbmarksave" data-kind="repeat" data-testid="vt-fb-mark-repeat-save">Mark repeat</button></span>';
    const conflict = `<label class="fb-pick-l"><span class="faint">Conflicts with</span><select class="fb-pick" data-fb="mark-conflict" data-testid="vt-fb-mark-conflict"><option value="">Pick a row or a spec item…</option>${earlier.map((x) => option(x.id, x.observed || x.desired, 'conflict')).join('')}${spec.map((x) => option(x.id, x.statement, 'conflict')).join('')}</select></label>`
      + '<span class="fb-pick-go"><button type="button" class="btn small" data-act="fbmarksave" data-kind="conflict" data-testid="vt-fb-mark-conflict-save">Mark conflict</button></span>';
    const clear = [...(r.repeatOf ? [['repeat', r.repeatOf]] : []), ...r.conflicts.map((c) => ['conflict', c.id])].map(([kind, id]) =>
      `<button type="button" class="btn ghost small" data-act="fbmark" data-kind="${kind}" data-a="${esc(r.id)}" data-b="${esc(id)}" data-clear="1" data-testid="vt-fb-mark-clear">Not a ${kind} of ${esc(id)}</button>`).join('')
      + (r.became ? `<button type="button" class="btn ghost small" data-act="fbunbecame" data-key="${esc(r.key)}" data-testid="vt-fb-unbecame">Did not become ${esc(r.became)}</button>` : '');
    const link = E.markPick.link === undefined ? (r.link ? r.link.ref || r.link.url || '' : '') : E.markPick.link;
    const came = `<label class="fb-pick-l"><span class="faint">Came from</span><input class="fb-pick" data-fb="mark-link" data-testid="vt-fb-link-input" value="${esc(link)}" placeholder="A URL or a [[note#^block]]"></label>`
      + `<span class="fb-pick-go"><button type="button" class="btn small" data-act="fblink" data-key="${esc(r.key)}" data-testid="vt-fb-link-save">Save link</button></span>`;
    const tracks = (VT.doc && VT.doc.tracks || []).filter((t) => t.id !== r.track);
    const move = r.person && tracks.length ? `<label class="fb-pick-l"><span class="faint">Belongs on</span><select class="fb-pick" data-fb="mark-move" data-testid="vt-fb-move"><option value="">Pick a track…</option>${tracks.map((t) => `<option value="${esc(t.id)}"${E.markPick.move === t.id ? ' selected' : ''}>${esc(t.title || t.id)}</option>`).join('')}</select></label>`
      + `<span class="fb-pick-go"><button type="button" class="btn small" data-act="fbmove" data-key="${esc(r.key)}" data-testid="vt-fb-move-save">Move</button></span>` : '';
    return `<tr class="fb-pickrow" data-testid="vt-fb-markrow"><td colspan="7"><div class="fb-picker" data-testid="vt-fb-marker" data-a="${esc(r.id)}">${repeat}${conflict}${move}${came}${clear}<button type="button" class="btn ghost small" data-act="fbmarkopen" data-key="${esc(r.key)}" data-testid="vt-fb-mark-close">Close</button></div></td></tr>`;
  }
  /** Where a row came from: the person or agent, the producer, and a link to the very point in a transcript. */
  function source(r) {
    const link = r.link;
    if (!link) return esc(r.source);
    const url = VT.B.can('open_links') ? safeUrl(link.url) : null;
    const word = link.kind === 'transcript' ? 'transcript' : link.kind === 'url' ? 'link' : 'note';
    const title = [link.ref, link.join ? `on this track by ${link.join}` : ''].filter(Boolean).join(' · ') || word;
    const open = url ? `<a class="fb-link" href="${esc(url)}" data-testid="vt-fb-link" title="${esc(title)}">${word}</a>`
      : `<span class="fb-link off" data-testid="vt-fb-link" title="${esc(title)}">${word}</span>`;
    return `${esc(r.source)}<br>${open}`;
  }
  function row(r, editable, rows) {
    const mine = editable && r.person && !r.saving;
    const can = editable && !r.saving;
    const filed = r.saving ? '<span class="faint" data-testid="vt-fb-saving">saving</span>' : esc(VT.ago(r.reported));
    const edited = r.edited ? `<small class="faint" title="${esc(`edited by ${r.edited.by}, ${r.edited.ts}`)}">edited</small>` : '';
    const withdraw = mine ? `<button type="button" class="btn ghost small fb-x" data-act="fbwithdraw" data-key="${esc(r.key)}" data-testid="vt-fb-withdraw" aria-label="Withdraw this feedback">Withdraw</button>` : '';
    const markButton = editable && !r.saving ? `<button type="button" class="btn ghost small fb-x" data-act="fbmarkopen" data-key="${esc(r.key)}" data-testid="vt-fb-mark" aria-expanded="${E.mark === r.key}">Mark</button>` : '';
    return `<tr class="fb-r ${r.polarity}${r.saving ? ' saving' : ''}${E.hit === r.id ? ' hit' : ''}" data-testid="vt-fb-row" data-id="${esc(r.id)}" data-polarity="${r.polarity}" data-person="${r.person ? '1' : '0'}">`
      + `<td class="fb-c fb-pc" data-label="±">${pol(r, can)}</td>`
      + textCell(r, 'observed', editable && !r.saving)
      + textCell(r, 'desired', editable && !r.saving)
      + becameCell(r, editable)
      + `<td class="fb-c fb-status" data-label="Status"><span title="${esc(r.why)}" data-testid="vt-fb-status">${esc(r.status)}</span>${marks(r, rows, editable)}</td>`
      + `<td class="fb-c fb-source" data-label="Source" title="${esc(r.sourceDetail)}">${source(r)}</td>`
      + `<td class="fb-c fb-filed" data-label="Filed"><div class="fb-fw"><span class="fb-ago">${filed}</span>${edited}${withdraw}${markButton}</div></td></tr>`
      // the picker opens under its row, the table's full width (a spec item's statement is a sentence)
      + (E.pick === r.key && !r.became ? `<tr class="fb-pickrow" data-testid="vt-fb-pickrow"><td colspan="7">${picker(r, editable)}</td></tr>` : '')
      + (E.mark === r.key ? markRow(r, rows, editable) : '');
  }
  /** A box of the Add row: words, attachments, and Attach; paste or drop anywhere on it. */
  function addBox(box, label, hint) {
    return `<td class="fb-c fb-${box}" data-label="${label}"><div class="fb-box" data-fb-box="add" data-box="${box}"><textarea class="fb-in" data-fb="add-${box}" data-testid="vt-fb-add-${box}" rows="2" placeholder="${hint}" aria-label="${label}">${esc(E.add[box])}</textarea>${draftMedia(E.add[`${box}_media`], 'add', box)}<div class="fb-tools">${attachButton('add', box)}</div></div></td>`;
  }
  function addRow() {
    const a = E.add, plus = a.polarity === 'positive';
    return `<tr class="fb-add" data-testid="vt-fb-add">`
      + `<td class="fb-c fb-pc" data-label="±"><button type="button" class="fb-pol ${plus ? 'pos' : 'neg'}" data-act="fbaddpol" data-testid="vt-fb-add-pol" aria-label="${plus ? 'Positive' : 'Negative'}: make it ${plus ? 'negative' : 'positive'}" title="${plus ? 'Positive' : 'Negative'} · click to switch"><span aria-hidden="true">${plus ? '+' : '−'}</span></button></td>`
      + addBox('observed', 'Observed', 'Observed') + addBox('desired', 'Desired', 'Desired')
      + `<td class="fb-c fb-addgo" colspan="4"><button type="button" class="btn small" data-act="fbadd" data-testid="vt-fb-add-save">Add feedback</button>${E.uploading ? '<small class="faint fb-keys" data-testid="vt-fb-uploading">attaching…</small>' : '<small class="faint fb-keys">Enter in Desired saves · paste or drop a picture into a box</small>'}</td></tr>`;
  }
  /** The head of the tab: the repeat rate (the objective: zero), and the plain file this table is. */
  function head(track, doc, raw) {
    const rate = ((doc && doc.issues && doc.issues.repeat_rate) || {})[track];
    const pct = rate && rate.pct != null ? `<span class="fb-rate" data-testid="vt-fb-rate" title="Of ${rate.rows} rows said, ${rate.repeats} say something already said${rate.last_30d && rate.last_30d.pct != null ? `; last 30 days ${rate.last_30d.pct} %` : ''}. The objective is zero.">Repeat rate <b>${esc(rate.pct)} %</b> <span class="faint">${rate.repeats} of ${rate.rows}</span></span>` : '';
    const path = raw && raw.path ? `<span class="fb-raw" data-testid="vt-fb-raw">Raw file <code>${esc(raw.path)}</code> <button type="button" class="btn ghost small" data-act="copy" data-text="${esc(raw.path)}" data-what="the path" data-testid="vt-fb-raw-copy">Copy path</button></span>` : '';
    const bad = raw && (raw.problems || []).length ? `<div class="fb-problems" role="status" data-testid="vt-fb-problems"><b>The raw file needs a look.</b> Nothing was lost: it stays as you left it, and the rows below are the last good ones.<ul>${raw.problems.map((p) => `<li data-testid="vt-fb-problem" data-line="${esc(p.line)}">line ${esc(p.line)}: ${esc(p.what)}</li>`).join('')}</ul></div>` : '';
    return (pct || path ? `<div class="fb-head" data-testid="vt-fb-head">${pct}${path}</div>` : '') + bad;
  }
  /** The rows taken off the list: their words, and the way back. */
  function withdrawnRows(track, editable) {
    const gone = ((VT.doc && VT.doc.issues && VT.doc.issues.withdrawn) || []).filter((x) => x.track === track);
    return gone.map((x) => `<tr class="fb-r withdrawn" data-testid="vt-fb-withdrawn-row" data-id="${esc(x.id)}"><td class="fb-c fb-pc"></td><td class="fb-c fb-observed" data-label="Observed"><span class="fb-text">${esc(x.observed || '')}</span></td><td class="fb-c fb-desired" data-label="Desired"><span class="fb-text">${esc(x.desired || '')}</span></td>`
      + `<td class="fb-c" colspan="4">${x.moved_to ? `<span class="faint">moved to ${esc(x.moved_to)}</span>` : editable ? `<button type="button" class="btn ghost small" data-act="fbrestore" data-id="${esc(x.id)}" data-track="${esc(track)}" data-testid="vt-fb-restore">Put back</button>` : ''}</td></tr>`).join('');
  }

  /** The tab's body. @param {{rows: Object[], filter: string, editable: boolean}} props */
  VT.ui.feedbackTable = ({ rows = [], filter = 'all', editable = false, track = '', raw = null } = {}) => {
    const n = (f) => rows.filter(pass(f)).length;
    const gone = ((VT.doc && VT.doc.issues && VT.doc.issues.withdrawn) || []).filter((x) => x.track === track).length;
    const chips = FILTERS.map(([k, l]) => `<button type="button" class="pill ${filter === k ? 'on' : ''}" data-act="fbfilter" data-id="${k}" data-testid="vt-fb-filter" aria-pressed="${filter === k}">${l} <span class="faint">${n(k)}</span></button>`).join('')
      + (gone || filter === 'withdrawn' ? `<button type="button" class="pill ${filter === 'withdrawn' ? 'on' : ''}" data-act="fbfilter" data-id="withdrawn" data-testid="vt-fb-filter" aria-pressed="${filter === 'withdrawn'}">Withdrawn <span class="faint">${gone}</span></button>` : '');
    const list = filter === 'withdrawn' ? [] : rows.filter(pass(filter));
    const empty = !list.length && filter !== 'withdrawn' ? `<tr class="fb-empty"><td colspan="7" class="faint" data-testid="vt-fb-empty">${rows.length ? 'Nothing matches this filter.' : 'No feedback yet.'}</td></tr>` : '';
    return `${head(track, VT.doc, raw)}
      <div class="bar fb-chips" data-testid="vt-fb-chips">${chips}</div>
      <div class="fb-wrap"><table class="fb-t" data-testid="vt-fb-table" aria-label="Feedback on this track">
        <thead><tr><th scope="col" class="fb-pc"><span class="vh">Positive or negative</span><span aria-hidden="true">±</span></th><th scope="col">Observed</th><th scope="col">Desired</th><th scope="col">Became</th><th scope="col">Status</th><th scope="col">Source</th><th scope="col">Filed</th></tr></thead>
        <tbody>${editable ? addRow() : ''}${list.map((r) => row(r, editable, rows)).join('')}${filter === 'withdrawn' ? withdrawnRows(track, editable) : ''}${empty}</tbody></table></div>
      ${editable ? '<input type="file" class="vh" data-fb-file accept="image/*,video/*" multiple tabindex="-1" aria-hidden="true">' : ''}`;
  };

  // ------------------------------------------------------------------ writes
  const track = () => (VT.route && VT.route.name === 'track' ? VT.route.id : null);
  const findRow = (key) => shown(key.split('/')[0]).find((r) => r.key === key) || null;
  async function send(body, pending) {
    let answer;
    try { answer = await VT.B.act('feedback', body); } catch (err) { answer = { ok: false, body: { error: err && err.message ? err.message : String(err) } }; }
    if (!answer.ok) {
      if (pending) E.pending.delete(pending);
      VT.toast(`Not saved: ${(answer.body && answer.body.error) || 'HTTP ' + answer.status}`);
      VT.render();
      return null;
    }
    return answer.body || {};
  }
  /** Sends one edit of one row and shows it at once. */
  function edit(key, fields, show) {
    const r = findRow(key);
    if (!r) return;
    const prev = E.pending.get(key);
    E.pending.set(key, { at: Date.now(), track: r.track, id: r.id, isNew: !!(prev && prev.isNew), fields: Object.assign({}, prev ? prev.fields : {}, fields), show: Object.assign({}, prev ? prev.show : {}, show) });
    send(Object.assign({ track: r.track, id: r.id }, fields), key).then((ok) => { if (ok && VT.refresh) VT.refresh(); });
    VT.render();
  }
  /** The Add row's two boxes as a row: only what was filled in. */
  function add() {
    const t = track();
    const a = E.add;
    if (!t) return;
    if (E.uploading) { VT.toast('Still attaching: one moment.'); return; }
    const hasMedia = a.observed_media.length || a.desired_media.length;
    if (!a.observed.trim() && !a.desired.trim() && !hasMedia) { VT.toast('Put something in Observed or Desired.'); return; }
    const fields = { polarity: a.polarity, observed: a.observed, desired: a.desired };
    const show = {};
    for (const box of MEDIA) if (a[box].length) { fields[box] = names(a[box]); show[box] = a[box]; }
    E.add = blank(a.polarity);
    E.focus = 'add-observed';
    const tmp = `${t}/pending-${Date.now()}`;
    E.pending.set(tmp, { at: Date.now(), track: t, id: tmp.split('/')[1], isNew: true, fields, show });
    VT.render();
    send(Object.assign({ track: t }, fields), tmp).then((body) => {
      const p = E.pending.get(tmp);
      E.pending.delete(tmp);
      if (body && p) {
        const id = body.issue || p.id;
        E.pending.set(`${t}/${id}`, Object.assign(p, { id }));
      }
      VT.render();
      if (body && VT.refresh) VT.refresh();
    });
  }
  /** Ends one cell's edit once (Enter, Escape, leaving it, or opening another cell): saved only when it changed. */
  function finish(e, save) {
    if (!e || e.done) return;
    e.done = true;
    if (E.edit === e) E.edit = null;
    const box = `${e.field}_media`;
    const changes = {};
    if (save && e.value !== e.original) changes[e.field] = e.value;
    if (save && names(e.media).join() !== e.mediaAt) changes[box] = names(e.media);
    if (Object.keys(changes).length) edit(e.key, changes, box in changes ? { [box]: e.media } : {});
    else VT.render();
  }
  function startEdit(key, field) {
    const r = findRow(key);
    if (!r) return;
    finish(E.edit, true);
    const media = (r[`${field}_media`] || []).filter((m) => m.ref);
    E.edit = { key, field, value: r[field] || '', original: r[field] || '', media, mediaAt: names(r[`${field}_media`]).join(), done: false };
    E.focus = 'edit';
  }
  // ------------------------------------------------------------------ attachments: paste, drop or pick
  const draftOf = (where, box) => (where === 'edit' ? (E.edit && E.edit.field === box ? E.edit.media : null) : E.add[`${box}_media`]);
  /** Sends each file to act/attach (stored once in the space) and adds it to the box it was meant for. */
  async function attach(files, where, box) {
    const t = track();
    if (!t || !files.length) return;
    if (!canEdit()) return;
    for (const file of files) {
      E.uploading += 1;
      VT.render();
      let answer;
      try { answer = await VT.B.attach(t, file); } catch (err) { answer = { ok: false, body: { error: err && err.message ? err.message : String(err) } }; }
      E.uploading -= 1;
      if (!answer.ok) { VT.toast(`Not attached: ${(answer.body && answer.body.error) || 'HTTP ' + answer.status}`); continue; }
      const list = draftOf(where, box);
      if (list && !list.some((m) => m.name === answer.body.name)) list.push({ name: answer.body.name, kind: answer.body.kind, ref: answer.body.ref });
    }
    VT.render();
  }
  F.attach = attach;
  const fileItems = (data) => [...((data && data.files) || [])];
  Object.assign(VT.actions, {
    fbfilter(el) {
      const r = VT.route;
      r.query.fb = el.dataset.id === 'all' ? '' : el.dataset.id;
      try { history.replaceState(null, '', `#/track/${encodeURIComponent(r.id)}?tab=feedback${r.query.fb ? '&fb=' + encodeURIComponent(r.query.fb) : ''}`); } catch (e) { /* file:// */ }
    },
    fbedit(el) { if (canEdit()) startEdit(el.dataset.key, el.dataset.field); },
    fbpol(el) {
      const r = findRow(el.dataset.key);
      if (r && canEdit()) edit(r.key, { polarity: r.polarity === 'positive' ? 'negative' : 'positive' });
      return false;
    },
    fbaddpol() { E.add.polarity = E.add.polarity === 'positive' ? 'negative' : 'positive'; },
    fbadd() { add(); return false; },
    fbwithdraw(el) { if (canEdit()) edit(el.dataset.key, { withdrawn: true }); return false; },
    /** A withdrawn row, back on the list (act/feedback withdrawn: false; the records never went). */
    fbrestore(el) {
      if (!canEdit()) return false;
      send({ track: el.dataset.track, id: el.dataset.id, withdrawn: false }, null).then((ok) => { if (ok && VT.refresh) VT.refresh(); });
      return false;
    },
    /** Attach: the hidden file picker, for this box. */
    fbfile(el) {
      E.fileFor = { where: el.dataset.where, box: el.dataset.box };
      const input = document.querySelector('[data-fb-file]');
      if (input) { input.value = ''; input.click(); }
      return false;
    },
    fbunattach(el) {
      const list = draftOf(el.dataset.where, el.dataset.box);
      if (list) { const at = list.findIndex((m) => m.name === el.dataset.name); if (at >= 0) list.splice(at, 1); }
    },
    fbmarkopen(el) { E.mark = E.mark === el.dataset.key ? null : el.dataset.key; E.markPick = {}; },
    /** Marks two as a repeat or a conflict, or (data-clear) says they are not: confirms or dismisses a suggestion. */
    fbmark(el) { mark(el.dataset.kind, el.dataset.a, el.dataset.b, el.dataset.clear === '1'); return false; },
    fbmarksave(el) {
      const box = el.closest('[data-testid="vt-fb-marker"]');
      const kind = el.dataset.kind;
      const pick = E.markPick[kind];
      if (!box || !pick) { VT.toast(`Pick the ${kind === 'repeat' ? 'row it repeats' : 'one it conflicts with'} first.`); return false; }
      mark(kind, box.dataset.a, pick, false);
      E.mark = null; E.markPick = {};
    },
    /** Where a row came from, typed by a person: what `vt feedback edit --link` and the raw file's link column say. */
    fblink(el) {
      if (!canEdit()) return false;
      const r = findRow(el.dataset.key);
      if (r) send({ track: r.track, id: r.id, link: E.markPick.link || '' }, null).then((ok) => { if (ok && VT.refresh) VT.refresh(); });
      E.mark = null; E.markPick = {};
    },
    fbunbecame(el) { if (canEdit()) edit(el.dataset.key, { became: null }); E.mark = null; return false; },
    /** A row that belongs elsewhere (an inbox row): act/feedback to, its words and its date with it. */
    fbmove(el) {
      const r = findRow(el.dataset.key);
      const to = E.markPick.move;
      if (!r || !to || !canEdit()) { VT.toast('Pick a track first.'); return false; }
      send({ track: r.track, id: r.id, to }, null).then((ok) => { if (ok && VT.refresh) VT.refresh(); });
      E.mark = null; E.markPick = {};
    },
    /** A mark's id: that row here, or that spec item on the Spec tab. */
    fbjump(el) {
      const r = VT.route;
      if (!r || r.name !== 'track') return false;
      if (el.dataset.kind === 'spec') {
        r.query = { tab: 'spec', item: el.dataset.id };
        try { history.replaceState(null, '', `#/track/${encodeURIComponent(r.id)}?tab=spec&item=${encodeURIComponent(el.dataset.id)}`); } catch (e) { /* file:// */ }
        return undefined;
      }
      E.hit = el.dataset.id; E.scroll = true; r.query.fb = '';
      return undefined;
    },
    /** A new spec item from this row (act/spec, PEP 0019 G-4): the row is its source, and it became the item. */
    fbnewspec(el) {
      const r = findRow(el.dataset.key);
      const d = E.spec;
      if (!r || !d || !d.statement.trim() || !canEdit()) { VT.toast('Say the requirement first.'); return false; }
      VT.B.act('spec', { track: r.track, action: 'add', verb: d.verb, statement: d.statement, verify: d.verify, from_feedback: r.id }).then((answer) => {
        if (!answer.ok) { VT.toast(`Not saved: ${(answer.body && answer.body.error) || 'HTTP ' + answer.status}`); return; }
        E.pick = null; E.spec = null;
        VT.toast(`Spec item ${answer.body.item} added`);
        if (VT.refresh) VT.refresh();
      });
      return false;
    },
    /** "→ spec?": opens (or closes) the row's picker: a person's row links an existing spec item; any row shows the
     *  command that makes a new one from it. */
    fbpick(el) { E.pick = E.pick === el.dataset.key ? null : el.dataset.key; E.pickValue = ''; E.focus = E.pick ? 'became' : null; },
    /** Links the picked spec item (act/feedback `became`, PEP 0019 §3.4); vt serve refuses an id this bundle lacks. */
    fbbecamesave(el) {
      const id = E.pickValue;
      if (!id) { VT.toast('Pick a spec item first.'); return false; }
      if (!canEdit()) return false;
      E.pick = null; E.pickValue = '';
      edit(el.dataset.key, { became: id });
      return false;
    },
    /** A row's Became: the Spec tab, on that item. */
    fbbecame(el) {
      const r = VT.route;
      if (!r || r.name !== 'track') return false;
      r.query = { tab: 'spec', item: el.dataset.id };
      try { history.replaceState(null, '', `#/track/${encodeURIComponent(r.id)}?tab=spec&item=${encodeURIComponent(el.dataset.id)}`); } catch (e) { /* file:// */ }
    },
  });

  function mark(kind, a, b, clear) {
    const t = track();
    if (!t || !canEdit()) return;
    VT.B.act('relation', Object.assign({ track: t, kind, a, b }, clear ? { clear: true } : {})).then((answer) => {
      if (!answer.ok) { VT.toast(`Not saved: ${(answer.body && answer.body.error) || 'HTTP ' + answer.status}`); return; }
      if (VT.refresh) VT.refresh();
    });
  }

  // ------------------------------------------------------------------ typing: delegated, so a re-render never drops it
  const field = (el) => (el && el.matches && el.matches('textarea.fb-in') ? el.dataset.fb : null);
  document.addEventListener('input', (ev) => {
    const f = field(ev.target);
    if (f === 'edit' && E.edit) E.edit.value = ev.target.value;
    else if (f === 'add-observed') E.add.observed = ev.target.value;
    else if (f === 'add-desired') E.add.desired = ev.target.value;
    else if (f === 'spec-statement' && E.spec) E.spec.statement = ev.target.value;
    else if (ev.target && ev.target.matches && ev.target.matches('[data-fb="mark-link"]')) E.markPick.link = ev.target.value;
  });
  document.addEventListener('change', (ev) => {
    const t = ev.target;
    if (!t || !t.matches) return;
    if (t.matches('[data-fb-file]')) { if (E.fileFor) attach([...t.files], E.fileFor.where, E.fileFor.box); return; }
    if (t.matches('[data-fb="spec-verb"]') && E.spec) E.spec.verb = t.value;
    else if (t.matches('[data-fb="spec-verify"]') && E.spec) E.spec.verify = t.value;
    else if (t.matches('[data-fb="became"]')) E.pickValue = t.value;
    else if (t.matches('[data-fb^="mark-"]')) E.markPick[t.dataset.fb.slice(5)] = t.value;
  });
  /** The box an event is in, when it is one of ours: paste and drop work on the whole box, words and all. */
  const boxOf = (el) => (el && el.closest ? el.closest('[data-fb-box]') : null);
  // WHY paste on the document, read from the event: a screenshot on the clipboard is a file, and any text beside it stays
  // the browser's to paste, so a box takes "words, and a picture" in one go
  document.addEventListener('paste', (ev) => {
    const box = boxOf(ev.target);
    if (!box) return;
    const files = fileItems(ev.clipboardData);
    if (!files.length) return;
    ev.preventDefault();
    attach(files, box.dataset.fbBox, box.dataset.box);
  });
  document.addEventListener('dragover', (ev) => {
    const box = boxOf(ev.target);
    if (box && ev.dataTransfer && [...ev.dataTransfer.types].includes('Files')) { ev.preventDefault(); box.classList.add('over'); }
  });
  document.addEventListener('dragleave', (ev) => { const box = boxOf(ev.target); if (box) box.classList.remove('over'); });
  document.addEventListener('drop', (ev) => {
    const box = boxOf(ev.target);
    if (!box) return;
    const files = fileItems(ev.dataTransfer);
    box.classList.remove('over');
    if (!files.length) return;
    ev.preventDefault();
    attach(files, box.dataset.fbBox, box.dataset.box);
  });
  // WHY: Attach and × act on the box being written; a press on them must not take the focus and so close the cell
  document.addEventListener('mousedown', (ev) => { if (ev.target && ev.target.closest && ev.target.closest('.fb-box button')) ev.preventDefault(); });
  // WHY the capture phase: app.js blurs any field on Escape (its own keydown), which would save the cell; here Escape
  // cancels first, and Enter saves before anything else reads it
  document.addEventListener('keydown', (ev) => {
    const f = field(ev.target);
    if (!f) return;
    if (ev.key === 'Escape') {
      ev.preventDefault(); ev.stopPropagation();
      if (f === 'edit') finish(E.edit, false); else ev.target.blur();
      return;
    }
    if (ev.key !== 'Enter' || ev.shiftKey || ev.isComposing) return;
    ev.preventDefault(); ev.stopPropagation();
    if (f === 'edit') finish(E.edit, true); else if (f === 'add-observed') {
      const next = document.querySelector('[data-testid="vt-fb-add-desired"]');
      if (next) next.focus();
    } else add();
  }, true);
  // leaving a cell saves it; a re-render that put the focus straight back (core.js VT.refocus) is not leaving it
  document.addEventListener('focusout', (ev) => {
    const was = E.edit;
    if (field(ev.target) !== 'edit' || !was) return;
    setTimeout(() => {
      const now = document.activeElement;
      if (E.edit === was && now && (field(now) === 'edit' || boxOf(now))) return;
      finish(was, true);
    }, 0);
  });

  // ------------------------------------------------------------------ the tab (track.js's slot)
  VT.trackTabs = VT.trackTabs || [];
  VT.trackTabs.push({
    id: 'feedback',
    label: 'Feedback',
    // WHY every track (Zach: "each track should have a tab"): an empty one is where the first row is written
    when: () => true,
    note: (t) => { const n = openNegatives(rowsOf(VT.doc, t.id)); return n ? String(n) : null; },
    render: (t, d, r) => {
      // a link may name a row (?row=<id>, a spec item's feedback source): shown under All, marked, scrolled to, once
      if (r.query.row) {
        E.hit = r.query.row; E.scroll = true;
        delete r.query.row; r.query.fb = '';
        try { history.replaceState(null, '', `#/track/${encodeURIComponent(t.id)}?tab=feedback`); } catch (e) { /* file:// */ }
      }
      const filter = FILTERS.some(([k]) => k === r.query.fb) || r.query.fb === 'withdrawn' ? r.query.fb : 'all';
      const raw = d && d.file && d.file.raw_files ? d.file.raw_files.feedback : null;
      return `<div class="fb" data-testid="vt-feedback">${VT.ui.feedbackTable({ rows: shown(t.id), filter, editable: canEdit(), track: t.id, raw })}</div>`;
    },
    after: (main) => {
      if (E.scroll && E.hit) {
        E.scroll = false;
        const hit = main.querySelector(`[data-testid="vt-fb-row"][data-id="${CSS.escape(E.hit)}"]`);
        if (hit) { hit.scrollIntoView({ block: 'center' }); hit.setAttribute('tabindex', '-1'); hit.focus({ preventScroll: true }); }
      }
      if (!E.focus) return;
      const want = E.focus === 'edit' ? '[data-testid="vt-fb-edit"]' : `[data-fb="${E.focus}"]`;
      E.focus = null;
      const el = main.querySelector(want);
      if (el) { el.focus({ preventScroll: true }); const n = el.value.length; try { el.setSelectionRange(n, n); } catch (e) { /* ok */ } }
    },
  });
})(typeof window !== 'undefined' ? window : globalThis);
