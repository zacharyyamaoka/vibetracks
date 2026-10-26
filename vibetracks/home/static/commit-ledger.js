/* VT.ui.commitLedger · the Commits tab of a track whose sub-tracks declare vibe-spec (2026-10-25; docs/peps/0012 §4,
   V4).

   Zach, Oct 25: "We can also have the v4 commit ledger. If we already tracking the commits then that is just a view
   over that data." So it is: vt state's `ledger` block (PEP 0012 §3) is the union of the children's history grids by
   sha, and this tab draws it as it is. No bisect button in v1.

   DATA (the bundle, PEP 0011 §6)
     the track file's ledger   one entry per repo the children's vibe-spec names: {repo, branch, commits (oldest
                               first), columns [{track, suite, title}], cells {sha: {"<track>/<suite>": state}},
                               first_bad {"<track>/<suite>": sha} (only while that column is broken now) with
                               first_bad_bounded (a green or flaky commit came before it in the window), broke_at
                               and fixed_at (where a column's newest broken run began and the commit that ended it,
                               once it has ended)}; absent on a track with no such child

   PARTS
     VT.ui.commitLedger(props) -> HTML   a pure part (Storybook: Patterns/Commit ledger). One section per repo; rows are
                                         the commits, newest on top (short sha, title, time); a column per child track
                                         and suite, each cell the suite's state at that commit (green, broken, red only
                                         by a flake, undecided, or no run); a red "first bad commit" chip on the row
                                         first_bad names (broken now; "red since at least here", outlined, when
                                         first_bad_bounded says no green came before it), and a quiet "broke here" / "fixed here" pair on
                                         the rows broke_at and fixed_at name (broken once, fixed since; "red since at
                                         least here" when broke_at_bounded says no green came before). A column's
                                         header opens that track.
   The tab registers in track.js's slot (VT.trackTabs), present when the track file carries a ledger. */
(function () {
  'use strict';
  const VT = (window.VT = window.VT || {});
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  VT.ui = VT.ui || {};
  const short = (sha) => (sha ? String(sha).slice(0, 7) : '');
  /** A suite's state at a commit (PEP 0012 §1, as vt state copied it): its words and its glyph. */
  const STATE = {
    green: ['Green', '✓'], broken: ['Broken', '✕'], flaky_only: ['Red only because of a flake', 'F'],
    undecided: ['Undecided: no counted run with a result (an infra error, or a suite not run)', '?'],
    none: ['No counted run at this commit', ''],
  };
  const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  /** "Oct 22 15:00" in the viewer's zone: a commit's own time, not an age. */
  const when = (iso) => {
    const d = new Date(iso || '');
    if (isNaN(d)) return iso || '';
    const two = (n) => String(n).padStart(2, '0');
    return `${MONTHS[d.getMonth()]} ${d.getDate()} ${two(d.getHours())}:${two(d.getMinutes())}`;
  };

  /**
   * @typedef {Object} CommitLedgerProps
   * @property {Array<Object>|null} ledger the track file's ledger (vt state's, PEP 0012 §3)
   * @property {Object<string, string>} [titles] track id -> title, for the column heads (the id when absent)
   */
  /** The commit ledger: per repo, commits newest on top against the child suites.
   *  @param {CommitLedgerProps} props */
  VT.ui.commitLedger = ({ ledger = null, titles = {} } = {}) => {
    const blocks = Array.isArray(ledger) ? ledger : [];
    if (!blocks.length) return '<div class="vcl" data-testid="vt-commit-ledger"><p class="faint pg-p">No sub-track declares a spec repo, so there are no commits to show.</p></div>';
    return `<div class="vcl" data-testid="vt-commit-ledger">${blocks.map((b) => section(b, titles)).join('')}</div>`;
  };

  function section(b, titles) {
    const columns = b.columns || [];
    const commits = (b.commits || []).slice().reverse();          // newest on top
    const firstBad = b.first_bad || {};
    const bounded = b.first_bad_bounded || {};
    const brokeAt = b.broke_at || {};
    const brokeBounded = b.broke_at_bounded || {};
    const fixedAt = b.fixed_at || {};
    const head = `<tr><th scope="col" class="vcl-sha">Commit</th><th scope="col" class="vcl-title">Title</th><th scope="col" class="vcl-when">When</th>${columns.map((c) =>
      `<th scope="col" class="vcl-col"><a href="#/track/${encodeURIComponent(c.track)}?tab=spec" data-testid="vt-ledger-col" title="${esc(`${titles[c.track] || c.track} · ${c.title}: open the track`)}"><span class="vcl-tk">${esc(titles[c.track] || c.track)}</span><span class="vcl-su">${esc(c.title)}</span></a></th>`).join('')}</tr>`;
    const rows = commits.map((commit) => {
      const cells = (b.cells || {})[commit.sha] || {};
      const bad = columns.filter((c) => firstBad[`${c.track}/${c.suite}`] === commit.sha);
      // WHY the chip names its columns when there are several: two suites can go bad at different commits
      // WHY two chips (round 3): only a green or flaky commit before the run proves where it broke; with none in the
      // window the run was already red at its start, "red since at least here", an outline and never the solid fill
      const chipOf = (cols, known) => (cols.length ? `<span class="vcl-first${known ? '' : ' unbounded'}" data-testid="vt-first-bad" data-bounded="${known}" title="${esc(known
        ? `The first bad commit of ${cols.map((c) => `${titles[c.track] || c.track} · ${c.title}`).join(', ')}: the oldest of its current run of broken commits`
        : 'no earlier green in this window')}">${known ? 'first bad commit' : 'red since at least here'}${columns.length > 1 ? ` · ${esc(cols.map((c) => c.title).join(', '))}` : ''}</span>` : '');
      const known = (c) => bounded[`${c.track}/${c.suite}`] !== false;
      const chip = chipOf(bad.filter(known), true) + chipOf(bad.filter((c) => !known(c)), false);
      // WHY quiet and never red (coordinator, round 2; Zach's "render truthfully"): a run that is fixed is history, not an
      // alarm, so its two ends are marked in the ink of the page
      const quiet = (on, word, testid, title, bounded = null) => (on.length ? `<span class="vcl-mark" data-testid="${testid}"${bounded == null ? '' : ` data-bounded="${bounded}"`} title="${esc(title || `${word} for ${on.map((c) => `${titles[c.track] || c.track} · ${c.title}`).join(', ')}`)}">${word}${columns.length > 1 ? ` · ${esc(on.map((c) => c.title).join(', '))}` : ''}</span>` : '');
      const at = (marks) => columns.filter((c) => marks[`${c.track}/${c.suite}`] === commit.sha);
      // WHY the same honesty as first_bad (round 4): a fixed run red at the window's oldest decided commit broke somewhere
      // before it, so its start reads "red since at least here", still quiet
      const knownStart = (c) => brokeBounded[`${c.track}/${c.suite}`] !== false;
      const marks = quiet(at(brokeAt).filter(knownStart), 'broke here', 'vt-broke-at', null, true)
        + quiet(at(brokeAt).filter((c) => !knownStart(c)), 'red since at least here', 'vt-broke-at', 'no earlier green in this window', false)
        + quiet(at(fixedAt), 'fixed here', 'vt-fixed-at');
      const broken = Object.values(cells).includes('broken');
      return `<tr class="vcl-row${broken ? ' bad' : ''}${bad.length ? ' first' : ''}" data-testid="vt-ledger-row" data-sha="${esc(commit.sha)}">`
        + `<td class="vcl-sha"><code title="${esc(commit.sha)}">${esc(short(commit.sha))}</code></td>`
        + `<td class="vcl-title"><div class="vcl-tw"><span class="vcl-tt" title="${esc(commit.title || '')}">${esc(commit.title || '')}</span>${chip}${marks}</div></td>`
        + `<td class="vcl-when" title="${esc(commit.t || '')}">${esc(when(commit.t))}</td>`
        + columns.map((c) => {
          const state = cells[`${c.track}/${c.suite}`] || 'none';
          const [word, glyph] = STATE[state] || [state, '·'];
          return `<td class="vcl-cell"><span class="vcl-g ${esc(state)}" role="img" aria-label="${esc(`${c.title}: ${word}`)}" title="${esc(`${titles[c.track] || c.track} · ${c.title} at ${short(commit.sha)}: ${word}`)}">${glyph}</span></td>`;
        }).join('') + '</tr>';
    }).join('');
    const n = commits.length;
    return `<section class="vcl-sec" data-testid="vt-ledger-repo" data-repo="${esc(b.repo)}">
      <h2 class="pg-h2">${esc(b.repo)} <span class="faint pg-hs">· ${n} commit${n === 1 ? '' : 's'} on ${esc(b.branch || 'the release branch')}, newest on top · each cell a sub-track suite's state at that commit</span></h2>
      ${n ? `<div class="vcl-wrap"><table class="vcl-t" aria-label="${esc(`Commits on ${b.branch || 'the release branch'} of ${b.repo}`)}"><thead>${head}</thead><tbody>${rows}</tbody></table></div>`
        : '<p class="faint pg-p">No commit has a counted run yet.</p>'}
    </section>`;
  }

  // ------------------------------------------------------------------ the tab (track.js's slot)
  // WHY a slot: track.js leaves VT.trackTabs for exactly this tab (its WHY near "one more tab"); nothing else on the
  // track page changes.
  VT.trackTabs = VT.trackTabs || [];
  VT.trackTabs.push({
    id: 'commits',
    label: 'Commits',
    when: (t, d) => !!(d && d.file && Array.isArray(d.file.ledger) && d.file.ledger.length),
    render: (t, d) => {
      const ledger = d.file.ledger;
      const titles = {};
      for (const c of [].concat(...ledger.map((b) => b.columns || []))) {
        const found = VT.findTrack ? VT.findTrack(c.track) : null;
        if (found && found.title) titles[c.track] = found.title;
      }
      return VT.ui.commitLedger({ ledger, titles });
    },
  });
})();
