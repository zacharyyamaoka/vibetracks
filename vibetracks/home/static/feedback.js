/* Vibe Tracks · a track's Feedback tab (docs/peps/0018, 2026-10-29).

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

   DISPLAY ONLY for every state: the words are vt state's; text is rendered exactly as typed (wrapped, never clipped). */
(function (root) {
  'use strict';
  const VT = (root.VT = root.VT || {});
  const F = (VT.feedback = VT.feedback || {});
  const PROOF = { unguarded: 'unguarded', red: 'red', green: 'watching', closed: 'closed', regressed: 'regressed' };
  const WORK = { ready: 'ready', claimed: 'claimed', in_progress: 'in progress', in_review: 'in review', done: 'done' };
  const FILTERS = [['all', 'All'], ['negative', 'Negative'], ['positive', 'Positive'], ['open', 'Open']];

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
  const E = (F.state = { edit: null, add: { polarity: 'negative', observed: '', desired: '' }, pending: new Map(), focus: null, pick: null, pickValue: '', hit: null });
  const PENDING_MS = 120000;   // after this the bundle is the truth again, whatever it says
  F.reset = () => { E.edit = null; E.add = { polarity: 'negative', observed: '', desired: '' }; E.pending.clear(); E.focus = null; E.pick = null; E.pickValue = ''; E.hit = null; };
  const canEdit = () => !!(VT.B && VT.B.can && VT.B.can('edit'));

  /** The bundle's rows with this viewer's sent writes over them, until the bundle carries each one. */
  function shown(track) {
    const rows = rowsOf(VT.doc, track);
    const now = Date.now();
    const byKey = new Map(rows.map((r) => [r.key, r]));
    for (const [key, p] of [...E.pending]) {
      const row = byKey.get(key);
      const landed = row && Object.keys(p.fields).every((k) => (k === 'withdrawn' ? false : row[k] === p.fields[k]));
      const gone = p.fields.withdrawn === true && !row && !p.isNew;
      if (landed || gone || now - p.at > PENDING_MS) E.pending.delete(key);
    }
    const out = rows.map((r) => {
      const p = E.pending.get(r.key);
      return p ? Object.assign({}, r, p.fields, { saving: true }) : r;
    }).filter((r) => !(r.saving && r.withdrawn === true));
    for (const [key, p] of E.pending) {
      if (p.isNew && p.track === track && !byKey.has(key)) {
        out.unshift(Object.assign({ key, id: p.id, track, person: true, kind: 'feedback', source: 'you', sourceDetail: 'filed by you',
          status: 'saving…', why: 'sent; vt state shows its states with the next bundle', reported: new Date(p.at).toISOString(), open: true, saving: true }, p.fields));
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
  /** One text cell: the words as typed, or the open editor; editable cells are buttons, so a keyboard reaches them. */
  function textCell(r, field, editable) {
    const editing = E.edit && E.edit.key === r.key && E.edit.field === field;
    const label = field === 'observed' ? 'Observed' : 'Desired';
    if (editing) {
      return `<td class="fb-c fb-${field} fb-editing" data-label="${label}"><textarea class="fb-in" data-testid="vt-fb-edit" data-fb="edit" rows="2" aria-label="${label}" spellcheck="true">${esc(E.edit.value)}</textarea><small class="faint fb-keys">Enter saves · Shift+Enter new line · Esc cancels</small></td>`;
    }
    const text = r[field] || '';
    const ask = field === 'desired' && !text.trim() && r.polarity === 'negative';
    const inner = text
      ? `<span class="fb-text${field === 'observed' && r.observedIsTitle ? ' fb-title' : ''}">${esc(text)}</span>`
      : ask ? '<span class="fb-ask" data-testid="vt-fb-desired-hint" title="A complaint without the desired state is half the signal: how should it be instead?">desired?</span>'
        : '<span class="faint">—</span>';
    const body = editable
      ? `<button type="button" class="fb-txt" data-act="fbedit" data-key="${esc(r.key)}" data-field="${field}" data-testid="vt-fb-cell-${field}" aria-label="Edit ${label.toLowerCase()}">${inner}</button>`
      : `<span data-testid="vt-fb-cell-${field}">${inner}</span>`;
    return `<td class="fb-c fb-${field}" data-label="${label}">${body}</td>`;
  }
  // ------------------------------------------------------------------ Became (PEP 0019): the spec item a row became
  const RESULT = { pass: 'pass', fail: 'fail', unverified: 'unverified', measured: 'measured', deferred: 'future' };
  /** The spec items a row can become: the track file's (vt state's), active first. */
  const itemsOf = (track) => {
    const d = VT.B && VT.B.track ? VT.B.track(track).data : null;
    return ((d && d.spec_items) || []).slice().sort((a, b) => (a.status === 'deferred') - (b.status === 'deferred'));
  };
  /** The command that makes a new spec item from a row (PEP 0019 §3.4): the page has no write for spec items yet (G-4). */
  const fromRowCommand = (r) => `vt spec ${r.track} add --${r.polarity === 'positive' ? 'should' : 'shall'} "…" --verify test --from-feedback ${r.id}`;
  function picker(r, editable) {
    const items = itemsOf(r.track);
    const link = editable && r.person && items.length
      ? `<label class="fb-pick-l"><span class="vh">Spec item this row became</span><select class="fb-pick" data-fb="became" data-testid="vt-fb-became-select">`
        + `<option value="">Pick a spec item…</option>${items.map((x) => `<option value="${esc(x.id)}"${E.pickValue === x.id ? ' selected' : ''}>${esc(x.id)} · ${esc(x.statement)}</option>`).join('')}</select></label>`
        + `<span class="fb-pick-go"><button type="button" class="btn small" data-act="fbbecamesave" data-key="${esc(r.key)}" data-testid="vt-fb-became-save">Link</button>`
        + `<button type="button" class="btn ghost small" data-act="fbpick" data-key="${esc(r.key)}" data-testid="vt-fb-became-cancel">Cancel</button></span>`
      : '';
    const cmd = fromRowCommand(r);
    return `<div class="fb-picker" data-testid="vt-fb-picker">${link}<div class="fb-new"><span class="faint">${link ? 'Or a new one from this row:' : 'Make a spec item from this row:'}</span>`
      + `<code data-testid="vt-fb-became-cmd">${esc(cmd)}</code><button type="button" class="btn ghost small" data-act="copy" data-text="${esc(cmd)}" data-what="the command" data-testid="vt-fb-became-copy">Copy</button>`
      + `${link ? '' : `<button type="button" class="btn ghost small" data-act="fbpick" data-key="${esc(r.key)}" data-testid="vt-fb-became-cancel">Close</button>`}</div></div>`;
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
  function row(r, editable) {
    const mine = editable && r.person && !r.saving;
    const filed = r.saving ? '<span class="faint" data-testid="vt-fb-saving">saving</span>' : esc(VT.ago(r.reported));
    const edited = r.edited ? `<small class="faint" title="${esc(`edited by ${r.edited.by}, ${r.edited.ts}`)}">edited</small>` : '';
    const withdraw = mine ? `<button type="button" class="btn ghost small fb-x" data-act="fbwithdraw" data-key="${esc(r.key)}" data-testid="vt-fb-withdraw" aria-label="Withdraw this feedback">Withdraw</button>` : '';
    return `<tr class="fb-r ${r.polarity}${r.saving ? ' saving' : ''}${E.hit === r.id ? ' hit' : ''}" data-testid="vt-fb-row" data-id="${esc(r.id)}" data-polarity="${r.polarity}" data-person="${r.person ? '1' : '0'}">`
      + `<td class="fb-c fb-pc" data-label="±">${pol(r, mine)}</td>`
      + textCell(r, 'observed', editable && !r.saving)
      + textCell(r, 'desired', editable && !r.saving)
      + becameCell(r, editable)
      + `<td class="fb-c fb-status" data-label="Status" title="${esc(r.why)}" data-testid="vt-fb-status">${esc(r.status)}</td>`
      + `<td class="fb-c fb-source" data-label="Source" title="${esc(r.sourceDetail)}">${esc(r.source)}</td>`
      + `<td class="fb-c fb-filed" data-label="Filed"><div class="fb-fw"><span class="fb-ago">${filed}</span>${edited}${withdraw}</div></td></tr>`
      // the picker opens under its row, the table's full width (a spec item's statement is a sentence)
      + (E.pick === r.key && !r.became ? `<tr class="fb-pickrow" data-testid="vt-fb-pickrow"><td colspan="7">${picker(r, editable)}</td></tr>` : '');
  }
  function addRow() {
    const a = E.add, plus = a.polarity === 'positive';
    return `<tr class="fb-add" data-testid="vt-fb-add">`
      + `<td class="fb-c fb-pc" data-label="±"><button type="button" class="fb-pol ${plus ? 'pos' : 'neg'}" data-act="fbaddpol" data-testid="vt-fb-add-pol" aria-label="${plus ? 'Positive' : 'Negative'}: make it ${plus ? 'negative' : 'positive'}" title="${plus ? 'Positive: I really like how that was' : 'Negative: something to change'} · click to switch"><span aria-hidden="true">${plus ? '+' : '−'}</span></button></td>`
      + `<td class="fb-c fb-observed" data-label="Observed"><textarea class="fb-in" data-fb="add-observed" data-testid="vt-fb-add-observed" rows="2" placeholder="${plus ? 'What you liked' : 'What you observed'}" aria-label="Observed">${esc(a.observed)}</textarea></td>`
      + `<td class="fb-c fb-desired" data-label="Desired"><textarea class="fb-in" data-fb="add-desired" data-testid="vt-fb-add-desired" rows="2" placeholder="${plus ? 'What to keep' : 'How it should be instead'}" aria-label="Desired">${esc(a.desired)}</textarea></td>`
      + `<td class="fb-c fb-addgo" colspan="4"><button type="button" class="btn small" data-act="fbadd" data-testid="vt-fb-add-save">Add feedback</button><small class="faint fb-keys">Enter in Desired saves</small></td></tr>`;
  }

  /** The tab's body. @param {{rows: Object[], filter: string, editable: boolean}} props */
  VT.ui.feedbackTable = ({ rows = [], filter = 'all', editable = false } = {}) => {
    const n = (f) => rows.filter(pass(f)).length;
    const chips = FILTERS.map(([k, l]) => `<button type="button" class="pill ${filter === k ? 'on' : ''}" data-act="fbfilter" data-id="${k}" data-testid="vt-fb-filter" aria-pressed="${filter === k}">${l} <span class="faint">${n(k)}</span></button>`).join('');
    const list = rows.filter(pass(filter));
    const empty = !list.length ? `<tr class="fb-empty"><td colspan="7" class="faint" data-testid="vt-fb-empty">${rows.length ? 'Nothing matches this filter.' : editable ? 'No feedback yet. Say what you observed and how it should be.' : 'No feedback yet.'}</td></tr>` : '';
    return `<p class="pg-p faint">How this track stays on course: what was observed and how it should be instead (or what to keep). Rows a producer filed carry their own states; yours are proved the same way once a test guards them.</p>
      <div class="bar fb-chips" data-testid="vt-fb-chips">${chips}</div>
      <div class="fb-wrap"><table class="fb-t" data-testid="vt-fb-table" aria-label="Feedback on this track">
        <thead><tr><th scope="col" class="fb-pc"><span class="vh">Positive or negative</span><span aria-hidden="true">±</span></th><th scope="col">Observed</th><th scope="col">Desired</th><th scope="col">Became</th><th scope="col">Status</th><th scope="col">Source</th><th scope="col">Filed</th></tr></thead>
        <tbody>${editable ? addRow() : ''}${list.map((r) => row(r, editable)).join('')}${empty}</tbody></table></div>`;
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
  function edit(key, fields) {
    const r = findRow(key);
    if (!r) return;
    const prev = E.pending.get(key);
    E.pending.set(key, { at: Date.now(), track: r.track, id: r.id, isNew: !!(prev && prev.isNew), fields: Object.assign({}, prev ? prev.fields : {}, fields) });
    send(Object.assign({ track: r.track, id: r.id }, fields), key).then((ok) => { if (ok && VT.refresh) VT.refresh(); });
    VT.render();
  }
  function add() {
    const t = track();
    const a = E.add;
    if (!t) return;
    if (!a.observed.trim() && !a.desired.trim()) { VT.toast('Say what you observed, and how it should be.'); return; }
    const fields = { polarity: a.polarity, observed: a.observed, desired: a.desired };
    E.add = { polarity: a.polarity, observed: '', desired: '' };
    E.focus = 'add-observed';
    const tmp = `${t}/pending-${Date.now()}`;
    E.pending.set(tmp, { at: Date.now(), track: t, id: tmp.split('/')[1], isNew: true, fields });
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
    if (save && e.value !== e.original) edit(e.key, { [e.field]: e.value });
    else VT.render();
  }
  function startEdit(key, field) {
    const r = findRow(key);
    if (!r) return;
    finish(E.edit, true);
    E.edit = { key, field, value: r[field] || '', original: r[field] || '', done: false };
    E.focus = 'edit';
  }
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

  // ------------------------------------------------------------------ typing: delegated, so a re-render never drops it
  const field = (el) => (el && el.matches && el.matches('textarea.fb-in') ? el.dataset.fb : null);
  document.addEventListener('input', (ev) => {
    const f = field(ev.target);
    if (f === 'edit' && E.edit) E.edit.value = ev.target.value;
    else if (f === 'add-observed') E.add.observed = ev.target.value;
    else if (f === 'add-desired') E.add.desired = ev.target.value;
  });
  document.addEventListener('change', (ev) => { if (ev.target && ev.target.matches && ev.target.matches('select.fb-pick')) E.pickValue = ev.target.value; });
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
      if (E.edit === was && now && field(now) === 'edit') return;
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
      const filter = FILTERS.some(([k]) => k === r.query.fb) ? r.query.fb : 'all';
      return `<div class="fb" data-testid="vt-feedback">${VT.ui.feedbackTable({ rows: shown(t.id), filter, editable: canEdit() })}</div>`;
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
