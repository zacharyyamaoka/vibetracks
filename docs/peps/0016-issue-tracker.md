---
type: decision
id: "0016"
title: "The issue tracker: issues are feedback from reality, both states computed, one agent per issue"
package: vibetracks
status: proposed
date: 2026-10-28
tags: [decision]
---

# 0016 — The issue tracker: issues are feedback from reality, both states computed, one agent per issue

- **Status:** proposed 2026-10-28; built on lane `lane/vt-issues` from `claude/vibetracks-contracts` @ 311d2f5, not
  merged.
- **Source:** Zach, 2026-10-28, on the design note "Vibe Tracks — Bugs, Work Board and Agent Intent (Prior Art +
  Design, 2026-10-28)" (vault, `Sources/Notes/`) and its report
  (`reports/media/vibetracks-bugs-work-intent-2026-10-28/index.html`, main checkout, not in git). His verdict is binding
  and quoted in §1.
- **Builds on:** 0007 (tests are the spec; red first), 0009 (the tree is the spec), 0011 (P6: views only read the
  bundle; records are said, never measured), 0012 (counted runs are release runs on main), 0013 (the dataset and the
  `.base` are the contract with data-ui), 0015 (producer freshness; its stale need is replaced here, §4).
- **Supersedes:** vt-bug/1 as the file a producer writes (still read, §2.1); PEP 0015 §2.2's stale need (§4).

## 1. Zach's verdict (2026-10-28)

- **The name and the frame.** "Issue Tracker is maybe the more general term: a bug, a failure, a customer etc. Issues
  are like feedback from reality." "Bugs are actually like little presents! I want to make them first class." Kaizen:
  issues accumulate and are improved slowly, so the headline is how many are solved.
- **No intent cards.** "in terms of forward looking that is captured in the roadmap plan, we don't need this low level
  intent card I don't have time to review these things. it should just do what it wants as long as its meeting the
  test." The design's next / why / plan / ask fields and its proceed-unless-you-object asks are cut entirely.
- **Traceability "seems reasonable".** Each issue links to spec items with tests; its proof goes unguarded → red →
  green (watching) → closed, plus regressed; the page counts how many are solved.
- **The board is one view of many.** "the board I think is a nice view but remember that is just one of such views you
  could also see it as a table type thing." One list, switchable views (Table, Board), the way Notion and Linear do it.
- **The work state stays:** claimed → in progress → done, exactly one agent per item and its name shown, enforced by a
  lease renewed only by observed activity. The design's defaults: a 30-minute lease, at most 2 in progress per account.
- **No review limit** (his word on the defaults, later the same day): "these seem reasonable. I would say don't limit
  items for me to review though, they can stack and queue up as long as is needed." The design's "review ≤ 3" is not
  built; in review has no cap.
- **Built-in diagnostics.** "if you are expecting an update every X its like detecting stale things... they can
  automatically add bugs.. its like built in diagnostics." A stale producer files an issue by itself (§4).

## 2. The contract (additive)

### 2.1 `vt-issue/1`: `<producer>/issues.jsonl`

- One line per version of an issue, append-only, **the latest line per id wins** (by `t`; on a tie the later line).
  Written only by the producer (ClaudeParty's KPI monitors, a support inbox's exporter, …), never by a person or by vt.
- **Its fields are vt-bug/1's plus `kind`:** `schema`, `id` (stable: the same failure mode is the same id), `t`, `kind`,
  `title`, `reported`, `source`; optional `kpi` (nullable: a customer's report has no KPI), `feature`, `severity`,
  `occurrences`, `last_seen`, `impact`, `repro`, `test`, `clean_days` (default 3), `links`.
- **`kind`** is one of `bug`, `failure`, `regression`, `stale`, `customer`, `feedback`, and extensible: any other
  lowercase word is kept as written and shown as written.
- **`bugs.jsonl` is still read.** Every vt-bug/1 line is an issue of kind `bug`; when the same id is in both files the
  latest line wins and an `issues.jsonl` line wins a tie. vt-bug/1's schema says it is superseded but read, and its
  lifecycle words map onto this one (open = unguarded or red; fixed_watching = green). `vt check` validates
  `issues.jsonl`; it does not start validating `bugs.jsonl` (a producer's existing lines must not turn red).
- **Nothing in this file is a state.** Proof and work are computed by `vt state` (§3).

### 2.2 Leases: `vt-record/1` claims (where claims already live)

- `vt claim <track> lease --target issue:<id> [--epoch N]` and `vt claim <track> release --target issue:<id>`: a claim of
  kind `lease` or `release` that targets one issue. `epoch` (optional, integer ≥ 0) is the issue's epoch as the agent
  read it from the bundle (0 when no one ever held it).
- `vt claim <track> done "<words>" --target issue:<id>`: the holder says the work is done; it is checked against main
  like any done claim (agrees once the proof is green or closed).
- A lease is **the one state an agent asserts**, and it lapses on its own. Leases and releases are an issue's work state
  and are not listed among the track file's claims; a done claim on an issue is.

## 3. What `vt state` computes

### 3.1 The proof state (read on main)

Guards are the issue's `test` (the spec producer's item id, PEP 0007). Only **counted runs** move the proof: release
runs (`facets.channel == release`, PEP 0012), clean, in the track's own producer folders, and only runs at or after
`reported` (a test that passed before the issue existed proves nothing).

| state | exactly when |
|---|---|
| `unguarded` | no test names it: it needs a failing test first |
| `red` | its test is not passing on main's latest counted run (failed, or not run since it was reported), and it never was green since it was reported |
| `green` (watching) | its test passes on main; fewer than `clean_days` since the first green run of the current streak |
| `closed` | its test has passed on main for `clean_days` with no new occurrence (`last_seen`) after the fix went live |
| `regressed` | it was green, and then its test went red on main, or a new occurrence came after the first green run (Sentry's rule: a regression counts only after the fix is live). Same id. |

"Never seen red" (PEP 0007's red-first rule) is a note on a green or closed issue whose test no counted run saw failing,
never a state. Spec items are the issue's `feature` plus the features its test proves (the test row's `features`).

### 3.2 The work state (one agent per issue)

Leases are folded in the order they were said (`ts`; the writer host's ingest order across machines):

- **One holder.** A lease while another holder's lease is live loses ("lost the race"); the history says who held it.
- **Fencing.** A lease that names an epoch the issue has left loses; each lease taken bumps the epoch.
- **Renewed only by observed activity.** The holder is its agent session (`by.sid`); the lease is renewed by that
  session's beats (`vt-event/1`), each within the TTL of the last. A gap longer than the TTL ends it (it lapsed there,
  and later activity does not revive it); saying `lease` again renews nothing. A release ends it at once.
- **Per account.** A lease is refused while its account (`by.account`) holds 2 issues claimed or in progress; one in
  review frees its slot.

| state | exactly when |
|---|---|
| `ready` | no live lease (its last lease lapsed or was released, said in the why) |
| `claimed` | a live lease with no activity of its session since it was taken |
| `in_progress` | a live lease renewed by its session's activity |
| `in_review` | its holder said done (after taking the lease and after the proof last went red), main not passing yet; **no limit** |
| `done` | the proof on main is green or closed |

Defaults (`issues.py`, from the design note §7): `LEASE_TTL_S` 1800, `IN_PROGRESS_PER_ACCOUNT` 2, `CLEAN_DAYS` 3. A lease
is `{holder, acquired, renewed, ttl, epoch, expires}`.

### 3.3 In the bundle

`state.json` gains `issues` (vt-state/1, owner bundle only), **only when there is one** (every bundle without issues is
byte for byte what it was): `items` (each issue with `track`, `folder`, `kind`, `title`, `severity`, `reported`,
`last_seen`, `occurrences`, `source`, `kpi`, `repro`, `filed_as` (`vt-issue/1`, `vt-bug/1` or `core`), `spec`, `tests`
(each with its result on main, sha and time), `proof` `{state, why, since, clean_days, watching_day, closes, notes}`,
`work` `{state, why, holder, lease, history}`), `counts` (`total`, `solved` = closed, `open`, per proof state, per work
state, per kind) and `rules` (the defaults). Ordered regressed, red, unguarded, green, closed, then oldest first.

## 4. Built-in diagnostics: a stale producer is an issue, and the need is gone

A producer folder with a catalog judged by PEP 0015's freshness (`cadence_s`, or `unit_of_iteration: day`) files an
issue of kind `stale` by itself, `filed_as: core`, id `stale-<folder slug>` (stable), when its write history has a gap
longer than the stale bound (`rules.stale_after_s`, the one rule freshness uses) within the last 30 days. Its guard is
the built-in check `freshness:<folder>`: red while stale, green once the producer writes again, closed after 3 quiet
days, regressed when it goes stale again (occurrences = the gaps). One issue per folder, naming how many of its KPIs
went stale (PEP 0015's calm rule). The history is read from the unsettled series, so a producer that appends a running
line each 15 min is not mistaken for a daily one.

**Decision: the issue replaces PEP 0015's stale need.** WHY:

- One fact, one object. A need and an issue for the same stale producer are the two machines the design note warns
  drift apart (Jira's status vs resolution).
- A need only waits on a person and vanishes when the producer writes again, so "solved" could never be counted. The
  issue keeps a stable id, counts occurrences, closes on evidence and can regress.
- An agent can take an issue (a lease); a need waits on Zach. "I don't have time to review these things": a stale
  producer is work for an agent first, so it no longer counts in "waits on you" or makes the state word "needs you".
- The pace a producer declares stays visible where it was: each KPI's "updated N ago" and the amber late/stale words
  (PEP 0015 §3) are unchanged.

The cost: an ack no longer dismisses a stale producer. The remedy the issue's repro names stays the same: run the
producer again, or declare a slower `cadence_s` if that pace is expected.

## 5. The page

- **Issues** in the sidebar under Review (`#/issues`), with vt state's open count.
- **One list, two views** (Zach: "just one of such views"): data-ui's own view tabs over **Table** (every issue, its
  kind, proof, work, holder, spec items, tests on main, track, reported) and **Board** (one column per work state, left to
  right; each card wears its proof state, the second dimension, and its holder). The last view picked is remembered per
  viewer. No drag: both states are computed.
- **The head** says how many are solved ("1 of 8 solved · 7 open · …"), every number vt state's.
- **An issue's detail** is data-ui's side peek: its proof and why, its tests with their results on main, its spec items,
  its notes; its work, why, holder and lease; where it came from. The peek docks beside the list from 1000 px of list and
  overlays below that; its edge drags (and moves 16 px per arrow key), and its width is remembered (data-ui CONTRACT
  §11, `data-ui/panel-width/peek:vt-issues-views`), as every side panel must.
- **The seam is PEP 0013's:** the dataset `vt-dataui-issues/1` (built in the page from state.json, `static/issues.js`,
  renaming vt state's fields and deciding none) and `static/issues.base`. The kit stays vendored whole and unpatched.
- `core.js` gains one route (`issues`) and one icon; the rest is in `issues.js`, `issues.css` and `issues.base`.

## 6. What changes around it

| Today | Change | Why |
|---|---|---|
| PEP 0009 rejects bug ids | Issue ids come back, and nobody types them: a producer mints one per failure mode; vt state mints `stale-<folder>` | the board, the lease and the solved count need an identity to join on |
| PEP 0009 rejects ticket states | Both states are computed; nobody sets them. The lease is the one asserted state, and it lapses on its own | "State should be derived never claimed" (Oct 6) |
| PEP 0009 rejects severity | `severity` is the producer's measurement, shown, never used to rank | the producer already writes it |
| PEP 0015 §2.2's stale need | replaced by the stale issue (§4) | one fact, one object |
| The README's "does not act as a ticket tracker" | it still does not: no one types an issue or moves it | issues are filed by producers and proved by tests |
| The design's intent card, plan, asks with defaults | not built | Zach: "we don't need this low level intent card" |
| The design's review ≤ 3 | not built | Zach: "don't limit items for me to review" |

## 7. Why these options (criteria first)

| # | Criterion | Weight |
|---|---|---|
| C1 | Derived, never claimed: proof from main's counted runs, work from leases renewed by observed activity | 30 |
| C2 | One agent per issue, named, and the solved count | 25 |
| C3 | Additive: every producer, bugs.jsonl line, bundle and story unchanged unless it opts in | 20 |
| C4 | Stock parts: data-ui's views and peek, vt-record/1's claims, PEP 0015's freshness rule | 15 |
| C5 | Calm: one list, one count, nothing new waits on Zach | 10 |

| Option | C1 | C2 | C3 | C4 | C5 | Total |
|---|---|---|---|---|---|---|
| **A. vt-issue/1 + lease claims + data-ui Table/Board** | 5 | 5 | 4 | 5 | 5 | **96** |
| B. Issues as needs (vt-need/1 with a lifecycle) | 3 | 2 | 4 | 4 | 1 | 58 |
| C. A hand-rolled board with its own lease store | 4 | 5 | 3 | 1 | 4 | 69 |

C3 is 4, not 5, because the stale need is replaced (§4): a track with a stale producer no longer waits on Zach for it.

## 8. Checks

- `tests/test_issues.py`: the proof table (12 cases), the stale history, the lease table (10 cases: one holder, lapse,
  renewal by activity, no renewal by saying so, release, fencing, the account limit), the invariant "never two holders"
  over a contested history, the work states, **a mutation proof** (11 one-line mutants of `issues.py`, each loaded as a
  module and each caught by the case tables), vt state over `fixtures/issues` (every issue's kind, proof, work, holder
  and file, the counts, the lease and who lost the race, a done claim checked against main, both validators), no review
  limit (five in review at once), bugs.jsonl still read, the schemas (vt-issue/1, vt-bug/1, lease records), `vt claim
  lease/release` end to end, and the page's seam (the `.base` read by data-ui's own reader, the dataset under node).
- `tests/test_kpi_live.py`: PEP 0015's stale-need cases, rewritten as the stale issue (red, its line, green then
  regressed with the same id, closed after three days, the words, no issue for a late producer).
- `storybook/stories/pages/Issues.stories.js` over `storybook/fixtures/bundle-issues` (vt state over `fixtures/issues`):
  the Table's rows against state.json, the Board's columns in order with vt state's counts, the detail's contents, the
  peek's keyboard resize and its remembered width, the remembered view, the empty state.

## 9. Gaps

| id | gap | here |
|---|---|---|
| I-1 | A share's export does not carry `issues` (the export's state.json is an allowlist of summaries) | owner bundle only |
| I-2 | `vt next` (the design's leased queue) and `vt brief` listing a track's issues | an agent reads the bundle or `vt state --json`; it leases with `vt claim` |
| I-3 | One guard per issue: vt-bug/1's `test`. More tests per issue need a contract field (`tests[]`) or `@proves(…, bug_id=)` | spec items are already several (the test's features) |
| I-4 | Renewal reads session beats only; commits on the issue's lane and spec runs do not renew yet | beats are what every adapter writes |
| I-5 | "Fix went live" is the first green counted run on main, not the deployed checkout | ClaudeParty's `claude-hub-sidebar` HEAD would be a producer's to say |
| I-6 | The "no test needed" exit (a person's ack out of the solved denominator) | not asked for |
| I-7 | The vendored data-ui pin (1e73a7a) predates its §15 toolbar (`toolbar="bar"`, `views="tabs"`); the tabs are the widget header's | re-vendor, then set the two attributes |
| I-8 | A regression does not bump the epoch; a done claim said before the proof last went red no longer counts instead | invariant 4's intent, kept by the done claim's time |
