---
type: decision
id: "0012"
title: "Test history: a History view on the Spec tab, a Commits tab on parent tracks, main-green as the headline"
package: vibetracks
status: proposed
date: 2026-10-25
tags: [decision]
---

# 0012 — Test history: a History view on the Spec tab, a Commits tab on parent tracks, main-green as the headline

- **Status:** proposed 2026-10-25, built on lanes `vt/vibetracks-test-history-producer` and `-views`; final at merge.
- **Source:** Zach, 2026-10-25, picking V1 + V4 + V2 from the ten-proposal gallery `reports/media/vibetracks-test-tracking-proposals-2026-10-25/` (not in git); research note "How Big Projects Track Passing Tests — CI Pipelines, Dashboards and Practice (2026-10-25)".
- **Contract owner:** the Vibe Tracks dispatcher accepted the seven contract items with the conditions in §6.

Zach's pick, 2026-10-25 (from the 10-proposal gallery `reports/media/vibetracks-test-tracking-proposals-2026-10-25/`):
> "Lets add v1 … can be there on The Spec. We can also have the v4 commit ledger. If we already tracking the commits then that is just a view over that data. And we can also have v2 as a KPI. 100% we likely want to be working towards like 100% green at all times."

Earlier the same day: "Commits is an interesting thing to keep on the x axis … making it the atomic commit, easy to identify if there was an exact point where things started to go badly." Merge gate: **held** (no proposal blocks a landing).

Architecture: `claude/vibetracks-contracts` (PEPs 0010/0011). Producers and `vt state` compute; views only display the bundle.

## 1. Semantics (frozen; acceptance tests pin these)

- **The x-axis** is the release branch's **first-parent** line (`git log --first-parent <branch>`), oldest → newest. In a repo that lands by merge commits (bam_ws), each column is one landing.
- **Counted runs** are release runs only (`facets.channel == "release"`, PEP 0011). Lane runs are listed apart and never enter a cell, a KPI or a first-red.
  - **Contract delta, needs the owner:** a clean *detached* checkout at a sha that lies on the release branch's first-parent line counts as release (it is what a historical or post-merge run is). Today `channel_of` requires `branch == release_branch`.
- **Per test, per commit (cell)**, over all counted runs at that sha:
  - `pass`: every counted result passed;
  - `fail`: it failed or errored in every counted run at that sha;
  - `flaky`: both a pass and a fail/error at the same sha (across runs or attempts);
  - `skip`: only skips;
  - `infra`: the run's every test errored at collection or import (`import_problem` / all `error` with no pass). Not counted as red;
  - absent: no counted run at that sha ("not run").
- **Per commit (row state, for KPIs and the ledger):**
  - `broken` if any test is `fail`;
  - else `flaky_only` if any test is `flaky`;
  - else `green` if there is at least one counted, non-infra run of every declared suite;
  - else `undecided`.
- **first_red / last_green per test:** the oldest commit of the newest run of consecutive `fail` cells, and the newest `pass` before it. Untested commits between them are listed as `gap`.
- **Window:** the newest 30 first-parent commits (`vibe-spec.history_window`, default 30).

## 2. Producer output (vibetracks/spec, written after every spec run and by `vt spec backfill`)

### 2.1 `producers/spec-<slug>/history_grid.json`, new, `vt-spec-history-grid/1`, rewritten atomically

```json
{"schema": "vt-spec-history-grid/1", "branch": "main", "window": 30, "generated_at": "…",
 "commits": [{"sha": "0931fd0532be", "title": "Merge branch 'lane/waypoints'", "t": "2026-10-16T…", "author": "…",
              "state": "green|broken|flaky_only|undecided", "suites": {"tests": {"state": "…", "passed": 489, "failed": 1, "flaky": 0, "run_ids": ["…"]}}}],
 "tests": [{"id": "tests/test_x.py::test_y", "title": "test_y", "file": "tests/test_x.py", "suite": "tests",
            "area": "<feature area or file dir>", "cells": {"0931fd0532be": "pass"},
            "first_red": null, "last_green": "…", "gap": [], "message": "<latest failure, capped>"}],
 "lane_runs": [{"run_id": "…", "sha": "…", "branch": "…", "dirty": true, "t": "…", "passed": 1, "failed": 0}]}
```

- `cells` is sparse; a commit with no counted run has no key.
- Paths are relative to the checkout.
- Only tests with any non-`pass` cell in the window, plus all tests of the newest commit, are listed in full. Every listed test is in `tests`. WHY: 1,900 tests × 30 commits must stay small; an all-green test adds one row only.
- Python API (pure, no I/O, tested): `vibetracks.spec.grid.build_grid(commits, runs, items_by_run, window=30) -> dict` and `vibetracks.spec.grid.health_points(grid, t) -> list[vt-kpi-point]`.

### 2.2 Health KPIs, added to the spec producer's `kpi_catalog.json`, with `headline_role: release`, `aggregate` declared

| id | level | title | direction | target | value |
|---|---|---|---|---|---|
| `main_green` | 0 | Main commits green | higher | **1.0** | green / (green + broken + flaky_only) over the window |
| `checks_passing` | 1 | (today's L0, kept, demoted to L1) | higher | — | unchanged |
| `red_broken` | 1 | Red because broken | lower | 0 | broken / decided |
| `red_flaky_only` | 1 | Red only because of a flake | lower | 0 | flaky_only / decided |
| `time_to_signal_min` | 1 | Time to signal, median | lower | — | median over decided commits that have a live counted run of (that run's start − commit time), minutes; null with none |
| `flaky_tests` | 1 | Flaky tests | lower | 0 | tests with ≥1 `flaky` cell in the window |

A live run is a release run with no `facets.run_t`; a historical run (`vt spec backfill`) still decides a commit's state but is a replay, not a signal, so it is left out of `time_to_signal_min` (on bam_ruckig, 2026-10-25, replaying 19 old landings read 14,965 min).

All five declare `aggregate: null`: a share of commits, a median or a count of tests over the grid is not a ratio of run metrics, so no slice can recompute it (PEP 0005: shown only on the points the producer writes).

- One point per KPI per spec invocation, `source.code_sha` = the newest decided commit.
- Missing is null, never 0.
- `main_green` is a **target line at 100%**, not a gate. Zach wants to work toward it; a gate would be red most days.
- A note that declares `vibe-spec` contributes its spec producer's KPIs implicitly: `vt state` adds `producers/spec-<slug>`'s KPIs to the track's `kpis` as their own group (`group: "Tests"`, the folder named), counted points only, never twice when `vibe-kpi` already lists the folder, and never the headline unless `vibe-headline` names one. WHY: Zach picked V2 ("we can also have v2 as a KPI. 100% we likely want to be working towards like 100% green at all times"), and on bam_ruckig `main_green` never reached the track because its `vibe-kpi` named only the bench.

### 2.3 `vt spec backfill <track> [--commits N]`, new command

Runs each declared suite at each first-parent commit in the window that has no counted run, oldest first. Each run happens in a throwaway `git worktree add --detach` and is removed after, with stock git only. It writes ordinary release runs (with the §1 delta), one at a time under the existing busy lock. It holds `bam-gpu.lock` when a suite is marked gpu. It is idempotent, so a commit with a counted run is skipped. This is also the machinery a later culprit finder (bisect) reuses.

### 2.4 Recorder for ad-hoc pytest runs ("every pytest run", piece 1)

- **Plugin, `vt_pytest_json.py`, stdlib only:** a spool mode when loaded *without* `--vt-json`. It writes one JSON file to `~/.vibetracks/spool/pytest/<utc>-<pid>.json` with the checks plus stamps:
  - `rootdir` and `invocation` relative to the git top level, `repo_top`;
  - `sha`, `branch`, `dirty`, `host` (folder-sync id), `attempt`, `t_start`, `t_end`.
- **Fail-safe:** every hook body is in try/except. On any error it writes nothing and never changes an outcome or the exit code.
- **New item fields:** `attempt` (int, from pytest-rerunfailures' `execution_count` when present, else 1) and `failure_hash` (sha256[:16] of the message after the 6000-character cap, with digits and hex blanked as in LUCI's `failurereason`).
- **`vt ingest`:** maps each spool file to a track by `vibe-spec.repo` plus the suite's `start` prefix. It appends a `vt-run/1` row (channel from §1, so almost always `lane`) and its items to `producers/spec-<slug>/`, under the ingest lock, then deletes the spool file. An unmatched spool file is kept for 7 days and counted in `vt check`.
- **Activation is Zach's call (standing config):** default **off**. The opt-in is one `PYTEST_PLUGINS=vt_pytest_json` plus `PYTHONPATH` entry.

## 3. State (vibetracks/core/state.py, contract owner's call on exact names)

- **Spec block:** add `history: "f/<space>/<owner>/<ref>/history_grid.json"`, a ref like `tree`.
- **Parent track (any track with children whose `vibe-spec` names a repo), new `ledger` block:** for each such repo, the union of the children's grids by sha. There is no "project" concept anymore (Zach, Oct 25: "one concept. that of a track. tracks can have children tracks"), so nothing is named project: no field, label or file:
  - `{"repo", "branch", "commits": [{sha, title, t, author}], "columns": [{track, suite, title}], "cells": {"<sha>": {"<track>/<suite>": state}}, "first_bad": {"<track>/<suite>": sha}}`.
  - Computed in `vt state`, displayed by the view.

## 4. Views (vibetracks/home/static)

- **V1, History**, a fifth segmented view on the Spec tab:
  - `VT.ui.specHistory(props)`, a pure part with a Storybook story on a fixture grid;
  - rows grouped by area; columns are commits, oldest → newest, short sha headers;
  - cells: pass, fail, flaky (purple, its own colour), infra (hatched), not run (empty);
  - clicking a cell opens the existing `vt-peek` with test, commit, first red, last green, gap, message and log link;
  - lane runs sit in a separate strip under the grid, labelled "not counted".
- **V4, Commits**, a tab on the normal track page, present when the track has a `ledger` (track.js's tab list, or its equivalent after the "one concept: track" lane; never project.js, which is being removed): `VT.ui.commitLedger(props)` plus a story.
  - One section per repo, rows are commits (newest on top) with the track that landed them when the event log knows it, and columns are child suites;
  - a "first bad commit" chip where `first_bad` points;
  - **no bisect button in v1** ("just a view over that data").
- **V2:** no view work. The existing KPI head and chart render §2.2, with the target line at 100%.

## 5. Acceptance (frozen before build; the builder may not edit these files)

`tests/test_history_grid_acceptance.py`, on a fixture of 12 first-parent commits:
1. A test failing from commit 9 onward reads `fail` at 9–12, `first_red` = c9, `last_green` = c7, `gap` = [c8] (c8 untested).
2. A test with one pass and one fail at the same sha reads `flaky`, and its commit is `flaky_only`, not `broken`.
3. A run whose every test errored at import yields `infra` cells, and the commit is `undecided`, not red.
4. Lane runs never change a cell, a KPI value or `first_red`; they appear in `lane_runs`.
5. `main_green` = 5/10 = 0.5, `red_broken` = 0.4, `red_flaky_only` = 0.1, `flaky_tests` = 1 on the fixture. `time_to_signal_min` = the median of the fixture's (run start − commit time) values.
6. Window: with 40 commits only the newest 30 appear, and KPIs use only those.
7. The plugin in spool mode, with an exception injected in its hook, leaves the pytest exit code and outcomes unchanged and writes no file.
8. A detached clean checkout at a first-parent sha is `release`; at a sha off the first-parent line, `lane`.

Views (`tests/browser/`), on the fixture bundle, measured with `getBoundingClientRect` and real clicks:
1. History renders 12 columns in commit order, and a fail cell opens the peek naming first red and last green.
2. The flaky cell's colour differs from fail and pass.
3. The ledger's "first bad commit" chip sits on c9's row.
4. No control on either view is dead.

## 6. Conditions from the contract owner (Vibe Tracks dispatcher, 2026-10-25). Binding.

1. **Release rule:** a clean tree whose sha is in `git rev-list --first-parent <release_branch>` (membership, not ancestry); anything else is lane. A run of an OLD commit never becomes the KPI "latest": release points from backfill or historical runs carry `t` = the commit's committer time, and the run time goes in `facets.run_t`. Live release runs keep `t` = run time. Backfill writes the health-KPI points ONCE at the end of a batch, not per commit.
2. **history_grid.json:** add `schemas/vt-spec-history-grid-1.schema.json` and register it in `vt check` (lane P). Rewrite the file only when its content changes, ignoring `generated_at`. Exports drop `author`, `message` and `lane_runs` unless the share includes run details; lane V adds this to the export allowlist in `vibetracks/core/export.py`.
3. **main_green L0, checks_passing L1:** accepted; it changes the vibetracks track's headline (fine). A target line, not a gate.
4. **attempt, failure_hash:** additive item fields.
5. **Spool:** written atomically (temp file, then rename). The mapping code lives in `vibetracks/spec/` (lane P), and lane P may add exactly ONE call into `vibetracks/core/ingest.py`. Unmatched files are kept 7 days and counted in `vt check`. Activation stays off.
6. **State:** `spec.history` is a ref like `tree`; the parent track's `ledger` block is computed in `vt state`. Lane V owns the additive edits to `schemas/vt-state-track-1.schema.json` plus a fixture golden case, and cuts from the post-polish sha.
7. **Backfill:** worktrees go under `~/.cache/vibetracks/backfill/<repo-id>/<sha>`, never inside the repo or `.claude/worktrees`. Remove them in `finally`, then `git worktree prune`. Never touch the main checkout's HEAD or index (`GIT_OPTIONAL_LOCKS=0`). Respect the GPU lock.
8. **No Clank:** Vibe Tracks is standalone (Zach, Oct 25). No Clank references are added; screenshots and browser checks run on `python3 -m vibetracks.views serve` / `vt serve`, never the Clank host.

Required builder tests (on top of §5, written by the builder, reviewed at merge):
- **Lane P:** historical release point `t` = commit time; one KPI batch per backfill; grid file not rewritten when unchanged; atomic spool write; unmatched spool counted; backfill leaves `git worktree list` and the main checkout's HEAD and index unchanged.
- **Lane V:** state golden for `spec.history` + `ledger`; export drops `author`, `message` and `lane_runs`; Storybook stories for `specHistory` and `commitLedger` pass in the Storybook test runner.

9. **One concept, the track (dispatcher, Oct 25, relaying Zach):** the ledger sits on any parent track, with columns per child track and suite. The Commits view is a tab on that track's page. Lane V writes no "project" wording anywhere, and the sha to cut from already removes project.js.
