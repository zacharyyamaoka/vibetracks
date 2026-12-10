---
type: decision
id: "0019"
title: "Black-box design: spec items, iterations, four tabs"
package: vibetracks
status: proposed
date: 2026-10-29
tags: [decision]
---

# 0019 — Black-box design: spec items, iterations, four tabs

- **Status:** proposed 2026-10-29; the contract and the computation built on lane `lane/vt-iterations` from `main` @
  5b5fb88, not merged. The four-tab page (§6) is specified here and built by the next lane, which reads the bundle
  shape in §5.
- **Source:** Zach's Daily Note, Oct 29 2026, "# Spec" and the iteration text after it, with the two `[!ai]` callouts he
  answered ("Sharpened: one requirement record…" and "Sharpened: an iteration is a candidate…"). His acceptance of the
  direction, relayed by the dispatcher the same night: "continue working until you finish building out this new kinda
  direction for vibe tracks".
- **Builds on:** 0007 (`@proves`, the feature tree), 0009 (the tree is the spec), 0011 (§2.5 records are said, never
  measured; §6 display only), 0012 (counted runs: release, clean, on main), 0014 (the Overview is a landing page), 0016
  (an issue's proof and work), 0018 (feedback).
- **Changes:** PEP 0009's "rejected: priority fields": importance comes back as the requirement's verb (§2), not a field.
  Zach's standing rule against FR ids and requirement rows: Vibe Tracks' spec items are the one exception the callout
  recommended (a spec item is joined to its test and its result is computed, so it cannot drift silently); about-me is
  not edited ("If you say nothing, I won't touch about-me").
- **Closes:** PEP 0018's gap F-1 (a person's row could not be guarded): a row names the spec item it `became`, and its
  proof follows that item.
- **Evidence (a copy of the owner space, 2026-10-29; the real one untouched):** it holds no spec item yet, so no track
  has `iterations` (by design, §2.2). With six items added to the copy through `vt spec vibetracks add` (four shalls on
  real browser checks and `checks_passing`, a should, a deferred), Vibe Tracks backfills 1 iteration, G1-1 at
  f4c0024a (the space's one counted release run, Oct 20), `failed` (VT-041.1's check fails there); shall % 50.0 (2 of
  4; `checks_passing` has no counted point on main, so its shall is unverified). The block costs 5 ms of a 3.3 s pass.

## 1. Zach's words (2026-10-29)

- "Vibe tracks is really like about doing black box design. Its all about Descibring what you want... Feedback is way to
  do that iternatively. KPI's are a very powerful way to do that. Specs basically like lay out the design space from a
  top down level..."
- "All Feedback basically ends up becoming a Specification, and that specficiaton should then get a test so we have it..."
- "Specs become like the gates often they tell you what is allowed or not. Some of the specs of course are basically
  like KPI's as well.. its like Must be between this range etc.. As low as possible.. that is not a Spec that is like
  something to optimize..."
- "Each Specification has what? A ID, A Short Description of what it is... Must vs Shall... A longer Description, Tests,
  Tag with Important Level: Must Have (Essential), Nice to Have, Low Important/Future Scope"
- "we also want to be able to like sort thes in a bunch of different ways: By feature, Flat no sortation, By date added,
  Failing first, etc."
- "All Specs are likend to sources wether that is a feedback entry, or somethinig in my vault, or something I said, or a
  research paper, etc. very important"
- "I want this concept of Iteration... what if you have like parralel branches? thats fine you can show multilpe results
  per like iteration step if you are doing a parralel search algorithim. Iterations can be linked to a commit, or
  multiple commits, etc... Iterations should have like a id that always increments GEN1-1 and the secondary Id can be
  like the version of it"
- "We can switch what thoose top graphs are. ONe oculd be like % of spec that is passing. One could be its score on a
  weighted sum of some of the Kpi objectives, etc. So first tab is overview."
- "I guess I don't really care about activity... that could just be noise.. what I care about is iterations. and
  evaluation..." and "So Vibe Tracks is not software diaginstiics and monitoring. Its really a tool for doing black box
  design."
- "My goal is to be able to use vibe tracks for like any product develop thing moving into the future."

The callouts he accepted add three rules used below: the verb carries the importance (Must = shall, Nice to have =
should, Future = deferred); an iteration is a candidate plus its evaluation under a frozen ruler; and "if the number can
move without a new iteration, it's monitoring, not evaluation."

## 2. Criteria

| # | Criterion | Weight |
|---|---|---|
| C1 | Black box, any track: what is wanted and how it is verified, never how it is built; a rig, the vault or ClaudeParty as well as a repo | 25 |
| C2 | Computed, never claimed: every result and verdict from counted runs and measured points | 25 |
| C3 | One shape with what exists: records like feedback, `@proves` and counted runs, PEP 0016's lifecycle | 20 |
| C4 | Additive: every bundle, record and story without it byte for byte what it was | 15 |
| C5 | Readable ids and a lineage that never breaks | 15 |

### 2.1 Where a spec item lives

| Option | C1 | C2 | C3 | C4 | C5 | Total |
|---|---|---|---|---|---|---|
| **A. A `vt-record/1` of type `spec`, folded like feedback** | 5 | 5 | 5 | 5 | 4 | **97** |
| B. The track note's front matter (`vibe-spec-items`), edited through `vt set` | 5 | 5 | 3 | 4 | 4 | 86 |
| C. A producer's file (`spec.jsonl`) | 4 | 5 | 2 | 5 | 4 | 80 |
| D. The feature notes' front matter in the repo (`features/VT-*.md`), carried by `tree.json` | 1 | 5 | 3 | 5 | 5 | 72 |

D was the dispatcher's recommendation, and it scores lowest on the criterion Zach named last: only a repo with feature
notes has a place for one (the Digital Brain, a bench rig and ClaudeParty's design space have none), and a spec item
would exist only after a commit landed on main and the spec runner rewrote `tree.json`, so feedback could not become a
spec item from the page in one step. B makes two items edited on two machines conflict on one note's sha. C puts a
person's words in a file only code writes. A is exactly PEP 0018's shape: any host, a person or an agent (`by` says
which), latest wins field by field, shown on the next tick. The feature tree stays the grouping: an item names its
`feature`, and its id is that feature's with a number (`VT-076.1`). A's C5 is 4: two machines minting the same id
between syncs is refused, not merged (§3.1).

### 2.2 The other forks, each decided

- **How an item links its tests: one shape, the spec producer's item ids on counted runs.** No second test system. The
  link is named either on the item (`tests: [...]`) or on the test, by PEP 0007's marker naming the item:
  `@proves("VT-076.1", purpose="…")`. The marker now takes a spec item's id; the run's row carries it in `features`,
  vt state links by it, and the feature tree places the test under VT-076 (no "not a feature note" problem).
- **Iteration ids are names by position; references are stable keys.** Every candidate in time order: serial ones take
  the next generation, a child its parent's plus one, a sibling its sibling's. `G<gen>-<variant>` is deterministic for
  the same inputs (the dispatcher's "deterministic ids by commit order"), and references between candidates are keys
  that never move (`main:<sha>`, `it-<8 hex>`, `<producer folder>#<id>`). The cost, named: an older commit backfilled
  later takes its place and the names after it move up by one; no lineage breaks.
- **An iteration exists only under a ruler.** A track has `iterations` when it has an active shall, a `vibe-objective`
  or a declared candidate. WHY: an iteration is a candidate plus its evaluation; with nothing to evaluate against, a
  track's commits are a log, and the Commits ledger (PEP 0012) already is one. It also keeps C4.
- **What evaluates a candidate.** A commit on main: its counted release runs (PEP 0012). A declared candidate: the clean
  runs at its commits, of any channel, because a candidate off main is measured by its own lane's run, which still never
  enters main's headline. A KPI: only a point whose `source.code_sha` names one of the candidate's commits, or what a
  producer measured on it (`iterations.jsonl`). A point that names no code is monitoring, never attributed. A record
  never carries a measured value (PEP 0011 §2.5).
- **The objective is lexicographic.** Feasibility first (an active shall failing: `failed`), then the objective; the
  shalls are never in it ("a weighted sum lets a big gain on one objective buy back a broken constraint"). Default:
  the shall %. A note may name one spec item (a should with a KPI to minimize or maximize) or a few KPIs with weights;
  a term not measured makes the objective null, never a partial sum.
- **Analysis, inspection and demonstration** are verified through a test or a KPI that carries their evidence (a
  harness test that records the demo, a KPI an analysis writes); with neither they are unverified. A person's
  inspection verdict is not evidence yet (gap G-1).

## 3. The contract (additive)

### 3.1 A spec item: `vt-record/1` type `spec`

```
{type: spec, track, by, kind: added | edited, target: {kind: spec, id: "VT-076.1"},
 statement?, description?, verb?: shall | should, verify?: test | kpi | analysis | inspection | demonstration,
 status?: active | deferred, feature?, sources?: [{kind: feedback | note | quote | paper | url, ref?, text?}],
 tests?: [<item id>], kpi?: {id, op: < <= > >= between minimize maximize, value? | low?, high?}, withdrawn?}
```

- `kind: added` makes the item and must carry `statement`, `verb` and `verify`; its `ts` is `added`. `kind: edited` sets
  only the fields it carries (latest wins, by `ts`, then the order read). `sources` and `tests` are replaced whole by
  an edit that carries them. `withdrawn: true` takes the item off the list (the records stay); `false` puts it back.
- **Ids** match `^[A-Za-z0-9][A-Za-z0-9_-]{0,63}(\.[0-9]{1,4}){1,4}$`: `VT-076.1`, a derived requirement on a child track
  `VT-076.1.2`, a track's own `robotdx.3`. The verb mints one more than the highest number under its prefix (the
  `feature`, else the track's id), withdrawn ids included, so none is reused. A second `added` of an id is refused and
  said in the track's problems, never merged.
- A quote's words are its `text` (`ref` says where); every other source has a `ref`.

### 3.2 A feedback row's `became`

`vt-record/1` type `feedback` gains `became` (a spec item id, or null to clear), for a person's row (`kind: filed`) and
for an override of a producer's row. Latest wins as for every feedback field.

### 3.3 Iterations

- **Declared** (`vt iteration … add`): `vt-record/1` type `iteration`, `kind: added | edited`, `target: {kind: iteration,
  id: it-<8 hex>}` (minted once), `commits`, `branch?`, `title?`, `parent?` (a key), `sibling_of?` (a key), `withdrawn?`.
  No score, no verdict, no generation.
- **Measured elsewhere** (a rig, a search's own harness): `<producer>/iterations.jsonl`, **`vt-iteration/1`**
  (`schemas/vt-iteration-1.schema.json`, checked by `vt check`): `{schema, id, t, title?, commits?, branch?, parent?,
  sibling_of?, kpis?: {id: number | null}, tests?: {id: pass | fail}, links?}`. The latest line per id wins; the
  candidate stands at its first line's time, so measuring it again never moves it. A producer never writes a verdict or
  a generation: both are computed.
- **The ruler's objective**: the note's **`vibe-objective`** (`vt-track/1`; an edit key, so `vt set <track> objective …`
  writes it): one spec item id, or `{kpis: [{id, weight?, direction?: minimize | maximize}]}` (a direction left out is
  the KPI catalog's: lower is minimize, higher maximize).

### 3.4 The verbs

```
vt spec <track> add --shall|--should "<statement>" --verify test|kpi|analysis|inspection|demonstration
                    [--feature VT-076] [--id VT-076.3] [--description "…"] [--test <id> …]
                    [--kpi "<id> <op> <value>" | "<id> between <low> <high>" | "<id> minimize|maximize"]
                    --source feedback:<id> | note:<ref> | quote:<words> | paper:<ref> | url:<url> | <json> …
                    [--from-feedback <row id>] [--deferred]
vt spec <track> edit <id> [--statement "…"] [--shall|--should ["…"]] [--verify …] [--feature …] [--test …] [--kpi …]
                    [--source … (adds)] [--from-feedback …]
vt spec <track> defer <id> | activate <id> | withdraw <id> | list [--json]
vt feedback <track> edit <row> --became VT-076.1          ('' clears it)
vt iteration <track> add --commits <sha>[,<sha>…] [--parent G4-1|<sha>|<key>] [--variant] [--title …] [--branch …]
vt iteration <track> edit <key> [--title …] [--commits …] [--parent …] | withdraw <key> | list [--json]
```

- `add` needs a source (Zach: "very important"); `--from-feedback` is a source and the row's `became` at once (two
  records). A shall with minimize or maximize is refused ("a shall needs a bound"), as is `--verify kpi` with no KPI.
- `--parent` takes an id as the bundle numbers it now, a commit, or a key, and stores the key. `--variant` makes a
  sibling of the newest candidate.
- `POST act/feedback` takes `became` (a spec item the bundle shows on the track, or null), alone or with the other
  fields. The page's writes for spec items and iterations are the next lane's (G-4).
- `vt spec run|gaps|tree|brief|backfill` are PEP 0007's and unchanged: the runner's verb comes first, a spec item's
  track comes first.

## 4. What `vt state` computes (`core/spec_items.py`, `core/iterations.py`, `core/blackbox.py`)

### 4.1 Each item's result (computed, never claimed)

| verb | verify | evidence | result |
|---|---|---|---|
| shall | test | every linked test passes in the latest counted run on main | `pass` |
| shall | test | any linked test fails there | `fail` |
| shall | test | none linked, or one not run on main yet | `unverified` |
| shall | kpi with a bound (`<` `<=` `>` `>=` `between`, edges inclusive) | the KPI's latest counted value (the tile's) | `pass` / `fail`; not measured: `unverified` |
| shall | kpi `minimize` / `maximize` | — | `unverified` ("a shall needs a bound") |
| should | test, or kpi with a bound | as for a shall | `pass` / `fail`, never in the shall % |
| should | kpi `minimize` / `maximize` | the KPI's latest counted value | `measured` (its `value` and `direction`); not measured: `unverified` |
| any | analysis, inspection, demonstration | its linked tests, else its KPI | as above; with neither: `unverified` |
| any | any, `status: deferred` | — | `deferred` |

Linked tests are the ones the item names (by item id, with or without its `<suite>:`) and the ones whose `@proves`
names it. Each item also carries `lint`: the requirement attributes a machine can check (singular: one shall or should
per statement; the verb as written matches the verb declared; a source). Notes, never states.

### 4.2 `spec_score`

`shall_pct` = active shalls passing / active shalls, in percent, one decimal; null with none (never 0). Beside it the
counts per verb and result, `should_objectives` and `deferred`.

### 4.3 A feedback row's proof follows its spec item (PEP 0018 F-1)

A row (a person's, or a producer's through an override) with `became` is guarded by that item, through PEP 0016's
lifecycle unchanged: the item's verification at each counted measurement since the row was reported (each counted run
on main for a test-verified item, each counted point of its KPI for a bounded one) is the timeline, so the row reads red,
green (watching), closed or regressed. An item that cannot pass or fail (no test linked, an objective, deferred) leaves
the row unguarded and says why. A `became` naming no item of the row's track keeps the row's own guard and reads
`missing`. Each item lists, as sources, the rows that became it (`auto: true`).

### 4.4 Iterations

1. **Candidates:** each commit on main with a counted release run of the declared suites (`main:<sha>`), each declared
   candidate, and each producer line. A declared or measured candidate that names a main commit is that commit's
   iteration (it absorbs it and stands at its place).
2. **Numbering** (§2.2): time order (the main line first on one instant, then the order said); `G<gen>-<variant>`.
3. **Evaluation:** every active item judged on the candidate's evidence (§2.2) by the same rule as §4.1; `shall_pct`
   over the active shalls; the KPIs the ruler reads; the objective.
4. **Verdict**, in order: `failed` when an active shall fails; else `kept` when its objective is strictly better than
   the best kept so far (the first scored feasible one is kept); else `discarded` (not better, or not scored). A failed
   or discarded candidate never moves the best so far.
5. **The ruler** is frozen: the active shalls and shoulds as they are verified now, and the objective with its terms and
   weights. Every candidate is scored under the current ruler (same scorer, only the design varies); `hash` changes with
   anything that scores, never with wording; `frozen_at` is the newest record that changed it.

## 5. The bundle (what the next lane reads)

All of it appears only when the track has it; every other file is byte for byte what it was.

- **`state.json`**: `tracks[].spec_score` (§4.2); `issues.items[].became {id, result, statement?, missing?}`, and
  `issues.items[].spec[]` may say `from: "became"`.
- **`tracks/<id>.json`**:

```
spec_items: [{id, statement, description?, verb, verify, status, feature?,
              sources: [{kind, ref?, text?, auto?, polarity?, title?}],
              tests: [{id, result: pass|fail|not_run, from: item|marker, sha, t}],
              kpi?: {id, op, value?, low?, high?, latest},
              result: pass|fail|unverified|measured|deferred, why, value?, direction?,
              added, added_by: {name, person, agent}, edited?: {ts, by}, lint?: [text]}]      in id order
spec_score: {shall_total, shall_passing, shall_failing, shall_unverified, shall_pct,
             should_total, should_passing, should_failing, should_objectives, deferred}
iterations: {items: [{id: "G5-2", gen, variant, key, parent: "G4-1" | null, t, commits, source: main|record|<folder>,
                      branch?, title?, by?,
                      score: {shall_pct, shall_passing, shall_total, objective, kpis: {id: value|null}, failing?: [id]},
                      verdict: kept|discarded|failed, why, best_so_far}],                    in time order
             best_so_far: [{id, t, value, holder, shall_pct}],      the step line: the best objective, who holds it
             ruler: {objective: {kind: shall_pct|kpi|weighted|spec, title, unit, direction, terms: [{id, weight,
                     direction}], spec?}, shall: [id], should: [id], hash, frozen_at}}
```

- **Exports** (a share): `spec_items` without `added_by` and `edited`, a source's `ref` dropped where it names a path on
  this host; `iterations` without `by`; `spec_score` in the summary.
- **Fixtures:** `fixtures/iterations` (a spec item of every verb and method, feedback that became items, iterations of
  every source and verdict; `vt check --strict` clean) and its story bundle `storybook/fixtures/bundle-iterations`
  (`storybook/scripts/make_bundle.py`).

## 6. Four tabs (the decision; built by the next lane)

**Overview · Spec · Feedback · Iterations** are the track page's tabs. **Results, Activity, Agents, Auditor, Reports,
Commits and a note's own tabs move under "More ▾"**: still one click away, still routed (`#/track/<id>/<tab>` keeps
working), never top level. WHY (Zach): "I guess I don't really care about activity... what I care about is iterations.
and evaluation". Feedback is on every track; Spec and Iterations show their empty state (how to start) when the track
has none.

| Tab | What it shows | Reads |
|---|---|---|
| **Overview** | **The score chart leads the page** (Evo's), above PEP 0014's hero: one point per iteration, x its time (or its order), y switchable between the shall % and the objective, each point coloured by verdict (failed, kept, discarded), the best so far as a step line (on the objective, `value`; on the shall %, its holder's `shall_pct`), the axis titled by the ruler's objective and direction ("Chart draw time, lower is better"); a click opens the iteration in the peek. A track with no iterations shows PEP 0014's landing alone. The rest of the landing (the hero, the KPIs, the README, …) is unchanged | `iterations.items[]` (`t`, `score.shall_pct`, `score.objective`, `verdict`, `id`), `iterations.best_so_far[]`, `iterations.ruler.objective`, `spec_score` |
| **Spec** | The spec items with their head (`4 of 7 shalls pass · 57.1 %`), in four orders: **By feature**, **Flat**, **By date added**, **Failing first** (fail, unverified, measured, pass, deferred). A row: id, verb, statement, method, result and why; its peek: description, tests with sha, the KPI's latest against its bound, sources (feedback rows linked), lint notes. PEP 0007's feature tree stays as a view | `spec_items[]`, `spec_score`, `spec.tree` (feature titles) |
| **Feedback** | PEP 0018's table, plus **Became**: the spec item a row became and its result; a row's proof now follows it | `state.json` `issues.items[]` (`became`) |
| **Iterations** | The table of candidates: id, verdict, shall %, objective, the KPIs the ruler reads, commits or branch, title, parent, source, why; a filter by verdict; the lineage (parent); the ruler shown (objective, terms and weights, hash, frozen since) | `iterations.items[]`, `iterations.ruler` |

## 7. Checks

- `tests/test_spec_items.py`: every verb × method (33 cases) with **10 one-line mutants** of `spec_items.py`, each
  caught; the fold (latest wins, a tie, withdraw and back, an id added twice, an edit of nothing); the score; the lint;
  ids; vt state over `fixtures/iterations` (every item and result, tests by name and by marker with their sha, KPI
  items, feedback sources, who and lint, a feedback row's proof following its item, both validators, `vt check
  --strict`, the story bundle); every other story bundle byte for byte; the schemas; a real spec run of tests marked
  with spec item ids and the tree placing them; `act/feedback` `became`; the export; `vt spec` and `vt feedback
  --became` end to end on throwaway machines.
- `tests/test_iterations.py`: the verdicts (9 cases), the numbering (8 cases) and **12 one-line mutants** of
  `iterations.py` (7 of the verdict rule), each caught; the objective and the ruler (its hash moves with what scores and
  never with words); the producer's lines and the declared records; vt state over the fixture (the iteration table, the
  best so far, the ruler); determinism (twice, any line order, a producer folder on two machines, a backfilled older commit,
  an absorbed commit, the shall % without an objective); the schemas and `vt check`; `vt iteration` end to end.

## 8. Gaps

| id | gap | here |
|---|---|---|
| G-1 | A person's inspection or demonstration verdict is not evidence; such an item stays unverified without a test or KPI | a signed inspection record pinned to a commit, gone stale when the code changes |
| G-2 | A backfilled older commit renames the iterations after it (the keys never move) | refer to a candidate by its key or commit where a name must last |
| G-3 | KPIs carry no channel: a KPI-verified item reads the KPI's latest counted point wherever it was measured | a producer that measures lanes marks them (`headline_role`, `labels.role`) |
| G-4 | Closed by PEP 0020: `act/spec`, `act/iteration`, by the CLI's own rule set | |
| G-5 | `vt spec lint` across the set (consistent terms); redundancy and conflicts are PEP 0020's marks and suggestions | each item's own lint, and its marks |
| G-6 | A pass reads the item file of every counted run at each evaluated commit (cached within the pass) | a cache across passes by file size, when a long history makes it slow |
| G-7 | A share's export carries no feedback rows (PEP 0018 F-2), so an exported item's feedback source is its id and title | owner bundle for the rows |
| G-8 | A child track's spec item names its parent's only by its id (`VT-076.1.2`); the roll-up of a derived requirement's verification to the parent item is not computed | the next step of "a child track exists only to make one parent spec item more specific" |
