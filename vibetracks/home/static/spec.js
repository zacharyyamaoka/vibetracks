/* VT.spec · the track's Spec tab: the computed feature tree (2026-10-16; docs/peps/0007).

   Zach, Oct 16: "results are calculated, not hand entered, and we can always with 1 click rerun the tests". And:
   "tests are first class ... A test without the purpose of the test is meaningless as well." A track whose note
   declares `vibe-spec` gets this tab: its features (features/VT-*.md, grouped by area) with the tests that prove each,
   every state computed from each suite's latest run, and a Re-run on any node.

   DATA
     GET ../spec/tracks             which tracks declare vibe-spec (whether the tab exists; cached a minute)
     GET ../spec/doc?track=<id>     vt-spec-tree/1 (vibetracks/spec/tree.py) and `run`, the re-run's status
     POST ../spec-run               {track, suite: [ids], target: 'lane'}: ids only, checked against the note's
                                    vibe-spec on the backend (clank/backend/server.py); 202, or 409 while one runs
   While a run is going the tab re-reads the tree every 2 s; otherwise with the page (10 s).

   STATES (Zach, Oct 16: "For now let's just say pass or fail the tests"): pass, fail, not run yet, no tests. A node's
   state is fail when any test under it failed, else pass when any passed; counts are passed / total. A test whose file
   changed since its run is not a colour: its last-run line says "ran on <sha>, before the latest change".

   PARTS
     VT.ui.specTree(props) -> HTML    a pure part (Storybook: Patterns/Spec tree). Notion's row: the status dot, a
                                      chevron that shows on hover and folds, the title that opens (a feature or a test
                                      opens the side peek), the counts on the right, Re-run on hover. It is its own
                                      tree, not sidebar.js's (another lane is rebuilding that); same row anatomy, so the
                                      two can converge.
   BUGS (docs/peps/0007, "Bugs"): a test linked with a `bug` is a regression check; a small bug glyph marks its row
   (no new state colour), its peek leads with "Reported Oct 16: '...' (source)", and a feature that has any says
   "N bugs · M still failing" beside its counts. A bug reported in a feature note with no regression check yet is listed
   in that feature's peek ("Reported, no failing test yet").
   The side peek (vt-peek.js): `feature:<VT-id>` reads like a live PRD (the feature's own words, then each test with
   its purpose and pass / fail); `check:<test id>` leads with its purpose, then file:line, message and run. */
(function () {
  'use strict';
  const VT = (window.VT = window.VT || {});
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  VT.ui = VT.ui || {};
  const WORD = { pass: 'Pass', fail: 'Fail', notrun: 'Not run yet', notests: 'No tests' };
  const CARET = '<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M9 6l6 6-6 6"/></svg>';
  const RERUN = '<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M20 12a8 8 0 1 1-2.34-5.66M20 4v5h-5"/></svg>';
  const BUG = '<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="m8 2 1.9 1.9M14.1 3.9 16 2M9 7.1v-1a3 3 0 1 1 6 0v1"/><path d="M12 20c-3.3 0-6-2.7-6-6v-3a4 4 0 0 1 4-4h4a4 4 0 0 1 4 4v3c0 3.3-2.7 6-6 6zM12 20v-9M6.5 9C4.6 8.8 3 7.1 3 5M6 13H2M3 21c0-2.1 1.7-3.9 3.8-4M21 5c0 2.1-1.6 3.8-3.5 4M22 13h-4M17.2 17c2.1.1 3.8 1.9 3.8 4"/></svg>';
  const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  /** 2026-10-16 -> "Oct 16" (read from the text: a date has no time zone to shift it). */
  const day = (iso) => { const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso || ''); return m ? `${MONTHS[+m[2] - 1]} ${+m[3]}` : String(iso || ''); };
  /** The report a regression check guards, in the reporter's words: "Reported Oct 16: “…” (source)". */
  const reportLine = (b) => `Reported ${day(b.reported)}: “${b.bug}”${b.source ? ` (${b.source})` : ''}`;
  const short = (sha) => (sha ? String(sha).slice(0, 7) : '');

  // ------------------------------------------------------------------ the part
  /** Open unless toggled: the track and its areas start open; features, tests and unlinked groups start folded. */
  const defaultOpen = (n) => n.kind === 'track' || n.kind === 'area';
  const isOpen = (n, open) => (open && Object.prototype.hasOwnProperty.call(open, n.id) ? !!open[n.id] : defaultOpen(n));

  /**
   * @typedef {Object} SpecTreeProps
   * @property {Object|null} root      vt-spec-tree/1 `root` (track -> area -> feature -> check); null: still reading
   * @property {Object<string, boolean>} [open] node id -> open, over the default (track and areas open)
   * @property {boolean} [busy]        a run is going: Re-run buttons are disabled
   * @property {boolean} [canRun=true] whether Re-run is offered at all (the hub serves no writes)
   * @property {string|null} [selected] the node the peek shows (its row is marked)
   * @property {string} [error]        why the tree could not be read
   */
  /** The feature tree: one row per node in Notion's anatomy, children under an open parent.
   *  @param {SpecTreeProps} props */
  VT.ui.specTree = ({ root = null, open = {}, busy = false, canRun = true, selected = null, error = '' } = {}) => {
    if (error) return `<p class="pg-p"><span class="unk pg-wrap" data-testid="vt-spec-error">The feature tree could not be read: ${esc(error)}</span></p>`;
    if (!root) return '<p class="faint pg-p" data-testid="vt-spec-reading">Reading the feature tree…</p>';
    const rows = [];
    const walk = (n, depth) => {
      const kids = n.children || [];
      const opened = kids.length > 0 && isOpen(n, open);
      rows.push(row(n, depth, kids.length, opened, { busy, canRun, selected }));
      if (opened) kids.forEach((c) => walk(c, depth + 1));
    };
    walk(root, 0);
    return `<div class="vst" role="tree" aria-label="Feature tree" data-testid="vt-spec-tree">${rows.join('')}</div>`;
  };

  function stateDot(state, title) {
    const word = WORD[state] || 'unknown';
    return `<span class="vst-dot ${esc(state || 'unknown')}" role="img" aria-label="${esc(word)}" title="${esc(title || word)}"></span>`;
  }
  function lastRun(n) {
    // only said when it matters: the run is older than a change to the file (the peek always names the run)
    if (n.kind === 'check') return n.run_id && n.stale ? `ran on ${short(n.sha)}, before the latest change` : '';
    if (!n.stale) return '';
    const lr = n.last_run || {};
    return `ran on ${short(lr.sha)}, before the latest change`;
  }
  function row(n, depth, nkids, opened, { busy, canRun, selected }) {
    const kind = n.kind;
    const caret = nkids ? `<span class="vst-tw${opened ? ' open' : ''}" data-act="specfold" data-id="${esc(n.id)}" data-testid="vt-spec-fold" role="button" aria-label="${opened ? 'Fold' : 'Unfold'}" title="${opened ? 'Fold' : 'Unfold'} (← →)">${CARET}</span>` : '<span class="vst-tw none" aria-hidden="true"></span>';
    let title, sub = '', note = '';
    if (kind === 'feature') {
      title = `<span class="vst-id">${esc(n.feature.id)}</span>${esc(n.title)}`;
      sub = n.feature.status ? `<span class="vst-st" title="vibe-status in the note, shown as written">${esc(n.feature.status)}</span>` : '';
    } else if (kind === 'check') {
      // under a feature a test reads as its purpose; its name follows, muted
      const purpose = n.purpose || '';
      title = purpose ? esc(purpose) : esc(n.title);
      sub = `<span class="vst-name" title="${esc(n.id)}">${purpose && purpose !== n.title ? esc(n.title) + ' · ' : ''}${esc(n.suite)}${n.file ? ` · ${esc(String(n.file).split('/').pop())}${n.line ? ':' + esc(n.line) : ''}` : ''}</span>`;
      if (n.feature && !purpose) note = '<span class="vst-gap" title="the marker names this feature but says no purpose">no purpose</span>';
    } else {
      title = esc(n.title);
    }
    const bugMark = kind === 'check' && n.bug
      ? `<span class="vst-bug" data-testid="vt-spec-bug" role="img" aria-label="Regression check for a reported bug" title="${esc(reportLine(n.bug))}">${BUG}</span>` : '';
    const bugs = kind === 'feature' && n.bugs && n.bugs.total
      ? `<span class="vst-bugs${n.bugs.failing ? ' fail' : ''}" data-testid="vt-spec-bugs" title="Reported bugs guarded by a regression check under this feature">${BUG}${n.bugs.total} ${n.bugs.total === 1 ? 'bug' : 'bugs'} · ${n.bugs.failing} still failing</span>` : '';
    const ran = lastRun(n);
    if (ran) note += `<span class="vst-ran" data-testid="vt-spec-stale" title="${esc(ran)}">${esc(ran)}</span>`;
    const suites = n.kind === 'check' ? [n.suite] : (n.suites || []);
    const run = canRun && suites.length
      ? `<button class="vst-run" data-act="specrun" data-suites="${esc(suites.join(','))}" data-testid="vt-spec-rerun" ${busy ? 'disabled' : ''} title="Re-run ${esc(suites.join(', '))}${busy ? ' (a run is going)' : ''}" aria-label="Re-run ${esc(suites.join(', '))}">${RERUN}<span>Re-run</span></button>` : '';
    const counts = kind === 'check'
      ? `<span class="vst-n vst-w ${esc(n.state)}">${esc(WORD[n.state] || n.state)}</span>`
      : `<span class="vst-n${n.failed ? ' fail' : ''}${n.total ? '' : ' vst-w'}" title="${n.passed} of ${n.total} tests passed${n.failed ? `, ${n.failed} failed` : ''}${n.skipped ? `, ${n.skipped} not run` : ''}">${n.total ? `${n.passed}/${n.total}` : esc(WORD[n.state] || '')}</span>`;
    const opens = kind === 'feature' || kind === 'check';
    const label = opens ? `<button class="vst-t" data-act="specopen" data-id="${esc(n.id)}" data-kind="${kind}" title="${esc(n.kind === 'check' ? (n.purpose || n.title) : n.title)} · open">${title}</button>`
      : `<button class="vst-t" data-act="specfold" data-id="${esc(n.id)}" title="${esc(n.description || n.title)}">${title}</button>`;
    const stateTitle = `${WORD[n.state] || n.state}${n.total ? ` · ${n.passed}/${n.total} passed` : ''}`;
    return `<div class="vst-row k-${kind}${selected === n.id ? ' sel' : ''}" role="treeitem" aria-level="${depth + 1}"${nkids ? ` aria-expanded="${opened}"` : ''} data-node="${esc(n.id)}" data-kind="${kind}" data-state="${esc(n.state)}" data-testid="vt-spec-row" style="--depth:${depth}">`
      + `${caret}${stateDot(n.state, stateTitle)}${bugMark}${label}${sub}${note}<span class="vst-sp"></span>${run}${bugs}${counts}</div>`;
  }

  // ------------------------------------------------------------------ the tab
  const docUrl = (track) => `../spec/doc?track=${encodeURIComponent(track)}`;
  const STORE = 'vt-spec-open';
  let openByTrack = {};
  try { openByTrack = JSON.parse(localStorage.getItem(STORE) || '{}') || {}; } catch (e) { openByTrack = {}; }
  const saveOpen = () => { try { localStorage.setItem(STORE, JSON.stringify(openByTrack)); } catch (e) { /* private window */ } };
  const posted = {};      // track -> {at, suites}: a re-run this page asked for, until the tree shows it finished
  let pollTimer = null;
  let focusId = null;     // the row whose title had focus: a re-render puts focus back on it

  function find(node, id) {
    if (!node) return null;
    if (node.id === id) return node;
    for (const c of node.children || []) { const hit = find(c, id); if (hit) return hit; }
    return null;
  }
  /** The first node in the tree for a check id (a test under several features appears once per feature). */
  function findCheck(root, id, feature) {
    let hit = null;
    (function walk(n) {
      if (hit || !n) return;
      if (n.kind === 'check' && n.id === id && (!feature || n.feature === feature)) { hit = n; return; }
      (n.children || []).forEach(walk);
    })(root);
    return hit;
  }

  const ago = (iso) => (iso && VT.ago ? VT.ago(iso) : iso || '');
  function suiteChip(s, head) {
    const r = s.run;
    if (!r) return `<span class="vst-chip" data-testid="vt-spec-suite" data-suite="${esc(s.id)}">${stateDot('notrun')}<b>${esc(s.title)}</b><span class="faint">not run yet</span></span>`;
    const m = r.metrics || {};
    const where = r.at_head ? `on HEAD ${short(r.sha)}${r.dirty ? ' + dirty' : ''}` : `on ${short(r.sha)}${r.dirty ? ' + dirty' : ''}`;
    const stale = r.stale ? ` · ${r.stale} ran before the latest change` : '';
    const problem = r.problem ? `<span class="vst-prob" title="${esc(r.problem)}">${esc(r.problem)}</span>` : '';
    return `<span class="vst-chip" data-testid="vt-spec-suite" data-suite="${esc(s.id)}" data-sha="${esc(short(r.sha))}" data-run="${esc(r.run_id)}" title="${esc(`${r.head_line || ''} · run ${r.run_id} · target ${r.target} · the suite reported ${r.reported == null ? 'no count' : r.reported}`)}">${stateDot(s.state)}<b>${esc(s.title)}</b>`
      + `<span class="vst-n${m.failed ? ' fail' : ''}">${m.passed || 0}/${r.items}</span><span class="faint">${esc(ago(r.t))} ${esc(where)}${esc(stale)}</span>${problem}</span>`;
  }
  function head(t, doc, busy) {
    const c = doc.counts || {};
    const root = doc.root || {};
    const h = doc.head || {};
    const run = doc.run || {};
    const cur = run.current;
    const last = run.last;
    let status = '';
    if (busy) {
      const what = cur ? `${cur.suites.join(', ')} on ${cur.target}` : (posted[t.id] ? posted[t.id].suites.join(', ') : 'a run');
      status = `<span class="vst-busy" data-testid="vt-spec-busy" role="status"><i></i>Running ${esc(what)}${cur && cur.elapsed_s != null ? ` · ${Math.round(cur.elapsed_s)} s` : ''}${run.elsewhere ? ` · ${esc(run.elsewhere)}` : ''}</span>`;
    } else if (last) {
      status = `<span class="faint" data-testid="vt-spec-last">Last re-run from here: ${esc((last.suites || []).join(', '))}, ${last.exit_code === 0 ? 'finished' : `exit ${esc(last.exit_code)}`} in ${esc(last.duration_s)} s</span>`;
    }
    const writable = !(VT.doc && VT.doc.capabilities && VT.doc.capabilities.rename === false);
    return `<section class="vst-head" data-testid="vt-spec-head">
      <div class="vst-sum">${stateDot(root.state, WORD[root.state])}<b data-testid="vt-spec-total">${c.passed || 0} of ${c.checks || 0} tests pass</b>
        <span class="faint">${c.failed ? `${c.failed} failing · ` : ''}${c.features_with_checks || 0} of ${c.features || 0} features have tests · ${c.unlinked || 0} unlinked${c.bugs ? ` · ${c.bugs} ${c.bugs === 1 ? 'bug' : 'bugs'} guarded, ${c.bugs_failing || 0} still failing` : ''}</span>
        <span class="vst-sp"></span>
        <span class="vst-headsha faint" data-testid="vt-spec-headsha" title="${esc(h.sha || '')}">HEAD ${esc(short(h.sha))}${h.dirty ? ' + dirty' : ''}${h.branch ? ` · ${esc(h.branch)}` : ''}</span>
        ${writable ? `<button class="btn vst-runall" data-act="specrun" data-suites="all" data-testid="vt-spec-rerun-all" ${busy ? 'disabled' : ''}>${RERUN}Re-run all</button>` : ''}</div>
      <div class="vst-suites">${(doc.suites || []).map((s) => suiteChip(s, h)).join('')}</div>
      ${status ? `<div class="vst-status">${status}</div>` : ''}
      ${(doc.problems || []).length ? `<ul class="vst-problems" data-testid="vt-spec-problems">${doc.problems.map((p) => `<li>${esc(p)}</li>`).join('')}</ul>` : ''}
    </section>`;
  }

  /** A run is going: the tree says so, or this page posted one the tree has not shown yet (until it shows it ending). */
  function busyOf(t, doc) {
    const p = posted[t.id];
    const run = (doc && doc.run) || {};
    if (run.busy) { if (p) p.seen = true; return true; }
    if (!p) return false;
    const last = run.last;
    const ended = last && Date.parse(last.finished_at) >= p.at - 2000;
    // WHY 20 s: a post that never shows up as a run (refused, or a read lost in between) must not spin forever
    if (p.seen || ended || Date.now() - p.at > 20000) { delete posted[t.id]; return false; }
    return true;
  }

  VT.spec = {
    /** Whether this track has the tab: its note declares vibe-spec. */
    declares(trackId) {
      const e = VT.load('../spec/tracks', 60000);
      return !!(e.data && (e.data.tracks || []).includes(trackId));
    },
    /** The tab's note in the tab list: passed / total, once the tree has been read. */
    note(trackId) {
      if (!VT.spec.declares(trackId)) return null;   // never ask a track with no vibe-spec (a 404 on every page)
      const e = VT.load(docUrl(trackId), 10000);
      const c = e.data && e.data.counts;
      return c ? `${c.passed}/${c.checks}` : null;
    },
    tab(t) {
      const e = VT.load(docUrl(t.id), 10000);
      const doc = e.data;
      const busy = busyOf(t, doc);
      const open = openByTrack[t.id] || {};
      const peek = VT.peek ? VT.peek.state().stack : [];
      const selected = peek.length ? (peek[peek.length - 1].type === 'feature' ? `feature:${peek[peek.length - 1].id}` : peek[peek.length - 1].id) : null;
      if (!doc) return VT.ui.specTree({ error: e.error || '' });
      const writable = !(VT.doc && VT.doc.capabilities && VT.doc.capabilities.rename === false);
      return `<div class="vst-tab" data-testid="vt-spec-tab" data-busy="${busy ? 1 : 0}" data-head="${esc(short((doc.head || {}).sha))}">${head(t, doc, busy)}
        ${VT.ui.specTree({ root: doc.root, open, busy, canRun: writable, selected })}
        <p class="pg-note">Derived, never typed: features are the track's feature notes, tests link to them by a marker beside the test with its purpose (<code>@proves</code>, a story's <code>parameters.proves</code>, a harness's <code>PROVES</code>), and every state is the suite's latest run · results <span title="${esc(doc.results)}">${esc(String(doc.results).split('/').slice(-2).join('/'))}</span> · tree read ${esc(ago(doc.generated_at))}</p></div>`;
    },
    after(main, t) {
      const e = VT.load(docUrl(t.id), 10000);
      const doc = e.data;
      clearTimeout(pollTimer);
      if (busyOf(t, doc)) {
        // WHY a 2 s re-read while busy: "re-run, see it turn red or green" should land within a poll of the run's end
        pollTimer = setTimeout(() => { VT.invalidate(docUrl(t.id)); VT.render(); }, 2000);
      }
      if (focusId) {
        const el = main.querySelector(`.vst-row[data-node="${CSS.escape(focusId)}"] .vst-t`);
        if (el && document.activeElement !== el) el.focus({ preventScroll: true });
      }
    },
    find, findCheck, docUrl, WORD,
  };

  // ------------------------------------------------------------------ actions
  const trackOfRoute = () => (VT.route && VT.route.name === 'track' ? VT.route.id : null);
  Object.assign(VT.actions || (VT.actions = {}), {
    specfold(el) {
      const id = trackOfRoute();
      if (!id) return false;
      const e = VT.load(docUrl(id), 10000);
      const node = e.data ? find(e.data.root, el.dataset.id) : null;
      const open = openByTrack[id] || (openByTrack[id] = {});
      const now = node ? isOpen(node, open) : false;
      open[el.dataset.id] = !now;
      saveOpen();
      return true;
    },
    specopen(el) {
      if (!VT.peek) return false;
      const id = el.dataset.id;
      if (el.dataset.kind === 'feature') VT.peek.open([{ type: 'feature', id: id.replace(/^feature:/, '') }]);
      else VT.peek.open([{ type: 'check', id }]);
      return false;
    },
    specrun(el) {
      const track = trackOfRoute();
      if (!track || el.disabled) return false;
      const raw = el.dataset.suites || 'all';
      const suites = raw === 'all' ? 'all' : raw.split(',').filter(Boolean);
      posted[track] = { at: Date.now(), seen: false, suites: raw === 'all' ? ['every suite'] : suites };
      el.disabled = true;
      fetch('../spec-run', { method: 'POST', headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
        body: JSON.stringify({ track, suite: suites, target: 'lane' }) })
        .then(async (r) => {
          const body = await r.json().catch(() => ({}));
          if (r.status === 409) { VT.toast && VT.toast(`A run is already going: ${body.error || ''}`); }
          else if (!r.ok) { delete posted[track]; VT.toast && VT.toast(`Re-run refused: ${body.error || 'HTTP ' + r.status}`); }
        })
        .catch((err) => { delete posted[track]; VT.toast && VT.toast(`Re-run failed: ${err && err.message ? err.message : err}`); })
        .finally(() => { VT.invalidate(docUrl(track)); VT.render(); });
      return true;
    },
  });

  // ←/→ fold and unfold the focused row; Enter on a title already opens it (a button)
  document.addEventListener('keydown', (ev) => {
    const t = ev.target && ev.target.closest ? ev.target.closest('.vst-row .vst-t') : null;
    if (!t || (ev.key !== 'ArrowLeft' && ev.key !== 'ArrowRight')) return;
    const r = t.closest('.vst-row');
    const want = ev.key === 'ArrowRight';
    if (!r.hasAttribute('aria-expanded') || (r.getAttribute('aria-expanded') === 'true') === want) return;
    ev.preventDefault();
    focusId = r.dataset.node;
    VT.actions.specfold({ dataset: { id: r.dataset.node } });
    VT.render();
  });
  document.addEventListener('focusin', (ev) => {
    const r = ev.target && ev.target.closest ? ev.target.closest('.vst-row') : null;
    focusId = r && ev.target.classList.contains('vst-t') ? r.dataset.node : null;
  });

  // ------------------------------------------------------------------ the side peek
  function testLine(c, withPurpose) {
    const where = c.file ? `${c.file}${c.line ? ':' + c.line : ''}` : '';
    return `<button class="vsp-test" data-peek-check="${esc(c.id)}" data-testid="vt-spec-peek-test">${stateDot(c.state)}<span class="vsp-tx">`
      + `${c.bug ? `<span class="vsp-bug-line" data-testid="vt-spec-peek-bug-line">${BUG}${esc(reportLine(c.bug))}</span>` : ''}`
      + `${withPurpose ? `<span class="vsp-purpose">${c.purpose ? esc(c.purpose) : '<i class="vst-gap">no purpose in words</i>'}</span>` : ''}`
      + `<span class="vsp-meta">${esc(c.title)} · ${esc(c.suite)}${where ? ` · ${esc(where)}` : ''} · ${esc(WORD[c.state] || c.state)}${c.run_id ? ` · ran on ${esc(short(c.sha))}${c.stale ? ', before the latest change' : ''}` : ''}</span></span></button>`;
  }
  function featureBody(n, track) {
    const f = n.feature;
    const tests = [];
    (function walk(x) { (x.children || []).forEach((c) => { if (c.kind === 'check') tests.push(c); else walk(c); }); })(n);
    return `<article class="vsp" data-testid="vt-spec-peek-feature">
      <div class="vsp-kick">${stateDot(n.state)}<b>${esc(WORD[n.state])}</b><span class="faint">${n.total ? `${n.passed}/${n.total} tests passed` : 'nothing links a test to this feature yet'} · ${esc(f.id)} · vibe-status ${esc(f.status)}</span></div>
      <h2 class="vsp-h">${esc(n.title)}</h2>
      ${f.description ? `<p class="vsp-intent" data-testid="vt-spec-peek-intent">${esc(f.description)}</p>` : ''}
      ${f.intent ? `<p class="vsp-intent2">${esc(f.intent)}</p>` : ''}
      ${(f.bug_reports || []).filter((r) => !r.guarded).length ? `<h3 class="vsp-h3">Reported, no failing test yet</h3>
        <div class="vsp-reports" data-testid="vt-spec-peek-unreproduced">${f.bug_reports.filter((r) => !r.guarded).map((r) => `<p class="vsp-bug-line">${BUG}${esc(reportLine(r))}</p>`).join('')}</div>
        <p class="faint">Write the failing test first: <code>@proves("${esc(f.id)}", purpose="…", bug="…", reported="${esc(f.bug_reports.find((r) => !r.guarded).reported)}", source="…")</code>.</p>` : ''}
      <h3 class="vsp-h3">Tests <span class="faint">· each with the purpose its marker gives</span></h3>
      ${tests.length ? `<div class="vsp-tests">${tests.map((c) => testLine(c, true)).join('')}</div>` : '<p class="faint">No test proves this yet. Add one with <code>@proves("' + esc(f.id) + '", purpose="…")</code> and run <code>python3 -m vibetracks spec run</code>.</p>'}
      <p class="vsp-foot faint">${esc(f.path)}${f.review_packet ? ` · review packet ${esc(f.review_packet)}` : ''}</p></article>`;
  }
  function checkBody(c, track) {
    const purposes = Object.entries(c.purposes || {});
    const unpurposed = (c.features || []).filter((f) => !(c.purposes || {})[f]);
    const where = c.file ? `${c.file}${c.line ? ':' + c.line : ''}` : '(no file)';
    const reports = Object.entries(c.bugs || {});
    return `<article class="vsp" data-testid="vt-spec-peek-check">
      ${reports.map(([f, b]) => `<p class="vsp-bug" data-testid="vt-spec-peek-bug">${BUG}<span><span class="vst-id">${esc(f)}</span>${esc(reportLine(b))}</span></p>`).join('')}
      ${purposes.length ? purposes.map(([f, p]) => `<p class="vsp-intent" data-testid="vt-spec-peek-purpose"><span class="vst-id">${esc(f)}</span>${esc(p)}</p>`).join('') : '<p class="vsp-intent faint">No purpose: no marker links this test to a feature.</p>'}
      ${unpurposed.map((f) => `<p class="vsp-intent faint"><span class="vst-id">${esc(f)}</span>linked with no purpose in words</p>`).join('')}
      <div class="vsp-kick">${stateDot(c.state)}<b data-testid="vt-spec-peek-state">${esc(WORD[c.state] || c.state)}</b><span class="faint">${esc(c.title)}</span></div>
      <p class="vsp-where"><code data-testid="vt-spec-peek-where">${esc(where)}</code> · ${esc(c.suite)}${c.duration_s != null ? ` · ${esc(c.duration_s)} s` : ''}</p>
      ${c.message ? `<pre class="vsp-msg" data-testid="vt-spec-peek-message">${esc(c.message)}</pre>` : ''}
      <p class="vsp-run faint" data-testid="vt-spec-peek-run">Run ${esc(c.run_id || '—')} · HEAD ${esc(short(c.sha))}${c.dirty ? ' + dirty' : ''} · ${esc(ago(c.run_t))}${c.stale ? ' · ran before the latest change to this file' : ''}
        ${c.run_id ? ` · <a href="../spec/log?track=${encodeURIComponent(track)}&run=${encodeURIComponent(c.run_id)}" target="_blank" rel="noopener">the run's log</a>` : ''}</p></article>`;
  }
  function register() {
    if (!VT.peek || typeof VT.peek.register !== 'function') return;
    const doc = (ctx) => (ctx.route && ctx.route.name === 'track' ? (VT.load(docUrl(ctx.route.id), 10000).data || null) : null);
    const crumbs = (stack, ctx) => {
      const t = VT.findTrack ? VT.findTrack(ctx.route.id) : null;
      const d = doc(ctx);
      return [(t && t.title) || ctx.route.id].concat(stack.map((s) => {
        if (s.type === 'feature') return s.id;
        const c = d ? findCheck(d.root, s.id) : null;
        return c ? c.title : s.id;
      }));
    };
    const mount = (body, stack, ctx) => {
      const d = doc(ctx);
      const seg = stack[stack.length - 1];
      if (!d) { body.innerHTML = '<p class="vtc-peek-msg">Reading the feature tree…</p>'; return; }
      const key = `${seg.type}:${seg.id}:${d.generated_at}`;
      if (body.dataset.specKey === key) return;   // keep-alive: same node, same tree read
      body.dataset.specKey = key;
      if (seg.type === 'feature') {
        const n = find(d.root, `feature:${seg.id}`);
        body.innerHTML = n ? featureBody(n, ctx.route.id) : `<p class="vtc-peek-msg">No feature ${esc(seg.id)} in this track's tree.</p>`;
      } else {
        const c = findCheck(d.root, seg.id);
        body.innerHTML = c ? checkBody(c, ctx.route.id) : `<p class="vtc-peek-msg">No test ${esc(seg.id)} in the latest runs.</p>`;
      }
      body.querySelectorAll('[data-peek-check]').forEach((b) => b.addEventListener('click', () => VT.peek.push({ type: 'check', id: b.dataset.peekCheck })));
    };
    const available = (stack, ctx) => !!(ctx.route && ctx.route.name === 'track' && ctx.route.id);
    VT.peek.register('feature', { available, crumbs, mount });
    VT.peek.register('check', { available, crumbs, mount });
  }
  register();
})();
