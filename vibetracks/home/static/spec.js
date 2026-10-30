/* VT.spec · the track's Spec tab: the computed feature tree (2026-10-16; docs/peps/0007).

   Zach, Oct 16: "results are calculated, not hand entered, and we can always with 1 click rerun the tests". And:
   "tests are first class ... A test without the purpose of the test is meaningless as well." A track whose note
   declares `vibe-spec` gets this tab: its features (features/VT-*.md, grouped by area) with the tests that prove each,
   every state computed from each suite's latest run, and a Re-run on any node.

   DATA (the bundle, PEP 0011 §6; contract C of the 0011 fix round)
     the track file's spec        vt state's block (non-null whenever the note declares vibe-spec): whether the tab
                                  exists; the COUNTED numbers, {pass, fail, notrun} summed over each suite's latest
                                  RELEASE run (clean, on the declared branch), null with none ("not measured"); sha, t,
                                  branch; lane_runs and lane {pass, fail, notrun, sha, t}: the lane runs, shown apart,
                                  never counted; failing (the release run's failing tests, at most 20); notests
     the track file's spec.tree   a bundle ref to the vt-spec-tree/1 file the spec results hold (VT.B.ref); no ref, no
                                  tree. A tree file carries no run status (contract C 3)
     GET processes                vt serve's process registry (vt-process/1), read by the run panel (panel.js): whether
                                  a run of this track is going, and the last one that finished. Local only (capability
                                  processes); without it the tab shows no run status at all
     POST act/rerun               {track, suite: [ids], target: 'lane', mode}: ids only, checked by vt serve against
                                  the note's vibe-spec (views/act.py); 202, or 409 while one runs. Only where the
                                  bundle grants `rerun`: the Re-run controls are absent otherwise
     GET ../spec/artifact, ../spec/log   a run's files, local only (vt serve, capability processes)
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
   its purpose and pass / fail); `check:<test id>` leads with its purpose, then file:line, message and run.

   VIEWS (docs/peps/0007, "Views and debug runs"). Zach, Oct 16: "We don't use the folder structure, which is rigid, but
   we allow them to appear multiple times ... One view is completely flat, one view is organized as you have done it
   now ... One issue: if you allow multiple entries, you can get double counting." A small segmented control picks one
   of four views of the same tests, remembered in localStorage: By feature (the tree; a feature sits under each of its
   areas), Flat (every test once, with a filter and a sort), By suite / file, and Failing first (the tree, each level
   ordered fail → not run yet → pass → no tests, failing branches open); a fifth, History, is the release branch's commits
   by test (spec-history.js, PEP 0012 §4), offered when the bundle names a history grid. A row placed under more than one parent says
   "also under …"; every count is over distinct tests, so a second placement never adds to a total.

   DEBUG RUNS. Every row has Re-run and Re-run with debug (POST act/rerun with mode: 'debug'): the browser harnesses
   then keep a screenshot per check, a video and a Playwright trace, and backfilled stories and tests keep theirs
   (vibetracks/spec/artifacts.py). A test's peek shows its images and video in VT.media's grid and lightbox, its text
   logs folded, a trace as a download with the exact `npx playwright show-trace <path>` to run locally (a trace is never
   uploaded anywhere), and its links. Files come from GET ../spec/artifact?track=&path=. */
(function () {
  'use strict';
  const VT = (window.VT = window.VT || {});
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  VT.ui = VT.ui || {};
  const WORD = { pass: 'Pass', fail: 'Fail', notrun: 'Not run yet', notests: 'No tests' };
  const CARET = '<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M9 6l6 6-6 6"/></svg>';
  const RERUN = '<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M20 12a8 8 0 1 1-2.34-5.66M20 4v5h-5"/></svg>';
  const BUG = '<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="m8 2 1.9 1.9M14.1 3.9 16 2M9 7.1v-1a3 3 0 1 1 6 0v1"/><path d="M12 20c-3.3 0-6-2.7-6-6v-3a4 4 0 0 1 4-4h4a4 4 0 0 1 4 4v3c0 3.3-2.7 6-6 6zM12 20v-9M6.5 9C4.6 8.8 3 7.1 3 5M6 13H2M3 21c0-2.1 1.7-3.9 3.8-4M21 5c0 2.1-1.6 3.8-3.5 4M22 13h-4M17.2 17c2.1.1 3.8 1.9 3.8 4"/></svg>';
  const DEBUG = '<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M15 10.5 20 7.5v9l-5-3z"/><rect x="3" y="6.5" width="12" height="11" rx="2"/></svg>';
  /** The views of the same tests (the Spec tab's segmented control). History, the fifth, is the release branch's
   *  commits by test (spec-history.js, PEP 0012 §4): offered only where the bundle names a history grid. */
  const VIEWS = [['feature', 'By feature'], ['flat', 'Flat'], ['suite', 'By suite / file'], ['failing', 'Failing first'], ['history', 'History']];
  const SORTS = {
    state: ['Failing first', (a, b) => (RANK[a.state] - RANK[b.state]) || bySuite(a, b)],
    name: ['Name', (a, b) => String(label(a)).localeCompare(String(label(b))) || bySuite(a, b)],
    suite: ['Suite and file', (a, b) => bySuite(a, b)],
  };
  const RANK = { fail: 0, notrun: 1, pass: 2, notests: 3 };
  const bySuite = (a, b) => String(a.suite).localeCompare(String(b.suite)) || String(a.file || '').localeCompare(String(b.file || ''))
    || ((a.line || 0) - (b.line || 0)) || String(a.title).localeCompare(String(b.title));
  /** A test's words: its purpose (the first, in a flat list) or, with none, its name. */
  const label = (c) => c.purpose || Object.values(c.purposes || {})[0] || c.title;
  const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  /** 2026-10-16 -> "Oct 16" (read from the text: a date has no time zone to shift it). */
  const day = (iso) => { const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso || ''); return m ? `${MONTHS[+m[2] - 1]} ${+m[3]}` : String(iso || ''); };
  /** The report a regression check guards, in the reporter's words: "Reported Oct 16: “…” (source)". */
  const reportLine = (b) => `Reported ${day(b.reported)}: “${b.bug}”${b.source ? ` (${b.source})` : ''}`;
  const short = (sha) => (sha ? String(sha).slice(0, 7) : '');

  // ------------------------------------------------------------------ the part
  /** Open unless toggled: the track and its areas (and a suite) start open; features, tests and unlinked groups start
   *  folded. In Failing first every branch with a failure starts open too. */
  const defaultOpen = (n, view) => n.kind === 'track' || n.kind === 'area' || n.kind === 'suite'
    || (view === 'failing' && n.kind !== 'check' && n.state === 'fail');
  const isOpen = (n, open, view) => (open && Object.prototype.hasOwnProperty.call(open, n.id) ? !!open[n.id] : defaultOpen(n, view));

  /** Every distinct test under a node, once each: a test placed under two features (or a feature under two areas) is
   *  one test. The first placement is kept (its purpose is the one for that feature; `purposes` has them all). */
  function distinctChecks(root) {
    const seen = new Map();
    (function walk(n) {
      if (!n) return;
      if (n.kind === 'check') { if (!seen.has(n.id)) seen.set(n.id, n); return; }
      (n.children || []).forEach(walk);
    })(root);
    return [...seen.values()];
  }
  /** A group's state and counts from its distinct tests (the same rule as tree.py's roll-up). */
  function rollup(node, checks) {
    const states = checks.map((c) => c.state);
    node.state = ['fail', 'pass', 'notrun'].find((s) => states.includes(s)) || 'notests';
    node.total = checks.length;
    node.passed = states.filter((s) => s === 'pass').length;
    node.failed = states.filter((s) => s === 'fail').length;
    node.skipped = states.filter((s) => s === 'notrun').length;
    node.stale = checks.filter((c) => c.stale).length;
    node.suites = [...new Set(checks.map((c) => c.suite))];
    return node;
  }
  /** By suite / file: suite -> file -> test, built from the distinct tests (never from the folders on disk). */
  function suiteTree(root, suites) {
    const titles = Object.fromEntries((suites || []).map((s) => [s.id, s.title]));
    const groups = new Map();
    for (const c of distinctChecks(root)) {
      const files = groups.get(c.suite) || groups.set(c.suite, new Map()).get(c.suite);
      const file = c.file || '(no file)';
      (files.get(file) || files.set(file, []).get(file)).push(Object.assign({}, c, { purpose: label(c), also: [] }));
    }
    const order = (suites || []).map((s) => s.id).filter((id) => groups.has(id)).concat([...groups.keys()].filter((id) => !titles[id]));
    const out = { id: 'suites', kind: 'track', title: 'Every suite', children: [] };
    for (const id of order) {
      const files = [...groups.get(id).entries()].sort((a, b) => a[0].localeCompare(b[0]));
      const suite = { id: `suite:${id}`, kind: 'suite', title: titles[id] || id, children: files.map(([file, list]) => rollup(
        { id: `file:${id}:${file}`, kind: 'file', title: file, children: list.sort(bySuite) }, list)) };
      out.children.push(rollup(suite, [].concat(...files.map((f) => f[1]))));
    }
    return rollup(out, distinctChecks(root));
  }
  /** Failing first: the same tree, each level ordered fail → not run yet → pass → no tests (a copy; the doc is kept). */
  function failingFirst(n) {
    if (n.kind === 'check') return n;
    const kids = (n.children || []).map(failingFirst);
    kids.sort((a, b) => (RANK[a.state] ?? 9) - (RANK[b.state] ?? 9));
    return Object.assign({}, n, { children: kids });
  }

  /**
   * @typedef {Object} SpecTreeProps
   * @property {Object|null} root      vt-spec-tree/1 `root` (track -> area -> feature -> check); null: still reading
   * @property {'feature'|'flat'|'suite'|'failing'} [view='feature'] which view of the tests
   * @property {Array<{id:string,title:string}>} [suites] the doc's suites (By suite / file names them)
   * @property {string} [filter]       Flat: only tests whose words, name, feature, suite or file contain this
   * @property {'state'|'name'|'suite'} [sort='state'] Flat: the order
   * @property {Object<string, boolean>} [open] node id -> open, over the default (track and areas open)
   * @property {boolean} [busy]        a run is going: Re-run buttons are disabled
   * @property {boolean} [canRun=true] whether Re-run is offered at all (the hub serves no writes)
   * @property {string|null} [selected] the node the peek shows (its row is marked)
   * @property {string} [error]        why the tree could not be read
   */
  /** The feature tree: one row per node in Notion's anatomy, children under an open parent.
   *  @param {SpecTreeProps} props */
  VT.ui.specTree = ({ root = null, view = 'feature', suites = [], filter = '', sort = 'state', open = {}, busy = false, canRun = true,
    selected = null, error = '' } = {}) => {
    if (error) return `<p class="pg-p"><span class="unk pg-wrap" data-testid="vt-spec-error">The feature tree could not be read: ${esc(error)}</span></p>`;
    if (!root) return '<p class="faint pg-p" data-testid="vt-spec-reading">Reading the feature tree…</p>';
    const opts = { busy, canRun, selected };
    if (view === 'flat') {
      const all = distinctChecks(root);
      const q = String(filter || '').trim().toLowerCase();
      const hay = (c) => [c.title, c.id, c.suite, c.file, WORD[c.state], ...(c.features || []), ...Object.values(c.purposes || {})].join(' ').toLowerCase();
      const shown = (q ? all.filter((c) => hay(c).includes(q)) : all.slice()).sort((SORTS[sort] || SORTS.state)[1]);
      return `<div class="vst-flatbar"><input type="search" class="vst-filter" data-spec-filter data-testid="vt-spec-filter" value="${esc(filter)}" placeholder="Filter tests" aria-label="Filter tests" autocomplete="off" spellcheck="false">`
        + `<label class="vst-sort faint">Sort <select data-spec-sort data-testid="vt-spec-sort">${Object.entries(SORTS).map(([k, [name]]) => `<option value="${k}"${k === sort ? ' selected' : ''}>${esc(name)}</option>`).join('')}</select></label>`
        + `<span class="faint" data-testid="vt-spec-flat-count">${q ? `${shown.length} of ${all.length}` : all.length} tests</span></div>`
        + `<div class="vst vst-flat" role="list" aria-label="Every test" data-testid="vt-spec-tree" data-view="flat">${shown.map((c) => row(Object.assign({}, c, { purpose: label(c), also: [] }), 0, 0, false, opts, true)).join('')}</div>`;
    }
    const top = view === 'suite' ? suiteTree(root, suites) : view === 'failing' ? failingFirst(root) : root;
    const rows = [];
    const walk = (n, depth) => {
      const kids = n.children || [];
      const opened = kids.length > 0 && isOpen(n, open, view);
      rows.push(row(n, depth, kids.length, opened, opts));
      if (opened) kids.forEach((c) => walk(c, depth + 1));
    };
    walk(top, 0);
    return `<div class="vst" role="tree" aria-label="${view === 'suite' ? 'Tests by suite and file' : 'Feature tree'}" data-testid="vt-spec-tree" data-view="${esc(view)}">${rows.join('')}</div>`;
  };
  /**
   * @typedef {Object} SpecStateProps
   * @property {Object|null} spec the track file's spec block (vt state's; contract C 2), or null
   */
  /** What vt state counted for the track's tests, as the track file gives it (V-09): the release counts (each suite's
   *  latest clean run on the declared branch), "not measured" when there is none; the lane runs in their own box,
   *  styled apart and said "shown, never counted"; the release run's failing tests, folded. Nothing is summed here.
   *  @param {SpecStateProps} props */
  VT.ui.specState = ({ spec = null } = {}) => {
    if (!spec) return '';
    const s = spec, n = (v) => (typeof v === 'number' ? v : null);
    const when = (t) => (t ? ` · ${esc(ago(t))}` : '');
    // WHY null reads "not measured", never 0 (docs/VIEWS.md, "Rules every part follows"): no release run is no number
    const measured = n(s.pass) != null;
    const counts = (x) => `${x.pass} pass · ${x.fail || 0} fail${x.notrun ? ` · ${x.notrun} not run` : ''}`;
    const branch = s.branch ? `on ${esc(s.branch)}` : 'on the declared branch';
    const release = measured
      ? `<b data-testid="vt-spec-release-counts">${esc(counts(s))}</b><span class="faint">${s.sha ? ` · ${esc(short(s.sha))}` : ''}${when(s.t)}</span>`
      : `<span class="unk" data-testid="vt-spec-release-counts">not measured</span><span class="faint"> · no clean run ${branch} yet</span>`;
    const notests = n(s.notests) ? `<span class="faint" data-testid="vt-spec-notests"> · ${s.notests} feature${s.notests === 1 ? '' : 's'} with no test</span>` : '';
    // WHY its own box, dashed like "claimed", and the words "shown, never counted" (PEP 0011 §2.1): a lane run is off
    // the declared branch or on a dirty tree; the headline counts only clean runs on the branch
    const laneRuns = n(s.lane_runs) || 0;
    const lane = s.lane || laneRuns ? `<div class="vst-lane" data-testid="vt-spec-lane"><span class="pg-tag vst-lane-tag">lane runs</span>`
      + `<b>shown, never counted</b><span class="faint"> · ${laneRuns} lane run${laneRuns === 1 ? '' : 's'} since the last release run</span>`
      + `${s.lane ? `<span data-testid="vt-spec-lane-counts"> · latest per suite: ${esc(counts(s.lane))}<span class="faint">${s.lane.sha ? ` · ${esc(short(s.lane.sha))}` : ''}${when(s.lane.t)}</span></span>` : ''}</div>` : '';
    const failing = Array.isArray(s.failing) && s.failing.length
      ? `<details class="vst-failing" data-testid="vt-spec-failing"><summary>${s.failing.length} failing in the release run${s.failing.length >= 20 ? ' (the first 20)' : ''}</summary><ul>${s.failing.map((f) => `<li><span class="vst-dot fail" aria-hidden="true"></span><span class="ell" title="${esc(f.id)}">${esc(f.purpose || f.title || f.id)}</span>${f.purpose && f.title ? ` <small class="faint">${esc(f.title)}</small>` : ''}</li>`).join('')}</ul></details>` : '';
    return `<section class="vst-state" data-testid="vt-spec-state"><div class="vst-rel" data-testid="vt-spec-release"><span class="pg-tag">release</span><span class="faint">counted · clean runs ${branch}:</span> ${release}${notests}</div>${lane}${failing}</section>`;
  };
  /** The four health KPIs the Spec tab's head shows (PEP 0012 §2.2), in this order; their words and number format. */
  const HEALTH = [['main_green', 'Main green', 'percent'], ['red_broken', 'Broken', 'percent'], ['red_flaky_only', 'Flaky only', 'percent'],
    ['time_to_signal_min', 'Time to signal', 'min']];
  /**
   * @typedef {Object} SpecHealthProps
   * @property {Array<Object>} kpis the track file's kpis[] (vt state's); the Tests group's rows are read
   */
  /** The Spec tab head's health chips (V2; Zach, Oct 25: "working towards like 100% green at all times"): each the
   *  Tests group row's latest value and n as vt state counted them, "not measured" when null. Nothing is computed:
   *  data-value is the bundle's value as written.
   *  @param {SpecHealthProps} props */
  VT.ui.specHealth = ({ kpis = [] } = {}) => {
    const rows = Object.fromEntries((kpis || []).filter((k) => k && k.group === 'Tests').map((k) => [k.id, k]));
    const chips = HEALTH.map(([id, word, format]) => {
      const k = rows[id] || {};
      const l = k.latest || null;
      const value = l && typeof l.value === 'number' ? l.value : null;
      const shown = value == null ? null : format === 'percent' ? VT.fmtKpi(value, { format }) : VT.fmtMinutes(value);
      const target = typeof k.target === 'number' ? ` · target ${format === 'percent' ? VT.fmtKpi(k.target, { format }) : k.target}` : '';
      const exact = value != null && format === 'min' ? ` (${VT.exactMinutes(value)})` : '';
      const title = `${k.title || word}${value == null ? ': not measured (no counted point)' : `: ${shown}${exact}, n = ${l.n == null ? '?' : l.n}${l.t ? ` · ${l.t}` : ''}`}${target}`;
      return `<span class="vst-hchip${value == null ? ' unk' : ''}" data-testid="vt-spec-health-chip" data-kpi="${esc(id)}" data-value="${value == null ? '' : esc(String(l.value))}" data-n="${l && l.n != null ? esc(String(l.n)) : ''}" title="${esc(title)}">`
        + `<span class="faint">${esc(word)}</span> ${value == null ? '<i>not measured</i>' : `<b>${esc(shown)}</b><span class="faint">n=${esc(l.n == null ? '?' : l.n)}</span>`}</span>`;
    }).join('');
    return `<div class="vst-health" data-testid="vt-spec-health" aria-label="Test health on the release branch">${chips}</div>`;
  };
  /** The segmented control over the tree: the views, the current one pressed; History only when `history` (a control
   *  the bundle can't back is absent, never greyed). */
  VT.ui.specViews = (view = 'feature', { history = false } = {}) => `<div class="seg vst-views" role="group" aria-label="View the tests" data-testid="vt-spec-views">${VIEWS.filter(([id]) => id !== 'history' || history).map(([id, name]) =>
    `<button type="button" class="${id === view ? 'on' : ''}" data-act="specview" data-view="${id}" data-testid="vt-spec-view" aria-pressed="${id === view}">${esc(name)}</button>`).join('')}</div>`;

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
  /** "also under …": a row placed under more than one parent names the others (it is still one test or feature). */
  function alsoChip(n) {
    const also = n.also || [];
    if (!also.length) return '';
    const names = also.map((a) => a.label || a.title);
    return `<span class="vst-also" data-testid="vt-spec-also" title="${esc(`Also under ${also.map((a) => a.title).join(', ')}; counted once`)}">also under ${esc(names.join(', '))}</span>`;
  }
  function runButtons(suites, busy) {
    const what = esc(suites.join(', '));
    const off = busy ? ' disabled' : '';
    return `<button class="vst-run" data-act="specrun" data-mode="headless" data-suites="${esc(suites.join(','))}" data-testid="vt-spec-rerun"${off} title="Re-run ${what}${busy ? ' (a run is going)' : ''}" aria-label="Re-run ${what}">${RERUN}<span>Re-run</span></button>`
      + `<button class="vst-run vst-dbg" data-act="specrun" data-mode="debug" data-suites="${esc(suites.join(','))}" data-testid="vt-spec-rerun-debug"${off} title="Re-run ${what} with debug: a screenshot per check, video and a trace${busy ? ' (a run is going)' : ''}" aria-label="Re-run ${what} with debug">${DEBUG}<span>Debug</span></button>`;
  }
  function row(n, depth, nkids, opened, { busy, canRun, selected }, flat = false) {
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
      if (n.red_first && n.red_first.never_red) note += '<span class="vst-gap" data-testid="vt-spec-never-red" title="No run has seen this bug test fail, so nothing shows it catches the bug">never seen red</span>';
      if (flat && (n.features || []).length) note += `<span class="vst-feats" title="${esc(`Proves ${n.features.join(', ')}`)}">${esc(n.features.join(' · '))}</span>`;
    } else {
      title = esc(n.title);
    }
    const bugMark = kind === 'check' && n.bug
      ? `<span class="vst-bug" data-testid="vt-spec-bug" role="img" aria-label="Regression check for a reported bug" title="${esc(reportLine(n.bug))}">${BUG}</span>` : '';
    const bugs = kind === 'feature' && n.bugs && n.bugs.total
      ? `<span class="vst-bugs${n.bugs.failing ? ' fail' : ''}" data-testid="vt-spec-bugs" title="Reported bugs guarded by a regression check under this feature">${BUG}${n.bugs.total} ${n.bugs.total === 1 ? 'bug' : 'bugs'} · ${n.bugs.failing} still failing</span>` : '';
    const ran = lastRun(n);
    if (ran) note += `<span class="vst-ran" data-testid="vt-spec-stale" title="${esc(ran)}">${esc(ran)}</span>`;
    note += alsoChip(n);
    const suites = n.kind === 'check' ? [n.suite] : (n.suites || []);
    const run = canRun && suites.length ? runButtons(suites, busy) : '';
    const counts = kind === 'check'
      ? `<span class="vst-n vst-w ${esc(n.state)}">${esc(WORD[n.state] || n.state)}</span>`
      : `<span class="vst-n${n.failed ? ' fail' : ''}${n.total ? '' : ' vst-w'}" title="${n.passed} of ${n.total} tests passed${n.failed ? `, ${n.failed} failed` : ''}${n.skipped ? `, ${n.skipped} not run` : ''}">${n.total ? `${n.passed}/${n.total}` : esc(WORD[n.state] || '')}</span>`;
    const opens = kind === 'feature' || kind === 'check';
    const label = opens ? `<button class="vst-t" data-act="specopen" data-id="${esc(n.id)}" data-kind="${kind}" title="${esc(n.kind === 'check' ? (n.purpose || n.title) : n.title)} · open">${title}</button>`
      : `<button class="vst-t" data-act="specfold" data-id="${esc(n.id)}" title="${esc(n.description || n.title)}">${title}</button>`;
    const stateTitle = `${WORD[n.state] || n.state}${n.total ? ` · ${n.passed}/${n.total} passed` : ''}`;
    const role = flat ? 'role="listitem"' : `role="treeitem" aria-level="${depth + 1}"`;
    return `<div class="vst-row k-${kind}${selected === n.id ? ' sel' : ''}" ${role}${nkids ? ` aria-expanded="${opened}"` : ''} data-node="${esc(n.id)}" data-kind="${kind}" data-state="${esc(n.state)}" data-testid="vt-spec-row" style="--depth:${depth}">`
      + `${caret}${stateDot(n.state, stateTitle)}${bugMark}${label}${sub}${note}<span class="vst-sp"></span>${run}${bugs}${counts}</div>`;
  }

  // ------------------------------------------------------------------ the requirements (PEP 0019: spec items)
  /* Zach, 2026-10-29: "Each Specification has what? A ID, A Short Description of what it is... Must vs Shall... A
     longer Description, Tests, Tag with Important Level" and "we also want to be able to like sort thes in a bunch of
     different ways: By feature, Flat no sortation, By date added, Failing first". The verb carries the importance (shall
     = must, should = nice to have, deferred = future); every result is vt state's (PEP 0019 §4.1), never decided here.
     Shalls come first in a group, and the Future items fold at the bottom in every order. */
  const ORDERS = [['feature', 'By feature'], ['flat', 'Flat'], ['added', 'By date added'], ['failing', 'Failing first']];
  const RESULT_RANK = { fail: 0, unverified: 1, measured: 2, pass: 3, deferred: 4 };
  const RESULT_WORD = { pass: 'Pass', fail: 'Fail', unverified: 'Unverified', deferred: 'Future' };
  const VERIFY_WORD = { test: 'test', kpi: 'KPI', analysis: 'analysis', inspection: 'inspection', demonstration: 'demo' };
  /** Spec item ids in their numeric order (BB-010.2 before BB-010.10). */
  const byId = (a, b) => {
    const pa = String(a.id).split('.'), pb = String(b.id).split('.');
    for (let i = 0; i < Math.max(pa.length, pb.length); i++) {
      const x = pa[i], y = pb[i];
      if (x === y) continue;
      if (x == null) return -1;
      if (y == null) return 1;
      return /^\d+$/.test(x) && /^\d+$/.test(y) ? +x - +y : String(x).localeCompare(String(y));
    }
    return 0;
  };
  const shallFirst = (a, b) => (a.verb === b.verb ? 0 : a.verb === 'shall' ? -1 : 1);
  /** The items in one order, the Future (deferred) apart: {groups: [{key, title, items}], future: [...]} (pure). */
  function requirementsOrder(items, order) {
    const live = (items || []).filter((x) => x.status !== 'deferred' && x.result !== 'deferred');
    const future = (items || []).filter((x) => !live.includes(x)).sort(byId);
    let groups;
    if (order === 'feature') {
      const keys = [];
      for (const x of live.slice().sort(byId)) { const k = x.feature || ''; if (!keys.includes(k)) keys.push(k); }
      // an item with no feature sits last, under its own head
      keys.sort((a, b) => (a === '' ? 1 : b === '' ? -1 : byId({ id: a }, { id: b })));
      groups = keys.map((k) => ({ key: k, items: live.filter((x) => (x.feature || '') === k).sort((a, b) => shallFirst(a, b) || byId(a, b)) }));
    } else if (order === 'added') {
      groups = [{ key: null, items: live.slice().sort((a, b) => (Date.parse(b.added) - Date.parse(a.added)) || byId(a, b)) }];
    } else if (order === 'failing') {
      groups = [{ key: null, items: live.slice().sort((a, b) => ((RESULT_RANK[a.result] ?? 9) - (RESULT_RANK[b.result] ?? 9)) || shallFirst(a, b) || byId(a, b)) }];
    } else {
      groups = [{ key: null, items: live.slice().sort((a, b) => shallFirst(a, b) || byId(a, b)) }];
    }
    return { groups, future };
  }
  /** A number as a requirement's measured value says it. */
  const fmtValue = (v) => (typeof v !== 'number' || !isFinite(v) ? '—' : Math.abs(v) >= 100 ? String(Math.round(v)) : String(Math.round(v * 100) / 100));
  /** The result chip: vt state's result in one word, or a measured objective's value, unit and direction. */
  function resultChip(x, units) {
    if (x.result === 'measured') {
      const unit = x.kpi && units[x.kpi.id] ? ` ${units[x.kpi.id]}` : '';
      const dir = x.direction === 'minimize' ? '↓' : x.direction === 'maximize' ? '↑' : '';
      return `<span class="rq-res measured" data-testid="vt-req-result" title="${esc(`measured, ${x.direction === 'minimize' ? 'lower' : 'higher'} is better: ${x.why || ''}`)}">${esc(fmtValue(x.value))}${esc(unit)} ${dir}</span>`;
    }
    return `<span class="rq-res ${esc(x.result)}" data-testid="vt-req-result" title="${esc(x.why || '')}">${esc(RESULT_WORD[x.result] || x.result)}</span>`;
  }
  const isUrl = (v) => /^https?:\/\//i.test(String(v || ''));
  /** One source, as a small link: a feedback row opens it on the Feedback tab; a URL opens; a quote's words in its
   *  tooltip; a note or a paper by its reference, as written. */
  function sourceHtml(src, track) {
    const kind = src.kind || 'source';
    if (kind === 'feedback') {
      // a row with no title in the item (a person's row named by --source feedback:<id>) reads as it was filed
      const row = !src.title && VT.doc && VT.doc.issues ? (VT.doc.issues.items || []).find((x) => x.track === track && x.id === src.ref) : null;
      const text = src.title || (row && (row.observed || row.title)) || src.ref;
      return `<button type="button" class="rq-src fb" data-act="rqfeedback" data-id="${esc(src.ref)}" data-track="${esc(track)}" data-testid="vt-req-src" data-kind="feedback" title="Open feedback ${esc(src.ref)}${src.auto ? ' (this row became the item)' : ''}"><span class="rq-sk">feedback</span> ${esc(text)}</button>`;
    }
    if (kind === 'quote') {
      return `<span class="rq-src quote" tabindex="0" data-testid="vt-req-src" data-kind="quote" title="“${esc(src.text || '')}”${src.ref ? ` (${esc(src.ref)})` : ''}"><span class="rq-sk">quote</span> “…”</span>`;
    }
    if (isUrl(src.ref)) {
      let host = src.ref;
      try { host = new URL(src.ref).host; } catch (e) { /* keep as written */ }
      return `<a class="rq-src" href="${esc(src.ref)}" target="_blank" rel="noopener" data-testid="vt-req-src" data-kind="${esc(kind)}" title="${esc(src.ref)}"><span class="rq-sk">${esc(kind)}</span> ${esc(host)}</a>`;
    }
    return `<span class="rq-src" data-testid="vt-req-src" data-kind="${esc(kind)}"><span class="rq-sk">${esc(kind)}</span> ${esc(src.ref || src.text || '')}</span>`;
  }
  // ------------------------------------------------------------------ the page's writes (PEP 0019 G-4, PEP 0020)
  // Zach, 2026-10-30: "as a human I can do everything that AI can do, and that the AI can do everything the human can do".
  // Every verb of `vt spec` is here too: one act/spec each, by the CLI's own rule set (records.spec_plan), so the two can
  // never disagree. WHY in the list and not the data-ui peek: the Spec tab's list is this file's, and a form opens in place.
  const W = (VT.specWrite = VT.specWrite || { adding: null, editing: null, marking: null });
  W.reset = () => { W.adding = null; W.editing = null; W.marking = null; };
  const canWrite = () => !!(VT.B && VT.B.can && VT.B.can('edit'));
  const VERIFY = ['test', 'kpi', 'analysis', 'inspection', 'demonstration'];
  const selectOf = (name, values, chosen, label) => `<select class="rq-in small" data-rq="${name}" data-testid="vt-req-form-${name}" aria-label="${label}">${values.map((v) => `<option${v === chosen ? ' selected' : ''}>${v}</option>`).join('')}</select>`;
  /** The fields of a spec item, new or being edited: every one `vt spec` takes that a person types. */
  function reqForm(d, isNew) {
    return `<div class="rq-form" data-testid="vt-req-form">
      <textarea class="rq-in" data-rq="statement" data-testid="vt-req-form-statement" rows="2" aria-label="The requirement" placeholder="The … shall …">${esc(d.statement || '')}</textarea>
      <span class="rq-formrow">${selectOf('verb', ['shall', 'should'], d.verb, 'Importance')}${selectOf('verify', VERIFY, d.verify, 'Verified by')}
      <input class="rq-in small" data-rq="feature" data-testid="vt-req-form-feature" aria-label="Feature" placeholder="Feature (optional)" value="${esc(d.feature || '')}"></span>
      <textarea class="rq-in" data-rq="description" data-testid="vt-req-form-description" rows="1" aria-label="Longer description" placeholder="Longer description (optional)">${esc(d.description || '')}</textarea>
      <input class="rq-in" data-rq="tests" data-testid="vt-req-form-tests" aria-label="Tests" placeholder="Tests that verify it, space between (optional)" value="${esc(d.tests || '')}">
      <input class="rq-in" data-rq="kpi" data-testid="vt-req-form-kpi" aria-label="KPI" placeholder="KPI: lag < 5, or lag minimize (optional)" value="${esc(d.kpi || '')}">
      <input class="rq-in" data-rq="source" data-testid="vt-req-form-source" aria-label="Where it came from" placeholder="${isNew ? 'Where it came from: a quote, a URL, or a [[note]]' : 'Add a source (optional)'}" value="${esc(d.source || '')}">
      ${isNew ? `<span class="rq-formrow"><input class="rq-in small" data-rq="new_id" data-testid="vt-req-form-id" aria-label="Id" placeholder="Id (minted if empty)" value="${esc(d.new_id || '')}">
      <label class="rq-formrow"><input type="checkbox" data-rq="deferred" data-testid="vt-req-form-deferred"${d.deferred ? ' checked' : ''}> Future scope</label></span>` : ''}
      <span class="rq-formrow"><button type="button" class="btn small" data-act="rqsave" data-testid="vt-req-form-save">${isNew ? 'Add spec item' : 'Save'}</button>
      <button type="button" class="btn ghost small" data-act="rqcancel" data-testid="vt-req-form-cancel">Cancel</button></span></div>`;
  }
  /** What a person typed as a source, as `vt spec --source` takes it. */
  const sourceOf = (text) => {
    const t = String(text || '').trim();
    if (!t) return null;
    if (/^https?:\/\//i.test(t)) return `url:${t}`;
    if (/^\[\[/.test(t)) return `note:${t}`;
    return /^(feedback|note|quote|paper|url):/.test(t) ? t : `quote:${t}`;
  };
  const draftOf = (x) => ({ id: x.id, verb: x.verb, verify: x.verify, statement: x.statement, feature: x.feature || '', description: x.description || '',
    tests: (x.tests || []).filter((c) => c.from !== 'marker').map((c) => c.id).join(' '),
    kpi: x.kpi ? (x.kpi.op === 'between' ? `${x.kpi.id} between ${x.kpi.low} ${x.kpi.high}` : x.kpi.value != null ? `${x.kpi.id} ${x.kpi.op} ${x.kpi.value}` : `${x.kpi.id} ${x.kpi.op}`) : '', source: '' });
  const jumpTo = (id, kind, words) => `<button type="button" class="fb-jump" data-act="${kind === 'spec' ? 'rqjump' : 'rqfeedback'}" data-id="${esc(id)}" title="${esc(words || id)}">${esc(id)}</button>`;
  /** Repeats and conflicts on an item (PEP 0020), the same words as on a feedback row; a suggestion is only a maybe. */
  function reqMarks(x, writable) {
    const out = [];
    if (x.repeats) out.push(`<span class="fb-mark" data-testid="vt-req-repeats" title="Said on ${esc(x.repeats.dates.map((d) => String(d).slice(0, 10)).join(', '))}">said ${x.repeats.count} times</span>`);
    if (x.repeat_of) out.push(`<span class="fb-mark" data-testid="vt-req-repeat-of">repeat of ${jumpTo(x.repeat_of, 'spec')}</span>`);
    for (const c of x.conflicts || []) out.push(`<span class="fb-mark conflict" data-testid="vt-req-conflict" title="${esc(c.why || c.text || '')}">conflicts with ${jumpTo(c.id, c.kind, c.text)}</span>`);
    const maybe = (c, kind, word) => `<span class="fb-maybe" data-testid="vt-req-suggest" data-kind="${kind}" title="${esc(`Computed from the words, ${Math.round(c.score * 100)} % alike. Not a fact.`)}">maybe ${word} ${jumpTo(c.id, c.kind || 'spec', c.text)}`
      + (writable ? ` <button type="button" class="fb-yes" data-act="rqmark" data-kind="${kind}" data-a="${esc(x.id)}" data-b="${esc(c.id)}" data-testid="vt-req-suggest-yes">yes</button><button type="button" class="fb-yes" data-act="rqmark" data-kind="${kind}" data-a="${esc(x.id)}" data-b="${esc(c.id)}" data-clear="1" data-testid="vt-req-suggest-no">no</button>` : '') + '</span>';
    if (x.suggest) {
      for (const c of x.suggest.repeat_of || []) out.push(maybe(c, 'repeat', 'a repeat of'));
      for (const c of x.suggest.conflicts || []) out.push(maybe(c, 'conflict', 'in conflict with'));
    }
    return out.length ? `<div class="fb-marks rq-marks" data-testid="vt-req-marks">${out.join('')}</div>` : '';
  }
  /** Mark an item by hand: the same as an earlier one, or in conflict with an item or a feedback row. */
  function reqMarker(x, items, track) {
    const others = items.filter((y) => y.id !== x.id);
    const rows = (VT.doc && VT.doc.issues ? VT.doc.issues.items || [] : []).filter((y) => y.track === track);
    // WHY what is picked lives in W: a push redraws the list, and a pick must survive it
    const option = (id, words, kind) => `<option value="${esc(id)}"${(W.pick || {})[kind] === id ? ' selected' : ''}>${esc(id)} · ${esc(words)}</option>`;
    const clear = [...(x.repeat_of ? [['repeat', x.repeat_of]] : []), ...(x.conflicts || []).map((c) => ['conflict', c.id])].map(([kind, id]) =>
      `<button type="button" class="btn ghost small" data-act="rqmark" data-kind="${kind}" data-a="${esc(x.id)}" data-b="${esc(id)}" data-clear="1" data-testid="vt-req-mark-clear">Not a ${kind} of ${esc(id)}</button>`).join('');
    return `<div class="fb-picker rq-marker" data-testid="vt-req-marker" data-a="${esc(x.id)}">
      <label class="fb-pick-l"><span class="faint">Says the same as</span><select class="fb-pick" data-rq-mark="repeat" data-testid="vt-req-mark-repeat"><option value="">Pick an item…</option>${others.map((y) => option(y.id, y.statement, 'repeat')).join('')}</select></label>
      <span class="fb-pick-go"><button type="button" class="btn small" data-act="rqmarksave" data-kind="repeat" data-testid="vt-req-mark-repeat-save">Mark repeat</button></span>
      <label class="fb-pick-l"><span class="faint">Conflicts with</span><select class="fb-pick" data-rq-mark="conflict" data-testid="vt-req-mark-conflict"><option value="">Pick an item or a feedback row…</option>${others.map((y) => option(y.id, y.statement, 'conflict')).join('')}${rows.map((y) => option(y.id, y.observed || y.title, 'conflict')).join('')}</select></label>
      <span class="fb-pick-go"><button type="button" class="btn small" data-act="rqmarksave" data-kind="conflict" data-testid="vt-req-mark-conflict-save">Mark conflict</button></span>${clear}
      <button type="button" class="btn ghost small" data-act="rqmarkopen" data-id="${esc(x.id)}">Close</button></div>`;
  }
  /** One item's verbs, quiet, under its words. */
  const reqTools = (x) => `<div class="rq-tools" data-testid="vt-req-tools"><button type="button" class="fb-attach" data-act="rqedit" data-id="${esc(x.id)}" data-testid="vt-req-edit">Edit</button>`
    + (x.status === 'deferred' ? `<button type="button" class="fb-attach" data-act="rqstatus" data-do="activate" data-id="${esc(x.id)}" data-testid="vt-req-activate">Activate</button>`
      : `<button type="button" class="fb-attach" data-act="rqstatus" data-do="defer" data-id="${esc(x.id)}" data-testid="vt-req-defer">Defer</button>`)
    + `<button type="button" class="fb-attach" data-act="rqmarkopen" data-id="${esc(x.id)}" data-testid="vt-req-mark">Mark</button>`
    + `<button type="button" class="fb-attach" data-act="rqstatus" data-do="withdraw" data-id="${esc(x.id)}" data-testid="vt-req-withdraw">Withdraw</button></div>`;
  function reqRow(x, { track, units, hit, writable, items }) {
    if (W.editing && W.editing.id === x.id) return `<div class="rq-row rq-editing" role="listitem" id="vt-req-${esc(x.id)}" data-testid="vt-req-row" data-id="${esc(x.id)}" data-verb="${esc(x.verb)}" data-result="${esc(x.result)}"><span class="rq-id">${esc(x.id)}</span>${reqForm(W.editing, false)}</div>`;
    const tests = (x.tests || []).map((c) => `<li><span class="rq-tr ${esc(c.result)}">${esc(c.result === 'not_run' ? 'not run' : c.result)}</span> <code>${esc(c.id)}</code>${c.sha ? ` <span class="faint">at ${esc(short(c.sha))}</span>` : ''}${c.from === 'marker' ? ' <span class="faint">(@proves)</span>' : ''}</li>`).join('');
    const kpi = x.kpi ? `<li><span class="faint">KPI</span> <code>${esc(x.kpi.id)}</code> ${esc(x.kpi.op)}${x.kpi.op === 'between' ? ` ${esc(x.kpi.low)} and ${esc(x.kpi.high)}` : x.kpi.value != null ? ` ${esc(x.kpi.value)}` : ''}${units[x.kpi.id] ? ` ${esc(units[x.kpi.id])}` : ''} · latest ${esc(fmtValue(x.kpi.latest))}</li>` : '';
    const lint = (x.lint || []).map((l) => `<li class="rq-lint">${esc(l)}</li>`).join('');
    const more = tests || kpi || lint || x.description
      ? `<details class="rq-more" data-keep="rq:${esc(track)}:${esc(x.id)}"><summary>${[tests ? `${(x.tests || []).length} test${(x.tests || []).length === 1 ? '' : 's'}` : '', kpi ? 'KPI' : '', lint ? `${(x.lint || []).length} note${(x.lint || []).length === 1 ? '' : 's'}` : '', x.description ? 'description' : ''].filter(Boolean).join(' · ')}</summary>`
        + `${x.description ? `<p class="rq-desc">${esc(x.description)}</p>` : ''}<ul>${tests}${kpi}${lint}</ul></details>` : '';
    return `<div class="rq-row${hit === x.id ? ' hit' : ''}" role="listitem" id="vt-req-${esc(x.id)}" data-testid="vt-req-row" data-id="${esc(x.id)}" data-verb="${esc(x.verb)}" data-result="${esc(x.result)}" data-feature="${esc(x.feature || '')}" data-added="${esc(x.added || '')}">`
      + `<span class="rq-id">${esc(x.id)}</span>`
      + `<span class="rq-verb ${esc(x.verb)}" title="${x.verb === 'shall' ? 'Shall: must have, a gate' : 'Should: nice to have, an objective'}">${esc(String(x.verb).toUpperCase())}</span>`
      + `<div class="rq-main"><div class="rq-st">${esc(x.statement)}</div><div class="rq-why faint">${esc(x.why || '')}</div>`
      + `${(x.sources || []).length ? `<div class="rq-srcs" aria-label="Sources">${x.sources.map((src) => sourceHtml(src, track)).join('')}</div>` : '<div class="rq-srcs"><span class="rq-nosrc">no source</span></div>'}${reqMarks(x, writable)}${more}${writable ? reqTools(x) : ''}${writable && W.marking === x.id ? reqMarker(x, items, track) : ''}</div>`
      + `<span class="rq-vf" title="Verified by ${esc(x.verify)}">${esc(VERIFY_WORD[x.verify] || x.verify)}</span>${resultChip(x, units)}</div>`;
  }
  /**
   * @typedef {Object} RequirementsProps
   * @property {Object[]} items    the track file's spec_items (vt state's, in id order)
   * @property {Object} [score]    the track file's spec_score
   * @property {string} [order]    feature | flat | added | failing
   * @property {string} [track]    the track id (links)
   * @property {Object} [titles]   a feature id -> its title (the feature tree), for the group heads
   * @property {Object} [units]    a KPI id -> its unit
   * @property {string|null} [hit] the item a link asked for, marked
   */
  /** The Spec tab's Requirements: the head (the shall %), the four orders, the items. @param {RequirementsProps} props */
  VT.ui.requirements = ({ items = [], score = null, order = 'feature', track = '', titles = {}, units = {}, hit = null, writable = false, raw = null, withdrawn = [] } = {}) => {
    const s = score || {};
    const head = s.shall_total != null
      ? `<p class="rq-head" data-testid="vt-req-head"><b>${esc(s.shall_passing)} of ${esc(s.shall_total)} shalls pass${s.shall_pct != null ? ` · ${esc(s.shall_pct)} %` : ''}</b>`
        + `<span class="faint">${[s.shall_failing ? `${s.shall_failing} failing` : '', s.shall_unverified ? `${s.shall_unverified} unverified` : '',
          s.should_total ? `${s.should_total} should${s.should_total === 1 ? '' : 's'} (${s.should_passing} pass${s.should_objectives ? `, ${s.should_objectives} objective${s.should_objectives === 1 ? '' : 's'}` : ''})` : '',
          s.deferred ? `${s.deferred} future` : ''].filter(Boolean).map((x) => ` · ${esc(x)}`).join('')}</span></p>` : '';
    const seg = `<div class="seg rq-orders" role="group" aria-label="Order the requirements" data-testid="vt-req-orders">${ORDERS.map(([id, name]) =>
      `<button type="button" class="${id === order ? 'on' : ''}" data-act="rqorder" data-id="${id}" data-testid="vt-req-order" aria-pressed="${id === order}">${esc(name)}</button>`).join('')}</div>`;
    const { groups, future } = requirementsOrder(items, order);
    const ctx = { track, units, hit, writable, items };
    const body = groups.map((g) => {
      const list = `<div class="rq-list" role="list">${g.items.map((x) => reqRow(x, ctx)).join('')}</div>`;
      if (g.key === null) return list;
      const shalls = g.items.filter((x) => x.verb === 'shall');
      const pass = shalls.filter((x) => x.result === 'pass').length;
      const title = g.key ? titles[g.key] : null;
      return `<section class="rq-group" data-testid="vt-req-group" data-feature="${esc(g.key)}"><h3 class="rq-gh">${g.key ? `<span class="rq-gid">${esc(g.key)}</span>${title ? ` ${esc(title)}` : ''}` : 'No feature'}${shalls.length ? ` <span class="faint">· ${pass} of ${shalls.length} shall${shalls.length === 1 ? '' : 's'} pass</span>` : ''}</h3>${list}</section>`;
    }).join('');
    const fut = future.length ? `<details class="rq-future" data-keep="rq-future:${esc(track)}" data-testid="vt-req-future"${future.some((x) => x.id === hit) ? ' open' : ''}><summary>Future <span class="faint">· ${future.length} deferred, out of this iteration's set</span></summary><div class="rq-list" role="list">${future.map((x) => reqRow(x, ctx)).join('')}</div></details>` : '';
    const gone = writable && withdrawn.length ? `<details class="rq-future" data-keep="rq-gone:${esc(track)}" data-testid="vt-req-withdrawn"><summary>Withdrawn <span class="faint">· ${withdrawn.length}</span></summary><div class="rq-list" role="list">${withdrawn.map((x) => `<div class="rq-gone" role="listitem"><span class="rq-id">${esc(x.id)}</span> <span>${esc(x.statement)}</span> <button type="button" class="fb-attach" data-act="rqstatus" data-do="activate" data-id="${esc(x.id)}" data-testid="vt-req-restore">Put back</button></div>`).join('')}</div></details>` : '';
    return `<div class="rq" data-testid="vt-req" data-order="${esc(order)}">${rawLine(raw)}${head}${seg}${writable ? addBar() : ''}${body}${fut}${gone}</div>`;
  };
  /** New spec item: the button, or its form. */
  const addBar = () => (W.adding ? reqForm(W.adding, true) : '<div class="rq-addbar"><button type="button" class="btn small" data-act="rqnew" data-testid="vt-req-new">New spec item</button></div>');
  /** The plain file this list is, and what is wrong with it, naming the line (PEP 0020). */
  function rawLine(raw) {
    if (!raw || !raw.path) return '';
    const bad = (raw.problems || []).length ? `<div class="fb-problems" role="status" data-testid="vt-req-problems"><b>The raw file needs a look.</b> Nothing was lost: it stays as you left it.<ul>${raw.problems.map((p) => `<li data-line="${esc(p.line)}">line ${esc(p.line)}: ${esc(p.what)}</li>`).join('')}</ul></div>` : '';
    return `<div class="fb-head" data-testid="vt-req-raw"><span class="fb-raw">Raw file <code>${esc(raw.path)}</code> <button type="button" class="btn ghost small" data-act="copy" data-text="${esc(raw.path)}" data-what="the path" data-testid="vt-req-raw-copy">Copy path</button></span></div>${bad}`;
  }
  VT.ui.specParts = (part) => `<div class="seg vst-parts" role="group" aria-label="Requirements or tests" data-testid="vt-spec-parts">${[['req', 'Requirements'], ['tests', 'Tests']].map(([id, name]) =>
    `<button type="button" class="${id === part ? 'on' : ''}" data-act="specpart" data-id="${id}" data-testid="vt-spec-part-${id}" aria-pressed="${id === part}">${esc(name)}</button>`).join('')}</div>`;
  const NO_SPEC = (track) => `<div class="rq-empty" data-testid="vt-spec-empty"><p class="pg-p"><b>No spec yet.</b> A spec item says what is wanted and how it is verified, never how it is built: a <b>shall</b> is a gate (a test passes, a KPI in range), a <b>should</b> an objective, and each names where it came from.</p>
      <p class="pg-p faint">Add one with <code>vt spec ${esc(track)} add --shall "The … shall …" --verify test --source quote:"…"</code>, or turn a feedback row into one with <code>--from-feedback &lt;row&gt;</code>. A note that declares <code>vibe-spec</code> also shows its feature tree and tests here.</p></div>`;

  // ------------------------------------------------------------------ the tab
  // The feature tree is a file the bundle names (the track file's spec.tree ref, vt-spec-tree/1, written ahead of time
  // under producers/spec-<slug>/); the computing /spec/doc route is retired on vt serve (PEP 0011 §6). No ref, no tree.
  const treeRef = (track) => {
    const d = VT.B ? VT.B.track(track).data : null;
    return d && d.spec && d.spec.tree ? VT.B.ref(d.spec.tree) : null;
  };
  const docUrl = (track) => treeRef(track) || `#no-spec-tree:${track}`;
  /** A re-run is local and only where the bundle grants it: absent otherwise (docs/VIEWS.md, "Track · Spec"). */
  const canRerun = () => !!(VT.B && VT.B.can('rerun'));
  const STORE = 'vt-spec-open';
  let openByTrack = {};
  try { openByTrack = JSON.parse(localStorage.getItem(STORE) || '{}') || {}; } catch (e) { openByTrack = {}; }
  const saveOpen = () => { try { localStorage.setItem(STORE, JSON.stringify(openByTrack)); } catch (e) { /* private window */ } };
  // the view and the Flat sort are remembered (a per-viewer convenience); the filter lives only as long as the page
  const VIEW_STORE = 'vt-spec-view';
  let look = { view: 'feature', sort: 'state', part: 'req', order: 'feature' };
  try { look = Object.assign(look, JSON.parse(localStorage.getItem(VIEW_STORE) || '{}') || {}); } catch (e) { /* private window */ }
  if (!VIEWS.some(([id]) => id === look.view)) look.view = 'feature';
  if (!SORTS[look.sort]) look.sort = 'state';
  if (look.part !== 'tests') look.part = 'req';
  if (!ORDERS.some(([id]) => id === look.order)) look.order = 'feature';
  const saveLook = () => { try { localStorage.setItem(VIEW_STORE, JSON.stringify({ view: look.view, sort: look.sort, part: look.part, order: look.order })); } catch (e) { /* private window */ } };
  let hitItem = null;        // a spec item a link asked for (?item=, a feedback row's Became): scrolled to and marked once
  let filterText = '';
  let filterCaret = null;   // [start, end] while the filter had focus: a re-render puts the caret back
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
      + `<span class="vst-n${m.failed ? ' fail' : ''}">${m.passed || 0}/${r.items}</span><span class="faint">${esc(ago(r.t))} ${esc(where)}${r.mode === 'debug' ? ' · debug' : ''}${esc(stale)}</span>${problem}</span>`;
  }
  // ------------------------------------------------------------------ run status, from vt serve's processes
  // WHY the process registry and never the tree file (contract C 3): tree.json is written ahead of time and carries no
  // run block, so "is a run going" is live state only vt serve knows (GET processes, read by the run panel). Local
  // only: a bundle without the processes capability (an export) shows no run status, never a stale one.
  const LIVE_PROC = (p) => p && (p.state === 'running' || p.state === 'queued');
  // WHY 'spec-run' first (polish W-11): vt spec run registers its process as kind "spec-run" (vibetracks/spec/cli.py and
  // api.py); this read only "spec", so the tab never showed a run in progress or the last run. "spec" stays for records
  // an older vt wrote.
  const SPEC_KINDS = new Set(['spec-run', 'spec']);
  /** This track's processes as the run panel last read them (newest first), or null when the bundle shows none. */
  function procsOf(track) {
    if (!(VT.B && VT.B.can('processes')) || !VT.panel || typeof VT.panel.state !== 'function') return null;
    return (VT.panel.state().list || []).filter((p) => p && p.track === track && (!p.kind || SPEC_KINDS.has(p.kind)));
  }
  const procSecs = (p) => { const a = Date.parse(p.started_at || ''), b = p.ended_at ? Date.parse(p.ended_at) : Date.now(); return isNaN(a) || isNaN(b) ? null : Math.max(0, (b - a) / 1000); };
  function head(t, doc, busy) {
    const c = doc.counts || {};
    const root = doc.root || {};
    const h = doc.head || {};
    const procs = procsOf(t.id) || [];
    const cur = procs.find(LIVE_PROC);
    const last = procs.find((p) => !LIVE_PROC(p) && p.ended_at);
    let status = '';
    if (busy) {
      const mode = posted[t.id] && posted[t.id].mode;
      const what = cur ? (cur.label || 'a run') : (posted[t.id] ? posted[t.id].suites.join(', ') : 'a run');
      const secs = cur ? procSecs(cur) : null;
      status = `<span class="vst-busy" data-testid="vt-spec-busy" role="status"><i></i>Running ${esc(what)}${mode === 'debug' ? ' with debug' : ''}${secs != null ? ` · ${Math.round(secs)} s` : ''}</span>`;
    } else if (last) {
      const secs = procSecs(last);
      status = `<span class="faint" data-testid="vt-spec-last">Last run from here: ${esc(last.label || last.id)}, ${esc(last.state)}${secs != null ? ` in ${Math.round(secs)} s` : ''} · ${esc(ago(last.ended_at))}</span>`;
    }
    const writable = canRerun();
    // WHY "latest run of each suite": the tree's states are each suite's newest run, release or lane; the counted
    // numbers are vt state's release counts above it (VT.ui.specState), never these
    return `<section class="vst-head" data-testid="vt-spec-head">
      <div class="vst-sum">${stateDot(root.state, WORD[root.state])}<span class="faint">Tree · latest run of each suite, release or lane:</span><b data-testid="vt-spec-total">${c.passed || 0} of ${c.checks || 0} tests pass</b>
        <span class="faint">${c.failed ? `${c.failed} failing · ` : ''}${c.features_with_checks || 0} of ${c.features || 0} features have tests · ${c.unlinked || 0} unlinked${c.bugs ? ` · ${c.bugs} ${c.bugs === 1 ? 'bug' : 'bugs'} guarded, ${c.bugs_failing || 0} still failing` : ''}${c.bug_tests_never_red ? ` · <span data-testid="vt-spec-never-red-count" title="Bug tests no run has seen fail: nothing shows they catch their bug yet">${c.bug_tests_never_red} bug ${c.bug_tests_never_red === 1 ? 'test' : 'tests'} never seen red</span>` : ''}${c.bug_tests_changed_with_fix ? ` · ${c.bug_tests_changed_with_fix} changed with the fix` : ''}</span>
        <span class="vst-sp"></span>
        <span class="vst-headsha faint" data-testid="vt-spec-headsha" title="${esc(h.sha || '')}">HEAD ${esc(short(h.sha))}${h.dirty ? ' + dirty' : ''}${h.branch ? ` · ${esc(h.branch)}` : ''}</span>
        ${writable ? `<button class="btn vst-runall" data-act="specrun" data-mode="headless" data-suites="all" data-testid="vt-spec-rerun-all" ${busy ? 'disabled' : ''}>${RERUN}Re-run all</button>`
          + `<button class="btn vst-runall" data-act="specrun" data-mode="debug" data-suites="all" data-testid="vt-spec-rerun-all-debug" ${busy ? 'disabled' : ''} title="Re-run every suite with debug: a screenshot per check, video and a trace">${DEBUG}With debug</button>` : ''}</div>
      <div class="vst-suites">${(doc.suites || []).map((s) => suiteChip(s, h)).join('')}</div>
      ${status ? `<div class="vst-status">${status}</div>` : ''}
      ${(doc.problems || []).length ? `<ul class="vst-problems" data-testid="vt-spec-problems">${doc.problems.map((p) => `<li>${esc(VT.B.problemText(p))}</li>`).join('')}</ul>` : ''}
    </section>`;
  }

  /** A run is going: vt serve's processes say so, or this page posted one they have not shown yet (until they show it
   *  ending). */
  function busyOf(t) {
    const p = posted[t.id];
    const procs = procsOf(t.id) || [];
    if (procs.some(LIVE_PROC)) { if (p) p.seen = true; return true; }
    if (!p) return false;
    const last = procs.find((x) => !LIVE_PROC(x) && x.ended_at);
    const ended = last && Date.parse(last.ended_at) >= p.at - 2000;
    // WHY 20 s: a post that never shows up as a run (refused, or a read lost in between) must not spin forever
    if (p.seen || ended || Date.now() - p.at > 20000) { delete posted[t.id]; return false; }
    return true;
  }

  VT.spec = {
    /** Whether this track has the tab: its file's spec block is non-null (vt state writes one whenever the note
     *  declares vibe-spec, contract C 2; null only when it declares none). */
    declares(trackId) {
      const d = VT.B ? VT.B.track(trackId).data : null;
      return !!(d && d.spec);
    },
    /** The tab's note in the tab list: vt state's release passed / total, or "not measured" with no release run. */
    note(trackId) {
      const d = VT.B ? VT.B.track(trackId).data : null;
      // PEP 0019: with spec items, the shalls passing (the Requirements lead the tab); else the release tests
      const score = d && d.spec_score;
      if (score && score.shall_total) return `${score.shall_passing}/${score.shall_total}`;
      const s = d && d.spec;
      if (!s) return null;
      return typeof s.pass === 'number' ? `${s.pass}/${s.pass + (s.fail || 0) + (s.notrun || 0)}` : 'not measured';
    },
    tab(t) {
      // a link may ask for a view (the Tests KPI drill-down opens History: ?tab=spec&view=history); taken once, then the
      // URL forgets it so the segmented control decides again
      const asked = VT.route && VT.route.query ? VT.route.query.view : null;
      if (asked && VIEWS.some(([id]) => id === asked)) {
        look.view = asked;
        look.part = 'tests';
        saveLook();
        delete VT.route.query.view;
        try { window.history.replaceState(null, '', `#/track/${encodeURIComponent(t.id)}?tab=spec`); } catch (e) { /* file:// */ }
      }
      const file = VT.B.track(t.id).data || {};
      const spec = file.spec || null;
      const items = file.spec_items || [];
      // a link may name a spec item (?item=BB-010.2, a feedback row's Became): the Requirements open on it, once
      const askedItem = VT.route && VT.route.query ? VT.route.query.item : null;
      if (askedItem) {
        hitItem = askedItem;
        look.part = 'req';
        delete VT.route.query.item;
        try { window.history.replaceState(null, '', `#/track/${encodeURIComponent(t.id)}?tab=spec`); } catch (e) { /* file:// */ }
      }
      const hasTests = !!spec || !!(VT.specHistory && VT.specHistory.ref(t.id));
      const canSay = canWrite();
      const raw = file.raw_files ? file.raw_files.spec : null;
      const withdrawn = file.spec_withdrawn || [];
      if (!items.length && !hasTests) return `<div class="vst-tab" data-testid="vt-spec-tab" data-part="none">${NO_SPEC(t.id)}${canSay ? addBar() : ''}${rawLine(raw)}</div>`;
      // WHY Requirements lead when the track has spec items (PEP 0019 §6): the spec is what is wanted; the tests are
      // how it is verified, one switch away
      const part = items.length && (look.part !== 'tests' || !hasTests) ? 'req' : 'tests';
      const parts = items.length && hasTests ? VT.ui.specParts(part) : '';
      if (part === 'req') {
        const treeDoc = treeRef(t.id) ? VT.load(docUrl(t.id), 10000).data : null;
        const titles = {};
        for (const x of items) if (x.feature && treeDoc && !(x.feature in titles)) { const n = find(treeDoc.root, `feature:${x.feature}`); if (n) titles[x.feature] = n.title; }
        const units = Object.fromEntries((file.kpis || []).filter((k) => k && k.unit).map((k) => [k.id, k.unit]));
        return `<div class="vst-tab" data-testid="vt-spec-tab" data-part="req">${parts}${VT.ui.requirements({ items, score: file.spec_score, order: look.order, track: t.id, titles, units, hit: hitItem, writable: canSay, raw, withdrawn })}</div>`;
      }
      // the head: the release counts, then the health chips (the Tests group's counted rows), in every view
      const state = parts + VT.ui.specState({ spec }) + (spec ? VT.ui.specHealth({ kpis: file.kpis }) : '');
      // History reads the grid the bundle names (spec.history), with or without a feature tree (PEP 0012 §4)
      const history = !!(VT.specHistory && VT.specHistory.ref(t.id));
      const view = look.view === 'history' && !history ? 'feature' : look.view;
      if (view === 'history') {
        return `<div class="vst-tab" data-testid="vt-spec-tab" data-view="history">${state}${VT.ui.specViews(view, { history })}${VT.specHistory.view(t.id)}</div>`;
      }
      if (!treeRef(t.id)) {
        return `<div class="vst-tab" data-testid="vt-spec-tab">${state}${history ? VT.ui.specViews(view, { history }) : ''}<p class="faint pg-p" data-testid="vt-spec-notree">This bundle names no feature tree for the track yet (the spec results' tree.json).</p></div>`;
      }
      const e = VT.load(docUrl(t.id), 10000);
      const doc = e.data;
      const busy = busyOf(t);
      const open = openByTrack[t.id] || {};
      const peek = VT.peek ? VT.peek.state().stack : [];
      const selected = peek.length ? (peek[peek.length - 1].type === 'feature' ? `feature:${peek[peek.length - 1].id}` : peek[peek.length - 1].id) : null;
      if (!doc) return `<div class="vst-tab" data-testid="vt-spec-tab">${state}${VT.ui.specTree({ error: e.error || '' })}</div>`;
      const writable = canRerun();
      return `<div class="vst-tab" data-testid="vt-spec-tab" data-busy="${busy ? 1 : 0}" data-head="${esc(short((doc.head || {}).sha))}" data-view="${esc(view)}">${state}${head(t, doc, busy)}
        ${VT.ui.specViews(view, { history })}
        ${VT.ui.specTree({ root: doc.root, view, suites: doc.suites, filter: filterText, sort: look.sort, open, busy, canRun: writable, selected })}
        <p class="pg-note">Derived, never typed: features are the track's feature notes, tests link to them by a marker beside the test with its purpose (<code>@proves</code>, a story's <code>parameters.proves</code>, a harness's <code>PROVES</code>), and every state is the suite's latest run · results <span title="${esc(doc.results)}">${esc(String(doc.results).split('/').slice(-2).join('/'))}</span> · tree read ${esc(ago(doc.generated_at))}</p></div>`;
    },
    after(main, t) {
      clearTimeout(pollTimer);
      if (hitItem) {
        const row = main.querySelector(`.rq-row[data-id="${CSS.escape(hitItem)}"]`);
        hitItem = null;
        if (row) { row.scrollIntoView({ block: 'center' }); row.setAttribute('tabindex', '-1'); row.focus({ preventScroll: true }); }
      }
      if (busyOf(t)) {
        // WHY a 2 s re-read while busy: "re-run, see it turn red or green" should land within a poll of the run's end
        pollTimer = setTimeout(() => { VT.invalidate(docUrl(t.id)); VT.render(); }, 2000);
      }
      if (focusId) {
        const el = main.querySelector(`.vst-row[data-node="${CSS.escape(focusId)}"] .vst-t`);
        if (el && document.activeElement !== el) el.focus({ preventScroll: true });
      }
      if (filterCaret) {
        // WHY: the page re-renders every 10 s and on each keystroke; typing must not lose the field or the caret
        const input = main.querySelector('[data-spec-filter]');
        if (input && document.activeElement !== input) { input.focus({ preventScroll: true }); input.setSelectionRange(filterCaret[0], filterCaret[1]); }
      }
    },
    find, findCheck, docUrl, WORD, distinctChecks, VIEWS,
    /** The test peek's body (a pure part, for Storybook): purpose, result, red first, and what the run kept. */
    checkBody: (c, track, results) => checkBody(c, track, results),
    view: () => look.view,
    look: () => Object.assign({}, look),
    requirementsOrder, ORDERS,
  };

  // ------------------------------------------------------------------ actions
  const trackOfRoute = () => (VT.route && VT.route.name === 'track' ? VT.route.id : null);
  function relate(kind, a, b, clear) {
    const track = trackOfRoute();
    if (!track || !canWrite()) return;
    VT.B.act('relation', Object.assign({ track, kind, a, b }, clear ? { clear: true } : {})).then((answer) => {
      if (!answer.ok) VT.toast(`Not saved: ${(answer.body && answer.body.error) || 'HTTP ' + answer.status}`);
      else if (VT.refresh) VT.refresh();
    });
  }
  // typing in a spec form: delegated, so a re-render never drops it
  document.addEventListener('input', (ev) => { const k = ev.target && ev.target.dataset ? ev.target.dataset.rq : null; const d = W.editing || W.adding; if (k && d) d[k] = ev.target.value; });
  document.addEventListener('change', (ev) => {
    const data = ev.target && ev.target.dataset ? ev.target.dataset : {};
    const d = W.editing || W.adding;
    if (data.rq && d) d[data.rq] = ev.target.type === 'checkbox' ? ev.target.checked : ev.target.value;
    if (data.rqMark) W.pick = Object.assign(W.pick || {}, { [data.rqMark]: ev.target.value });
  });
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
    specpart(el) { look.part = el.dataset.id === 'tests' ? 'tests' : 'req'; saveLook(); return true; },
    rqorder(el) {
      if (!ORDERS.some(([id]) => id === el.dataset.id)) return false;
      look.order = el.dataset.id;
      saveLook();
      return true;
    },
    /** A spec item a mark names: that item, here. */
    rqjump(el) {
      const r = VT.route;
      if (!r || r.name !== 'track') return false;
      r.query = { tab: 'spec', item: el.dataset.id };
      return true;
    },
    rqnew() { W.adding = { verb: 'shall', verify: 'test', statement: '', feature: '', description: '', tests: '', kpi: '', source: '' }; W.editing = null; W.focus = true; return true; },
    rqedit(el) {
      const d = VT.B.track(trackOfRoute()).data;
      const x = ((d && d.spec_items) || []).find((y) => y.id === el.dataset.id);
      if (!x) return false;
      W.editing = draftOf(x); W.adding = null; W.focus = true;
      return true;
    },
    rqcancel() { W.adding = null; W.editing = null; return true; },
    /** New or edited: only what changed goes in an edit. vt serve answers with the CLI's own refusal, shown as it is. */
    rqsave() {
      const track = trackOfRoute();
      const d = W.editing || W.adding;
      if (!track || !d || !canWrite()) return false;
      const body = { track, action: W.editing ? 'edit' : 'add' };
      if (W.editing) {
        const was = draftOf(((VT.B.track(track).data || {}).spec_items || []).find((y) => y.id === d.id) || {});
        body.id = d.id;
        for (const k of ['statement', 'verb', 'verify', 'feature', 'description']) if (d[k] !== was[k]) body[k] = d[k];
        if (d.tests !== was.tests) body.tests = d.tests.split(/\s+/).filter(Boolean);
        if (d.kpi !== was.kpi) body.kpi = d.kpi;
      } else {
        Object.assign(body, { statement: d.statement, verb: d.verb, verify: d.verify });
        if (d.feature) body.feature = d.feature;
        if (d.description) body.description = d.description;
        if (d.tests.trim()) body.tests = d.tests.split(/\s+/).filter(Boolean);
        if (d.kpi.trim()) body.kpi = d.kpi;
        if (d.new_id) body.new_id = d.new_id;
        if (d.deferred) body.deferred = true;
      }
      const source = sourceOf(d.source);
      if (source) body.sources = [source];
      VT.B.act('spec', body).then((answer) => {
        if (!answer.ok) { VT.toast(`Not saved: ${(answer.body && answer.body.error) || 'HTTP ' + answer.status}`); return; }
        W.adding = null; W.editing = null;
        VT.toast(`Saved ${answer.body.item}`);
        if (VT.refresh) VT.refresh();
        VT.render();
      });
      return false;
    },
    /** Defer, activate, withdraw: one act/spec each. */
    rqstatus(el) {
      const track = trackOfRoute();
      if (!track || !canWrite()) return false;
      VT.B.act('spec', { track, action: el.dataset.do, id: el.dataset.id }).then((answer) => {
        if (!answer.ok) VT.toast(`Not saved: ${(answer.body && answer.body.error) || 'HTTP ' + answer.status}`);
        else if (VT.refresh) VT.refresh();
      });
      return false;
    },
    rqmarkopen(el) { W.marking = W.marking === el.dataset.id ? null : el.dataset.id; return true; },
    rqmark(el) { relate(el.dataset.kind, el.dataset.a, el.dataset.b, el.dataset.clear === '1'); return false; },
    rqmarksave(el) {
      const box = el.closest('[data-testid="vt-req-marker"]');
      const pick = (W.pick || {})[el.dataset.kind];
      if (!box || !pick) { VT.toast('Pick the other one first.'); return false; }
      relate(el.dataset.kind, box.dataset.a, pick, false);
      W.marking = null; W.pick = {};
      return true;
    },
    /** A requirement's feedback source: the Feedback tab, on that row. */
    rqfeedback(el) {
      const r = VT.route;
      if (!r || r.name !== 'track') return false;
      r.query = { tab: 'feedback', row: el.dataset.id };
      try { window.history.replaceState(null, '', `#/track/${encodeURIComponent(r.id)}?tab=feedback&row=${encodeURIComponent(el.dataset.id)}`); } catch (e) { /* file:// */ }
      return true;
    },
    specview(el) {
      if (!VIEWS.some(([id]) => id === el.dataset.view)) return false;
      look.view = el.dataset.view;
      saveLook();
      return true;
    },
    specrun(el) {
      const track = trackOfRoute();
      if (!track || el.disabled) return false;
      const raw = el.dataset.suites || 'all';
      const suites = raw === 'all' ? 'all' : raw.split(',').filter(Boolean);
      const mode = el.dataset.mode === 'debug' ? 'debug' : 'headless';
      posted[track] = { at: Date.now(), seen: false, suites: raw === 'all' ? ['every suite'] : suites, mode };
      el.disabled = true;
      // the panel opens on the run's start with its results in front (panel.js; VS Code's openOnTestStart)
      if (VT.panel) VT.panel.runStarting();
      // act/rerun: ids only, checked by vt serve against the note's vibe-spec (it never carries a command)
      VT.B.act('rerun', { track, suite: suites, target: 'lane', mode })
        .then((a) => {
          const body = a.body || {};
          if (VT.panel) VT.panel.runStarted(a.ok && body.run ? { process: body.run.process } : { error: body.error || `HTTP ${a.status}` });
          if (a.status === 409) { VT.toast && VT.toast(`A run is already going: ${body.error || ''}`); }
          else if (!a.ok) { delete posted[track]; VT.toast && VT.toast(`Re-run refused: ${body.error || 'HTTP ' + a.status}`); }
        })
        .catch((err) => { if (VT.panel) VT.panel.runStarted({ error: String(err) }); delete posted[track]; VT.toast && VT.toast(`Re-run failed: ${err && err.message ? err.message : err}`); })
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
    if (!(ev.target && ev.target.matches && ev.target.matches('[data-spec-filter]'))) filterCaret = null;
  });
  // Flat: the filter and the sort (outside the click actions: they are fields)
  document.addEventListener('input', (ev) => {
    if (!ev.target.matches || !ev.target.matches('[data-spec-filter]')) return;
    filterText = ev.target.value;
    filterCaret = [ev.target.selectionStart, ev.target.selectionEnd];
    VT.render();
  });
  // leaving the field (a click elsewhere, Esc) ends the caret's hold, so a later re-render never takes focus back
  document.addEventListener('pointerdown', (ev) => { if (!(ev.target.matches && ev.target.matches('[data-spec-filter]'))) filterCaret = null; }, true);
  document.addEventListener('keydown', (ev) => { if (ev.key === 'Escape' || ev.key === 'Tab') filterCaret = null; }, true);
  document.addEventListener('change', (ev) => {
    if (!ev.target.matches || !ev.target.matches('[data-spec-sort]') || !SORTS[ev.target.value]) return;
    look.sort = ev.target.value;
    saveLook();
    VT.render();
  });

  // ------------------------------------------------------------------ the side peek
  function testLine(c, withPurpose) {
    const where = c.file ? `${c.file}${c.line ? ':' + c.line : ''}` : '';
    return `<button class="vsp-test" data-peek-check="${esc(c.id)}" data-testid="vt-spec-peek-test">${stateDot(c.state)}<span class="vsp-tx">`
      + `${c.bug ? `<span class="vsp-bug-line" data-testid="vt-spec-peek-bug-line">${BUG}${esc(reportLine(c.bug))}</span>` : ''}`
      + `${withPurpose ? `<span class="vsp-purpose">${c.purpose ? esc(c.purpose) : '<i class="vst-gap">no purpose in words</i>'}</span>` : ''}`
      + `<span class="vsp-meta">${esc(c.title)} · ${esc(c.suite)}${where ? ` · ${esc(where)}` : ''} · ${esc(WORD[c.state] || c.state)}${c.run_id ? ` · ran on ${esc(short(c.sha))}${c.stale ? ', before the latest change' : ''}` : ''}`
      + `${c.red_first && c.red_first.never_red ? ' · <span class="vst-gap">never seen red</span>' : ''}${c.red_first && c.red_first.changed_with_fix ? ' · <span class="vst-gap">test changed with the fix</span>' : ''}</span></span></button>`;
  }
  /** A bug test's red-first record (vibetracks/spec/history.py): never seen red, or red on X then green on Y, and a
   *  warning when the test file changed between the two. A note, never a state. */
  function redFirst(c) {
    const r = c.red_first;
    if (!r) return '';
    const stamp = (s) => `${esc(short(s.sha))}${s.dirty ? ' + dirty' : ''} (${esc(ago(s.t))})`;
    const parts = [];
    if (r.never_red) parts.push('<p class="vsp-warn" data-testid="vt-spec-peek-never-red"><b>Never seen red.</b> No run has seen this bug test fail, so nothing shows it catches the bug. Run it on the commit before the fix and keep the red.</p>');
    else parts.push(`<p class="vsp-red" data-testid="vt-spec-peek-red-first">Red first on ${stamp(r.first_red)}${r.first_green ? ` · first green on ${stamp(r.first_green)}` : ' · not green yet'}</p>`);
    if (r.changed_with_fix) parts.push('<p class="vsp-warn" data-testid="vt-spec-peek-changed">Test changed with the fix — check it wasn\'t weakened: the test file differs between its first red and its first green.</p>');
    return parts.join('');
  }
  const artifactUrl = (track, source) => `../spec/artifact?track=${encodeURIComponent(track)}&path=${encodeURIComponent(source)}`;
  /** What the test left behind in its run (vibetracks/spec/artifacts.py): images and video in VT.media's grid (the
   *  lightbox opens from it), text logs folded, a Playwright trace as a download plus the command that opens it
   *  locally, and links. */
  function artifactsBody(c, track, results) {
    const files = c.attachments || [];
    const links = c.links || [];
    if (!files.length && !links.length) {
      return c.run_id ? `<p class="faint vsp-none" data-testid="vt-spec-peek-no-artifacts">${c.mode === 'debug' ? 'This debug run kept nothing for this test.' : 'Nothing kept in this run. Re-run with debug for screenshots, video and a trace.'}</p>` : '';
    }
    const visual = files.filter((a) => /^(image|video)\//.test(a.type));
    const media = visual.map((a) => ({ kind: a.type.split('/')[0], url: artifactUrl(track, a.source), caption: a.name }));
    const logs = files.filter((a) => /^text\//.test(a.type));
    const traces = files.filter((a) => /trace/i.test(a.name) && /\.zip$/i.test(a.source));
    const others = files.filter((a) => !visual.includes(a) && !logs.includes(a) && !traces.includes(a));
    const host = (url) => { try { return new URL(url).hostname; } catch (e) { return ''; } };
    const where = (a) => `${String(results || '').replace(/\/$/, '')}/artifacts/${a.source}`;
    return `<h3 class="vsp-h3">From this run <span class="faint">· ${esc(c.mode === 'debug' ? 'a debug run' : 'a headless run')}</span></h3>
      <div class="vsp-art" data-testid="vt-spec-peek-artifacts">
      ${media.length && VT.media ? `<div data-testid="vt-spec-peek-media">${VT.media.thumbs(media, { size: 148, max: 12 })}</div>` : ''}
      ${logs.map((a) => `<details class="vsp-log" data-testid="vt-spec-peek-log"><summary>${esc(a.name)}</summary><pre data-src="${esc(artifactUrl(track, a.source))}">Reading…</pre></details>`).join('')}
      ${traces.map((a) => `<div class="vsp-trace" data-testid="vt-spec-peek-trace"><a href="${esc(artifactUrl(track, a.source))}" download data-testid="vt-spec-peek-trace-link">Download the Playwright trace</a>
        <span class="faint">Open it locally (it never leaves this machine):</span><code data-testid="vt-spec-peek-trace-cmd">npx playwright show-trace ${esc(where(a))}</code></div>`).join('')}
      ${others.map((a) => `<p class="vsp-file"><a href="${esc(artifactUrl(track, a.source))}" download>${esc(a.name)}</a> <span class="faint">${esc(a.type)}</span></p>`).join('')}
      ${links.length ? `<ul class="vsp-links" data-testid="vt-spec-peek-links">${links.map((l) => `<li><a href="${esc(l.url)}" target="_blank" rel="noopener noreferrer" data-testid="vt-spec-peek-link">${esc(l.name)}</a> <span class="faint">${esc(l.type && l.type !== 'link' ? l.type : host(l.url))}</span></li>`).join('')}</ul>` : ''}
      </div>`;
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
  function checkBody(c, track, results) {
    const purposes = Object.entries(c.purposes || {});
    const unpurposed = (c.features || []).filter((f) => !(c.purposes || {})[f]);
    const where = c.file ? `${c.file}${c.line ? ':' + c.line : ''}` : '(no file)';
    const reports = Object.entries(c.bugs || {});
    return `<article class="vsp" data-testid="vt-spec-peek-check">
      ${reports.map(([f, b]) => `<p class="vsp-bug" data-testid="vt-spec-peek-bug">${BUG}<span><span class="vst-id">${esc(f)}</span>${esc(reportLine(b))}</span></p>`).join('')}
      ${redFirst(c)}
      ${purposes.length ? purposes.map(([f, p]) => `<p class="vsp-intent" data-testid="vt-spec-peek-purpose"><span class="vst-id">${esc(f)}</span>${esc(p)}</p>`).join('') : '<p class="vsp-intent faint">No purpose: no marker links this test to a feature.</p>'}
      ${unpurposed.map((f) => `<p class="vsp-intent faint"><span class="vst-id">${esc(f)}</span>linked with no purpose in words</p>`).join('')}
      <div class="vsp-kick">${stateDot(c.state)}<b data-testid="vt-spec-peek-state">${esc(WORD[c.state] || c.state)}</b><span class="faint">${esc(c.title)}</span></div>
      <p class="vsp-where"><code data-testid="vt-spec-peek-where">${esc(where)}</code> · ${esc(c.suite)}${c.duration_s != null ? ` · ${esc(c.duration_s)} s` : ''}</p>
      ${c.message ? `<pre class="vsp-msg" data-testid="vt-spec-peek-message">${esc(c.message)}</pre>` : ''}
      <p class="vsp-run faint" data-testid="vt-spec-peek-run">Run ${esc(c.run_id || '—')} · HEAD ${esc(short(c.sha))}${c.dirty ? ' + dirty' : ''} · ${esc(ago(c.run_t))}${c.stale ? ' · ran before the latest change to this file' : ''}
        ${c.run_id ? ` · <a href="../spec/log?track=${encodeURIComponent(track)}&run=${encodeURIComponent(c.run_id)}" target="_blank" rel="noopener">the run's log</a>` : ''}</p>
      ${artifactsBody(c, track, results)}</article>`;
  }
  /** A folded log is read when it is unfolded, and shown as text (never rendered). */
  function readLog(details) {
    const pre = details.querySelector('pre[data-src]');
    if (!details.open || !pre || pre.dataset.read) return;
    pre.dataset.read = '1';
    fetch(pre.dataset.src, { cache: 'no-store' })
      .then((r) => (r.ok ? r.text() : Promise.reject(new Error(`HTTP ${r.status}`))))
      .then((text) => { pre.textContent = text.length > 200000 ? `…${text.slice(-200000)}` : text || '(empty)'; })
      .catch((err) => { pre.textContent = `Couldn't read it: ${err && err.message ? err.message : err}`; });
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
      const c = seg.type === 'feature' ? null : findCheck(d.root, seg.id);
      // WHY a test's key is its run, not the tree read: an unfolded log or a playing video must survive the 10 s poll
      const key = c ? `check:${seg.id}:${c.run_id}:${c.state}:${(c.attachments || []).length}:${JSON.stringify(c.red_first || null)}`
        : `${seg.type}:${seg.id}:${d.generated_at}`;
      if (body.dataset.specKey === key) return;   // keep-alive: same node, same read
      body.dataset.specKey = key;
      if (seg.type === 'feature') {
        const n = find(d.root, `feature:${seg.id}`);
        body.innerHTML = n ? featureBody(n, ctx.route.id) : `<p class="vtc-peek-msg">No feature ${esc(seg.id)} in this track's tree.</p>`;
      } else {
        body.innerHTML = c ? checkBody(c, ctx.route.id, d.results) : `<p class="vtc-peek-msg">No test ${esc(seg.id)} in the latest runs.</p>`;
      }
      body.querySelectorAll('[data-peek-check]').forEach((b) => b.addEventListener('click', () => VT.peek.push({ type: 'check', id: b.dataset.peekCheck })));
      body.querySelectorAll('details.vsp-log').forEach((x) => x.addEventListener('toggle', () => readLog(x)));
    };
    const available = (stack, ctx) => !!(ctx.route && ctx.route.name === 'track' && ctx.route.id);
    VT.peek.register('feature', { available, crumbs, mount });
    VT.peek.register('check', { available, crumbs, mount });
  }
  register();
})();
