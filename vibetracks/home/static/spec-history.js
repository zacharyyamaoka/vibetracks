/* VT.ui.specHistory · the Spec tab's History view (2026-10-25; docs/peps/0012 §4, V1).

   Zach, Oct 25: "Lets add v1. I like how thats a very simply view to kinda just show the history and yes can be there
   on The Spec." And earlier: "Commits is an interesting thing to keep on the x axis … making it the atomic commit, easy
   to identify if there was an exact point where things started to go badly."

   DATA (the bundle, PEP 0011 §6)
     the track file's spec.history   a bundle ref to the spec producer's history_grid.json (vt-spec-history-grid/1,
                                     PEP 0012 §2.1), read with VT.load. Every cell, commit state, first red, last green
                                     and gap is the producer's: nothing here computes a state (PEP 0012 §1)

   PARTS
     VT.ui.specHistory(props) -> HTML   a pure part (Storybook: Patterns/Spec history). Rows are tests grouped by area,
                                        columns the release branch's first-parent commits, oldest → newest, each headed
                                        by its short sha. A cell is pass, fail, flaky (its own purple: a flake is not a
                                        regression), skip, infra (hatched: a broken environment is not red) or not run
                                        (empty). Every cell opens the side peek. Lane runs sit under the grid in their
                                        own strip, "not counted"
   The side peek (vt-peek.js): `history:<sha>|<test id>` names the test, the commit, its first red, its last green, the
   gap between them, the latest failure message and the run's log. */
(function () {
  'use strict';
  const VT = (window.VT = window.VT || {});
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  VT.ui = VT.ui || {};
  const short = (sha) => (sha ? String(sha).slice(0, 7) : '');
  /** A cell's words (its tooltip, its peek, the legend). "none" is no counted run at that commit. */
  const WORD = { pass: 'Pass', fail: 'Fail', flaky: 'Flaky', skip: 'Skipped', infra: 'Infra error, not counted', none: 'Not run' };
  /** A commit's state over every suite (PEP 0012 §1), as the producer wrote it. */
  const COMMIT_WORD = { green: 'Green', broken: 'Broken', flaky_only: 'Red only because of a flake', undecided: 'Undecided' };
  const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  /** "Oct 22 15:00" in the viewer's zone (a commit time, not an age: the column is a point in history). */
  const when = (iso) => {
    const d = new Date(iso || '');
    if (isNaN(d)) return iso || '';
    const two = (n) => String(n).padStart(2, '0');
    return `${MONTHS[d.getMonth()]} ${d.getDate()} ${two(d.getHours())}:${two(d.getMinutes())}`;
  };
  /** The peek's segment id for one cell: the commit, then the test id (test ids hold "::" and "/", never "|"). */
  const segId = (sha, test) => `${sha}|${test}`;
  const parseSeg = (id) => { const at = String(id || '').indexOf('|'); return at < 0 ? { sha: '', test: '' } : { sha: id.slice(0, at), test: id.slice(at + 1) }; };

  /**
   * @typedef {Object} SpecHistoryProps
   * @property {Object|null} grid      vt-spec-history-grid/1 as the producer wrote it; null: still reading
   * @property {string} [error]        why the grid could not be read
   * @property {string|null} [selected] the cell the peek shows, `<sha>|<test id>` (its cell is marked)
   */
  /** The test history: tests by area down, commits oldest → newest across, a cell per test per commit.
   *  @param {SpecHistoryProps} props */
  VT.ui.specHistory = ({ grid = null, error = '', selected = null } = {}) => {
    if (error) return `<p class="pg-p"><span class="unk pg-wrap" data-testid="vt-history-error">The test history could not be read: ${esc(error)}</span></p>`;
    if (!grid) return '<p class="faint pg-p" data-testid="vt-history-reading">Reading the test history…</p>';
    const commits = grid.commits || [];
    const tests = grid.tests || [];
    const branch = grid.branch ? esc(grid.branch) : 'the release branch';
    if (!commits.length) {
      return `<div class="vsh-tab" data-testid="vt-spec-history"><p class="faint pg-p" data-testid="vt-history-empty">No commit on ${branch} has a counted run yet.</p>${laneStrip(grid.lane_runs)}</div>`;
    }
    // the producer orders tests by area, then file, then id; an area is a heading row, in that order
    const areas = [];
    for (const t of tests) {
      const name = t.area || t.suite || '(no area)';
      let a = areas.find((x) => x.name === name);
      if (!a) areas.push(a = { name, tests: [] });
      a.tests.push(t);
    }
    const n = commits.length;
    const head = `<tr class="vsh-hrow"><th scope="col" class="vsh-name vsh-corner"><span class="faint">${n} commit${n === 1 ? '' : 's'} on ${branch} · oldest → newest</span></th>${commits.map((c) =>
      `<th scope="col" class="vsh-col" data-testid="vt-history-col" data-sha="${esc(c.sha)}" title="${esc(`${short(c.sha)} · ${c.title || ''} · ${when(c.t)} · ${COMMIT_WORD[c.state] || c.state || ''}`)}"><span class="vsh-sha">${esc(short(c.sha))}</span></th>`).join('')}<th scope="col" class="vsh-note"><span class="sr">Note</span></th></tr>`;
    // WHY a commit row: "an exact point where things started to go badly" reads off one strip before any test row
    const commitRow = `<tr class="vsh-crow" data-testid="vt-history-commits"><th scope="row" class="vsh-name"><span class="faint">Commit, every suite</span></th>${commits.map((c) =>
      `<td class="vsh-cs"><span class="vsh-cm ${esc(c.state || 'undecided')}" role="img" aria-label="${esc(`${short(c.sha)}: ${COMMIT_WORD[c.state] || c.state || 'unknown'}`)}" title="${esc(`${short(c.sha)} · ${COMMIT_WORD[c.state] || c.state || ''}`)}"></span></td>`).join('')}<td class="vsh-note"></td></tr>`;
    const rows = [];
    for (const a of areas) {
      rows.push(`<tr class="vsh-area"><th scope="rowgroup" colspan="${n + 2}">${esc(a.name)}</th></tr>`);
      for (const t of a.tests) rows.push(testRow(t, commits, selected));
    }
    return `<div class="vsh-tab" data-testid="vt-spec-history">
      <div class="vsh-wrap"><table class="vsh" aria-label="Test history by commit">${head}${commitRow}${rows.join('')}</table></div>
      ${legend()}${laneStrip(grid.lane_runs)}</div>`;
  };

  function testRow(t, commits, selected) {
    const cells = commits.map((c) => {
      const state = (t.cells || {})[c.sha] || 'none';
      const id = segId(c.sha, t.id);
      const label = `${t.title || t.id} at ${short(c.sha)}: ${WORD[state] || state}`;
      return `<td class="vsh-cell"><button type="button" class="vsh-c ${esc(state)}${selected === id ? ' sel' : ''}" data-act="histcell" data-id="${esc(id)}" data-testid="vt-history-cell" data-sha="${esc(c.sha)}" data-test="${esc(t.id)}" data-state="${esc(state)}" aria-label="${esc(label)}" title="${esc(label)}"></button></td>`;
    }).join('');
    // the note names what the producer computed: red since its first red, or that it flaked in the window
    const flaked = Object.values(t.cells || {}).includes('flaky');
    const note = t.first_red ? `<span class="vsh-red" data-testid="vt-history-red-since">red since <code>${esc(short(t.first_red))}</code></span>`
      : flaked ? '<span class="vsh-flake">flaky</span>' : '';
    return `<tr class="vsh-row" data-test="${esc(t.id)}"><th scope="row" class="vsh-name" title="${esc(t.id)}"><span class="vsh-t">${esc(t.title || t.id)}</span>${t.file ? `<span class="vsh-file">${esc(String(t.file).split('/').pop())}</span>` : ''}</th>${cells}<td class="vsh-note">${note}</td></tr>`;
  }
  function legend() {
    return `<div class="vsh-legend" data-testid="vt-history-legend">${['pass', 'fail', 'flaky', 'infra', 'skip', 'none'].map((s) =>
      `<span><i class="vsh-c ${s}" aria-hidden="true"></i>${esc(WORD[s])}</span>`).join('')}<span class="faint">Only clean runs on the release branch count</span></div>`;
  }
  /** The lane runs: shown apart, dashed like the Spec tab's lane box, and never in a cell (PEP 0012 §1). */
  function laneStrip(lane) {
    const runs = lane || [];
    if (!runs.length) return '';
    return `<div class="vst-lane vsh-lane" data-testid="vt-history-lane"><span class="pg-tag vst-lane-tag">lane runs</span><b>not counted</b>`
      + `<span class="faint"> · ${runs.length} run${runs.length === 1 ? '' : 's'} off the release branch or on a dirty tree</span>`
      + `<span class="vsh-lruns">${runs.map((r) => `<span class="vsh-lrun" data-testid="vt-history-lane-run" title="${esc(`run ${r.run_id || ''}${r.t ? ` · ${r.t}` : ''}`)}">`
        + `<code>${esc(short(r.sha))}</code>${r.dirty ? ' + dirty' : ''}${r.branch ? ` · ${esc(r.branch)}` : ''} · ${r.passed == null ? '?' : esc(r.passed)} pass · ${r.failed == null ? '?' : esc(r.failed)} fail${r.t ? ` · ${esc(when(r.t))}` : ''}</span>`).join('')}</span></div>`;
  }

  // ------------------------------------------------------------------ the bundle and the peek
  /** The track's grid ref (the track file's spec.history), or null: no ref, no History view. */
  const historyRef = (track) => {
    const d = VT.B ? VT.B.track(track).data : null;
    return d && d.spec && d.spec.history ? VT.B.ref(d.spec.history) : null;
  };
  const gridOf = (track) => { const url = historyRef(track); return url ? VT.load(url, 10000) : { data: null, error: '' }; };
  /** The History view on a track's Spec tab: the grid as read, the peek's cell marked. */
  function view(trackId) {
    const e = gridOf(trackId);
    const stack = VT.peek ? VT.peek.state().stack : [];
    const top = stack[stack.length - 1];
    return VT.ui.specHistory({ grid: e.data, error: e.data ? '' : e.error || '', selected: top && top.type === 'history' ? top.id : null });
  }
  VT.specHistory = { ref: historyRef, view, WORD };

  /** One cell's peek: the test, the commit, first red and last green, the gap, the message and the run's log. */
  function cellBody(grid, seg, track) {
    const t = (grid.tests || []).find((x) => x.id === seg.test);
    const c = (grid.commits || []).find((x) => x.sha === seg.sha);
    if (!t || !c) return `<p class="vtc-peek-msg">No test ${esc(seg.test)} at ${esc(short(seg.sha))} in this track's history.</p>`;
    const state = (t.cells || {})[c.sha] || 'none';
    const at = (sha) => { const x = (grid.commits || []).find((k) => k.sha === sha); return x ? `<code>${esc(short(sha))}</code> <span class="faint">${esc(x.title || '')} · ${esc(when(x.t))}</span>` : `<code>${esc(short(sha))}</code>`; };
    const suite = (c.suites || {})[t.suite] || null;
    const runs = suite ? suite.run_ids || [] : [];
    // a run's log is vt serve's (GET ../spec/log): local only, absent in an export (capability processes)
    const logs = VT.B && VT.B.can('processes') && runs.length
      ? runs.map((r) => `<a href="../spec/log?track=${encodeURIComponent(track)}&run=${encodeURIComponent(r)}" target="_blank" rel="noopener" data-testid="vt-history-peek-log">the log of ${esc(r)}</a>`).join(' · ') : '';
    const gap = t.gap || [];
    return `<article class="vsp vsh-peek" data-testid="vt-history-peek">
      <div class="vsp-kick"><span class="vsh-c ${esc(state)}" aria-hidden="true"></span><b data-testid="vt-history-peek-state">${esc(WORD[state] || state)}</b><span class="faint">at <code>${esc(short(c.sha))}</code> · ${esc(t.area || t.suite || '')}</span></div>
      <h2 class="vsp-h">${esc(t.title || t.id)}</h2>
      <p class="vsp-where"><code>${esc(t.id)}</code> · ${esc(t.suite || '')}</p>
      <dl class="vsh-kv">
        <dt>Commit</dt><dd data-testid="vt-history-peek-commit">${at(c.sha)}<br><span class="faint">${esc(COMMIT_WORD[c.state] || c.state || '')} on ${esc(grid.branch || 'the release branch')}</span></dd>
        <dt>First red</dt><dd data-testid="vt-history-peek-first-red">${t.first_red ? at(t.first_red) : '<span class="faint">none in the window</span>'}</dd>
        <dt>Last green</dt><dd data-testid="vt-history-peek-last-green">${t.last_green ? at(t.last_green) : '<span class="faint">none in the window</span>'}</dd>
        <dt>Gap</dt><dd data-testid="vt-history-peek-gap">${gap.length ? `${gap.map((s) => `<code>${esc(short(s))}</code>`).join(' ')} <span class="faint">· untested between the last green and the first red</span>` : '<span class="faint">none</span>'}</dd>
        <dt>Run</dt><dd data-testid="vt-history-peek-run">${runs.length ? `${runs.map((r) => `<code>${esc(r)}</code>`).join(' ')}${logs ? `<br>${logs}` : ''}` : '<span class="faint">no counted run at this commit</span>'}</dd>
      </dl>
      ${t.message ? `<h3 class="vsp-h3">Latest failure</h3><pre class="vsp-msg" data-testid="vt-history-peek-message">${esc(t.message)}</pre>` : ''}</article>`;
  }
  function register() {
    if (!VT.peek || typeof VT.peek.register !== 'function') return;
    const available = (stack, ctx) => !!(ctx.route && ctx.route.name === 'track' && ctx.route.id);
    const crumbs = (stack, ctx) => {
      const t = VT.findTrack ? VT.findTrack(ctx.route.id) : null;
      const grid = gridOf(ctx.route.id).data;
      return [(t && t.title) || ctx.route.id].concat(stack.map((s) => {
        const seg = parseSeg(s.id);
        const test = grid ? (grid.tests || []).find((x) => x.id === seg.test) : null;
        return `${test ? test.title : seg.test} @ ${short(seg.sha)}`;
      }));
    };
    const mount = (body, stack, ctx) => {
      const e = gridOf(ctx.route.id);
      const seg = parseSeg(stack[stack.length - 1].id);
      if (!e.data) { body.innerHTML = `<p class="vtc-peek-msg">${e.error ? `The test history could not be read: ${esc(e.error)}` : 'Reading the test history…'}</p>`; delete body.dataset.histKey; return; }
      const key = `history:${stack[stack.length - 1].id}:${e.data.generated_at}`;
      if (body.dataset.histKey === key) return;   // keep-alive: same cell, same read
      body.dataset.histKey = key;
      body.innerHTML = cellBody(e.data, seg, ctx.route.id);
    };
    VT.peek.register('history', { available, crumbs, mount });
  }
  register();
  Object.assign(VT.actions || (VT.actions = {}), {
    histcell(el) {
      if (!VT.peek) return false;
      VT.peek.open([{ type: 'history', id: el.dataset.id }]);
      return false;
    },
  });
  /** The peek's body (a pure part, for Storybook). */
  VT.specHistory.cellBody = (grid, id, track) => cellBody(grid, parseSeg(id), track);
})();
