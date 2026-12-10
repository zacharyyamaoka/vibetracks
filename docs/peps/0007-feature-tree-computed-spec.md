---
type: decision
id: "0007"
title: "The feature tree: features beside the tests that prove them, results computed, one-click re-run"
package: vibetracks
status: proposed
date: 2026-10-16
tags: [decision]
---

# 0007 — The feature tree: features beside the tests that prove them, results computed, one-click re-run

- **Status:** proposed with the Oct 16 build, on lane `worktree-agent-a1ff18353bea7de4e` (the "feature tree" lane), not merged.
- **Date:** 2026-10-16.
- **Builds on:** [0005](0005-runs-in-kpis-out.md) (the results are a vt-kpi/1 producer), [0006](0006-peek-tabs-readme-pivot.md) (a test opens in the side peek).
- **Picked from:** the Oct 9 proposals, "V1 Tagged checks" (`reports/media/vibetracks-features-spec-proposals-2026-10-09/`), extended with roll-ups and re-run.
- **Source:** Zach's Daily Note, Oct 16 2026, "# Vibe tracks — feature tree"; two follow-ups the same day, relayed by the dispatcher.

## Zach's words

- "After a while of just prompting you lose context of what you have prompted; prompts are loose, tests are not. So to make complex systems one very powerful approach is to compound the tests and functionality."
- "We need hierarchical organization or it's going to explode in complexity, and we want the ability to roll up the results. Key idea: results are calculated, not hand entered, and we can always with 1 click rerun the tests."
- "The key idea is that tests are first class. FR words are lossy, but I want to associate those words with the tests. The test is actually the real FR... a FR without a test is meaningless... A test without the purpose of the test is meaningless as well. You don't even know why you are doing the test."
- "I am not the biggest fan of this verified and validated. For now let's just say pass or fail the tests."

## What it is

Intent on one side, tests on the other, joined by computed results. Nothing is stored that a run did not write, and
nothing is typed but the words beside each test.

- **Intent** is the feature notes a track already has (`features/VT-*.md`): their `vibe-description` and first
  paragraph. The tree places each under its first `vibe-areas` value, or under another feature when the note says
  `vibe-parent: VT-0yy` (the key tracks use for nesting, 0005). A note's `vibe-status` is shown as written; the tree
  never reinterprets it.
- **Tests** link to features by a marker that sits on the test and carries the test's **purpose**, one sentence on
  the user-visible behaviour its assertions verify:
  - Python unittest: `@proves("VT-024", purpose="…")` (`vibetracks/spec/marks.py`; on a method or a TestCase).
    `purpose` is required; a marker without it raises when the test module loads.
  - Storybook: the stock story `parameters` (`parameters: { proves: { 'VT-024': '…' } }`), with a stock
    `tags: ['proves:VT-024']` beside it for Storybook's own filtering.
  - Browser harnesses: a module-level `PROVES = {"VT-024": ["<check-name substring>"]}`, read with `ast`; a check's
    name is already a sentence, so it is the purpose.
- **Results** come only from runs: `python3 -m vibetracks spec run` runs the suites the track note's `vibe-spec`
  declares, each with a machine-readable reporter, and writes one row per test.

## Decisions

1. **The tree is derived, never a second requirements database.** No FR notes, FR ids, FR-named tests or trace
   tables (Zach's standing rule, Aug 3). The only new words in a repo are the purpose sentences, and they live on the
   tests. WHY: a description of the description drifts; a sentence on the test moves with the test.
2. **States are pass and fail** (Zach: "for now let's just say pass or fail the tests"):
   - a test: **pass**, **fail** (failed or errored), or **not run yet** (skipped);
   - a node: **fail** when any test under it failed, else **pass** when any passed, else **not run yet**, else
     **no tests**, said in words in a neutral grey;
   - counts are passed / total over the distinct tests under the node (a test proving two features counts once in
     their area).
3. **Stale is a note, not a colour.** A test whose file changed since its run (the run's commit is not HEAD and the
   file differs, or the file was written after the run started) keeps its result and says "ran on `<sha>`, before
   the latest change" on its last-run line.
4. **Every run is stamped.** Each suite's log starts `HEAD <sha>;` or `HEAD <sha> + dirty;`, the line
   `vibetracks/roadmap/projector/evaluate.py` already reads, and its row carries the sha, so a green is proven at a
   commit.
5. **Results are a vt-kpi/1 producer (0005), not a new store.** `~/.local/share/vibetracks/spec/<slug>/` (the slug is
   the main checkout's name, so lanes and the main clone share one history, each run stamped with its commit and
   target): `kpi_catalog.json`, `kpi_series.jsonl`, `runs_table.jsonl`, `items/<run>.jsonl`, `logs/<run>.txt`. A
   track that lists the directory in `vibe-kpi` gets the KPI head, the progress chart, the Results pivot and the
   drill-down to the failing tests for free.
6. **The KPIs:** L0 `checks_passing` (Σ passed / Σ run over each suite's latest run; a skipped test is not run), L1
   each suite's passing share, and L1 `checks_with_purpose` (the share of tests linked with a purpose). Both L0 and
   the purpose KPI have an `aggregate`, so slicing by suite recomputes them from the run table.
   `features_verified` was proposed and dropped with the V&V badges (Zach, Oct 16).
7. **One-click re-run is a fenced write.** `POST /spec-run` in clank/backend/server.py takes `{track, suite,
   target}`, ids only. A suite must be one the track note's `vibe-spec` declares, and a suite names a `runner`
   (`unittest`, `vitest`, `harness`) whose command is fixed in `vibetracks/spec/run.py`; a suite can never carry a
   command, and `vitest` env takes `VITE_*` names only. One run at a time (409), from this machine only (403 for a
   peer that is not loopback, or a page whose `Origin` is another site). It starts `spec run` in the background and
   answers 202; the page polls `GET /spec/doc` every 2 s while it runs. WHY a POST outside the `/spec` mount: mounts are
   GET only by contract (clank/backend/mounts.py), and this is the one route that starts a process, so it sits beside
   the two renames where the write contract is written down.
8. **Headless by default.** `--target lane` starts the home backend from the checkout on a free port (4494 first),
   waits for its document, and stops it by pid after; `--target preview` points the browser suite at the Preview
   channel. The unittest and Storybook suites ignore the target.
9. **The agents keep it growing** (Zach: "AI can do it in the background"): the `vibetracks` skill tells an agent that
   implements or takes feedback on a feature to add or extend a test with a `proves` marker and its purpose, and to
   run `spec run` before claiming review. `spec gaps` lists features with no tests and tests without a purpose; those
   two gaps live in the CLI and the "Unlinked checks · `<suite>`" group, not as badges.

## The page

- A **Spec** tab on the track page when the track's note declares `vibe-spec`. Its head: the tests passing, HEAD, and
  one chip per suite with its last run (sha, age, target, and how many tests ran before the latest change).
- The tree in Notion's row anatomy: status dot, a chevron that shows on hover and folds, the title that opens, counts
  on the right, Re-run on hover (any node re-runs the suites under it). Self-contained (`VT.ui.specTree` in
  `spec.js`), so it can later converge with the sidebar's tree, which another lane is rebuilding.
- The side peek (0006) reads like a live PRD: on a feature, its own words, then each test with its purpose, pass or
  fail and the sha it ran on; on a test, its purpose first, then file:line, the failure message and its run, with
  the run's log one click away.

## Rejected

- **Verified / validated badges** (the V-model's two legs as two badges, with four combined phrases): built and
  dropped the same day on Zach's word. `vibe-status` stays what it is; validation is his review, not a state here.
- **A stale colour.** It read as a third result; a test that passed still passed.
- **A command in the note or the request.** The allowlist is runner kinds with parameters, so no string from a note or
  a page ever reaches a shell.
- **Re-running one test.** v1 runs whole suites: a suite's latest run defines its set of tests, so a partial run would
  hide the rest.

## Bugs (addendum, Oct 16)

Zach: "bugs, through what they define doesn't work, end up defining what we DO want it to look like." A reported bug is
handled the way a feature is, with a red step first and no tracker:

1. A **regression check** is a linked check with a bug: `@proves("VT-012", purpose=…, bug="<his words>",
   reported="YYYY-MM-DD", source="<note path#heading, or chat>")`, or a story's `parameters.proves` entry as an
   object `{ purpose, bug, reported, source }`. `bug` requires `reported` and `source`; the mark refuses without them.
2. It adds no state: a regression check is pass or fail. Its row wears a small bug glyph; its peek leads with
   "Reported Oct 16: “…” (source)", then the purpose, then pass or fail and the run's sha.
3. A feature with any says "N bugs · M still failing": distinct reports (one report guarded by three checks is one),
   failing while any of its checks fails.
4. A bug **reported but not reproduced yet** is a `> [!quote] 🐞 Bug — YYYY-MM-DD` callout in the feature note's body
   (his words in quotes, then `Source:`). `spec gaps` lists it as "reported, no failing test yet" until a regression
   check on that feature carries the same words (case, spacing, quote marks and a final full stop ignored).
5. The agent's procedure (the `vibetracks` skill): find the feature; reproduce as a failing test and keep the red sha;
   find the boundary and sweep siblings; fix; `spec run` green; the review packet shows red → green with both shas.
   A regression test is never deleted or weakened. A feature request is the same path minus the red step.


## Views and debug runs (addendum, Oct 16)

Zach: "in each feature there's an option to run in headless mode vs with debug outputs, and then the results can appear
so you can see them when you click on a given test. Those results can be quite media rich, or even link to external
URIs." And: "we allow them to appear multiple times ... One view is completely flat, one view is organized as you have
done it now ... if you allow multiple entries, you can get double counting." The lane also takes the first three steps
of Proposal E in the Oct 16 process research ("the tree is the spec; intake fills it").

1. **Placement without double counting.** A feature sits under every one of its `vibe-areas` (a `vibe-parent` feature
   stays one placement, under its parent); a test under every feature it proves. A row placed twice wears a quiet
   "also under …" chip. Every roll-up counts distinct tests (`_roll` unions ids), and the KPI's area slices count a
   test once per area (`series_points`), so a second placement never adds to a total.
2. **Four views** of the same tests, a segmented control on the Spec tab, remembered per viewer (localStorage): By
   feature, Flat (every test once, with a filter and a sort), By suite / file, and Failing first (the tree, each level
   ordered fail → not run yet → pass → no tests, failing branches open). The views are derived in the page from the
   one vt-spec-tree/1 document; nothing new is stored.
3. **`spec run --mode headless|debug`.** Each Spec-tab row has Re-run and Re-run with debug; `POST /spec-run` takes an
   allowlisted `mode` beside its ids. Every suite run gets `<results>/artifacts/<run_id>/`, one folder per test
   (vibetracks/spec/artifacts.py). Debug sets `VT_SPEC_DEBUG=1` (`VITE_VT_SPEC_DEBUG=1` for Storybook): a browser
   harness keeps a Playwright trace and a video per context and a screenshot per check (`spec_debug(stem)` in the
   harness); a story wrapped in `debugShot` (storybook/lib/spec-debug.js) keeps its screenshot; Vitest keeps a
   screenshot of every failing story in either mode (`--attachmentsDir`). A Python test keeps a log or a picture with
   `attach()` and a URL with `link()`, in either mode; both do nothing outside a run.
4. **The result format is ours, in Allure's field names.** Each item row gains `attachments: [{name, source, type}]`
   and `links: [{name, url, type}]` (Allure's test-result fields) and vt-kpi/1's `media: [{kind, path, caption}]` (0005),
   so the KPI drill-down shows a test's images and video with no change to `vibetracks/kpi`. WHY not Allure itself
   (allure-pytest, allure-playwright, allure-vitest): one more runtime dependency per runner and a second result file
   beside ours, for a viewer we do not use; the field names keep the door open.
5. **`GET /spec/artifact?track=&path=`** inside the `/spec` mount serves one file under `<results>/artifacts` (Range
   for video; images, video and text inline, text always as `text/plain`; anything else, a trace included, as a
   download). It refuses an absolute path, a `..` part, or a path that resolves outside (a symlink). The peek shows a
   trace as a download plus the exact local `npx playwright show-trace <path>`; a trace is never uploaded.
6. **Red first.** `history.json` keeps each bug test's first red and first green, each with its run, sha and a hash of
   the test file as it ran. A bug test with no red says **never seen red** (the row, the peek, `spec gaps`); when the
   file's hash differs between red and green the peek and `spec gaps` say **test changed with the fix — check it
   wasn't weakened**. WHY a hash and not `git diff`: the red may have run on a dirty tree or a scratch commit. A history
   seeded from older runs has no hash, so that verdict stays undecided rather than guessed. Notes, never states.
7. **`spec brief VT-0xx`** prints one feature's words, its tests with purposes and last results, its open 🐞 reports and
   the PEPs that mention it: the context pack an agent reads first (the `vibetracks` skill's "Intake").

Rejected: a new state for "never seen red" or "debug" (states stay pass, fail, not run yet, no tests); re-running one
test (a suite's latest run still defines its set of tests); uploading traces anywhere.


## Processes (addendum, Oct 20)

Zach: "When I run tests, I think it would be cool if a bottom panel popped up like in an IDE that showed the results, and
potentially as you run different processes you would see them there." The reference is VS Code's Panel (and JetBrains'
Run tool window); the same day he asked to see Claude Desktop's side panel and other options beside it.

1. **A process registry, one JSON file per process** (vibetracks/spec/registry.py), under the results home:
   `$VIBETRACKS_SPEC_HOME/_processes/<id>.json` (default `~/.local/share/vibetracks/spec/_processes/`). The `_` keeps it
   clear of track slugs, and a test that points `VIBETRACKS_SPEC_HOME` at a temporary folder never lands in the real
   panel. The newest 60 are kept; a running one is never pruned.
2. **The shape is a small generic contract**, so a later runner appears with no UI change: it writes its own record.

   ```
   {schema: "vt-process/1", id, kind, label, track, state, started_at, ended_at,
    log_url, results_url, cancel: {route, body} | null, ...the runner's own fields}
   ```

   - `state` is `queued`, `running`, `passed`, `failed` or `cancelled`. A `queued` or `running` record whose pid is gone
     (or is no longer a vibetracks process) reads as `failed` with a `note`; a read never rewrites the file.
   - `log_url`, `results_url` and `cancel.route` are relative to the backend's root; the page prefixes `../`.
   - A spec run adds `pid`, `origin` (`page` or `terminal`), `suites`, `target`, `mode`, `log`, `head_line`,
     `invocation`, `progress` (`{suite, suite_started_at, done: [...], passed, failed, skipped, run}`), `run_ids`,
     `child_pid` (the suite running now), `exit_code` and `created` (epoch seconds; the order).
3. **`GET /processes[?track=]`** (vibetracks/home/processes.py, one line in clank/backend/mounts.py) lists them newest
   first, the contract's fields first. GET only.
4. **Who writes.** `POST /spec-run` writes the record before it starts the runner (`queued`, then `running` with the pid)
   and hands the id over in `$VT_PROCESS_ID`; the runner keeps `progress` up to date and writes the final state; the
   backend closes a record the runner left open (killed, or failed before it could). A `spec run` from a terminal writes
   its own record with `cancel: null` (this backend did not start it). One writer at a time, by construction.
5. **The combined log.** The runner copies each suite's output into one log as it is written (a quarter-second poll of
   the suite's own log): stdout, which is the backend's `rerun-*.txt`, or `logs/<process id>.txt` from a terminal.
   `GET /spec/log?track=&process=` serves it; with `&offset=<bytes>` either log route answers only what the file gained
   after that offset, with `X-Log-Start` and `X-Log-Size` (at most 512 KB per answer, the newest; a file shorter than the
   offset was replaced and is answered from its start).
6. **`GET /spec/results?track=&process=`** (vt-process-results/1): the record, each finished suite's numbers and tests
   (failing first; a test's `id` is the tree's check id, so it opens the same peek), the suite running now and the ones
   still to run.
7. **Stop.** `POST /spec-run {track, action: "cancel", process?}`, behind the same loopback, Origin and JSON checks as a
   start: SIGTERM to the runner's process group. The runner stops its suite (SIGTERM to the suite's own group, SIGKILL
   after 8 s), keeps its partial log, writes no row for the suite it stopped (a suite's latest run defines its set of
   tests, so a partial one would hide the tests it never reached) and records `cancelled`; the backend SIGKILLs the
   runner and its suite if they are still there 15 s later. 409 when nothing of that track is going from here.
8. **The panel** (vibetracks/home/static/panel.js): Test results · Output · Processes, built once, in one of three docks
   switched from the bottom-right Prototype drop-down: V1 VS Code's panel (the default), V2 Claude's side panel with a
   Background tasks card, V3 a status pill. VS Code's conventions: Ctrl+J toggles it; it opens on a run's start with the
   results in front (`testing.openTesting: openOnTestStart`) and never takes the keyboard from a field; the sash height is
   remembered; maximize fills the main area; Output has a channel picker, follows the tail unless scrolled up or locked,
   renders ANSI colours (ansi_up 6.0.6, vendored), finds with Ctrl+F (the browser's Custom Highlight API) and clears its
   view. Esc closes it only when it is the innermost layer (0006). It lives on `<body>`, outside the home's re-render,
   and polls `GET /processes` every second while a process runs, else every 10 s.

Rejected: xterm.js for Output (a test log is lines, not an interactive terminal: 489 KB plus a search addon, against
23 KB), a split library for the sash (native pointer events, about 40 lines), stopping a run started from a terminal
(this backend did not start it; its record says `cancel: null`), and keeping a stopped suite's partial results.
