# fixtures/: the synthetic golden spaces and the expected bundle

Two spaces laid out exactly as PEP 0011 §1 says, and the owner bundle that `vt state` (core lane A) must compute from
them. Everything here is synthetic, so this public repo can hold it.

- **Regenerate:** `python3 fixtures/make_spaces.py` from the repo root. It rewrites `spaces/` and `expected/`, and two
  runs give the same bytes.
- **Check:** `python3 -m vibetracks check --strict fixtures/spaces/home fixtures/spaces/work fixtures/expected/bundle`
  reports 0 errors and 0 warnings, and skips 1 line as newer than this vt. That line is the laptop's `tool.span`, put
  there on purpose.
- **Tests:** `tests/test_fixture_spaces.py`.

## The clock and the machines

| | |
|---|---|
| now | `2026-10-09T19:00:00Z` (12:00 PDT, the clock of `tests/fixtures/home`) |
| this host | `ws`, `b55e9683-…`: the writer of both spaces; its live file is 30 s old |
| peer | `laptop`, `0f1e2d3c-…`: last synced `2026-10-09T01:02:00Z` (18:02 PDT the evening before), so its sessions read "as of", never live |
| person | `owner@example.com` |
| home space | `home` (events go here; records go to the space of the track they name) |

`expected/context.json` holds the same values, for a test to read.

## What is where

| Path | Holds | Made from |
|---|---|---|
| `spaces/home/tracks/side-project.md` | a personal track whose only sessions ran on the laptop | written here |
| `spaces/home/events/<ws>/` | this host's `vt-event/1` day files and `live.json` | `tests/fixtures/home/claude-fixa` + `proc` |
| `spaces/home/hosts/<laptop>/events/<laptop>/` | the laptop's synced copy, with one beat carrying a field this vt doesn't know (kept) and one line of a type it doesn't know (skipped) | written here |
| `spaces/home/shares/me.yaml` | the owner's own share (`subtree: true`) | written here |
| `spaces/work/tracks/` | `fixture-robotics` (the project) and its tracks: the seven rule cases, migrated, plus `t-needs` and `t-paused`, and `t-history-parent` with its child `t-history` (PEP 0012) | `tests/fixtures/home/workspace`, with storybook's nesting |
| `spaces/work/producers/syn/` | the synthetic bench, cut at `2026-10-08T10:00:00Z` (03:00 PDT, when today's t-claim projection last wrote); its catalog's `generated_at` is after the cut and must never count | `tests/fixtures/kpi/synthetic`, without the per-run items |
| `spaces/work/producers/spec-t-history/history_grid.json` | `t-history`'s spec folder: the test history grid, byte for byte the frozen view fixture (12 first-parent commits, the suite broken from the 9th, the 8th never run); no runs, so its spec counts read not measured | `tests/fixtures/history/history_grid.json` |
| `spaces/work/producers/spec-t-history/kpi_catalog.json`, `kpi_series.jsonl` | the five health KPIs for that scenario (main_green 0.5, red_broken 0.4, red_flaky_only 0.1, time_to_signal_min 19.0, flaky_tests 1), one release point each at `2026-10-08T12:00:00Z`: the track's implicit "Tests" group (PEP 0012 §2.2), held by `HAND_TESTS` | written here |
| `spaces/work/producers/needs-loop/needs.jsonl` | a needs-only producer: one need in each of the six groups, and a superseded line | written here |
| `spaces/work/records/<ws>/` | memory (one superseded), a done claim that the gate contradicts, two audit claims, a note claim, a person's answer, an agent's edit | written here |
| `spaces/work/shares/public.yaml` | a public share of one leaf track | written here |
| `expected/bundle/` | `bundle.json`, `state.json` and one `tracks/<id>.json` per track | computed, see below |

## How the expected bundle was made

No `vt state` exists yet, and the scratch `build.py` builds schemas, not bundles. So `make_spaces.py` computes the
bundle by applying PEP 0011's rules as written (§2.2 needs, §2.4 join, §2.6 state), using the shared rule functions in
`vibetracks/core/rules.py`. Two rulers check it:

- `HAND` in `make_spaces.py` holds every track's verdicts, entered by hand from the PEP: state word, rule, moving,
  improving and waiting count. If the computed bundle disagrees, the script writes nothing. `HAND_LEDGER` does the same
  for the commit ledger's marks (PEP 0012 §3): `t-history-parent`'s column `t-history/tests` goes bad at the 9th commit
  and is still broken at the newest, so `first_bad` names the 9th (bounded: the 7th was green) and `broke_at` /
  `fixed_at` are empty.
- `tests/test_fixture_spaces.py` holds the bundle against today's computed home
  (`storybook/fixtures/synthetic/home.json`) and allows only the named differences below.

**Lane A compares** `bundle.json`, `state.json` and every `tracks/<id>.json` byte for byte, with `now` and `vt` taken
from `context.json`. Two things are not pinned, and the golden leaves them out: `timeline`, and the KPI `slices` and
`omitted`. Event ids are this script's own hashes, so lane B's golden compares its events with these modulo `id`.

## Calls the golden makes where the PEP is silent

Lane A may challenge any of these. Changing one is a reviewed diff to this golden.

1. **Activity** is beats (one per minute with assistant lines, as the home counts them today) plus producer writes.
   Asks and turn events are not activity.
2. **Busy** means a live session with a `turn.start` and no `turn.end` after it. The fixture transcripts carry no
   end-of-turn line, so a session file that says `idle` ends the turn at its last entry.
3. **Subagents** have no process of their own. A live parent's subagent that wrote in the last 15 min is listed
   `unsure` (live null, word `unknown`); any other subagent is not listed (live false).
4. **Rule order and whys.** The order is `derive.track_state`'s, with `paused` added first, and so is the wording,
   with these changes:
   - a why names the declared parameter it used: "(vibe-stall-hours 24)", "the 15-min gap", and whether the newest
     activity was agent time or a producer write (fix round C-05);
   - a why never holds an age: it names the data time in UTC to the minute, "last activity at 2026-10-09 18:45Z", so
     a pass a minute later writes the same bytes; the page renders ages from the structured times (C-04);
   - the error why gives the error kind and "resets at 2026-10-10 00:20Z", because events are metadata only and carry
     no card text;
   - the recent and idle whys say "last activity";
   - a track with children reads its stale rule from the newest activity anywhere in its subtree and says where
     ("a producer write in t-needs"); its idle why names that newest activity when it is not its own (C-08).
5. **Session word**, first match wins: `needs_you` (an open ask that isn't gone), `ended` (live false), `unknown`
   (live null), `error`, `working` (busy, or activity in the last 15 min), `idle`.
6. **Moving** means any beat or producer write in the last 24 h; a spec run (release or lane) in
   `producers/spec-<slug>/` is a producer write, "a test run" (K-05). Worked time follows the 15-minute gap rule over
   every beat's `t0` and `t1`; `worked_s_7d` is the sum of the 7 calendar days `worked_daily` lists, never a rolling
   168 h (K-11). Worked is null when a track has no `vibe-sessions` rules and no sessions joined it, and when no agent
   events were ingested on this machine at all (no `events/<host>/` folder, no `pending.jsonl`: C-07).
7. **Waiting** counts the producer needs waiting on you plus the open session asks.
   - `blocking` counts blocking needs.
   - `live` counts asks on live sessions.
   - `oldest` is the oldest `created` among the waiting needs (a null `created` is skipped) and the asks.
8. **Headline.** `delta_7d` is the latest value minus the base that "improving" used. `best` goes by the KPI's
   direction, over headline points only.
9. **Rollup** is set only on tracks with children. Its word is the worst of `needs_you`, `error`, `stale`, `working`
   and `idle` over the subtree, the track itself included, and it counts each word present. It also carries the
   subtree's `waiting` {count, blocking}, `worked_s_24h` / `worked_s_7d` (the gap rule over the union of every member's
   beats), `live` sessions and `last_activity` (contract F).
10. **Order:**
    - `state.json`'s tracks: by space, then `vibe-priority`, then id;
    - children: by priority;
    - sessions: newest activity first;
    - needs: by group, then `created`.
11. **Times.** Every computed time is UTC, written as `Z` with second precision. A producer's own time (a point's,
    a gate evaluation's, a run's `t`) is copied as the producer wrote it, so a reader finds the point it names
    (`2026-10-07T09:33:06-07:00`, not `16:33:06Z`: K-01). `worked_daily` uses the calendar days of `Context.tz`
    (config.toml `tz`, else the host's zone), recorded as `generated_on.tz`; the fixtures pin `UTC`.
12. **`as_of`** is the newest of the track's session event times, producer `t` values and record times.
13. **Memory.** Every track's file shows its project's memory first (the top-level track's), then its own, newest
    first. A memory is `superseded` when a later one names it in `supersedes`.
14. **Claims.** A `done` claim is checked against its gate's latest evaluation. `audit` and `note` claims are
    `uncheckable`.
15. **Destination** status, first match wins:
    - `reached` when every condition is met;
    - `set` when there is a goal or a condition;
    - otherwise `unset` (there is no `proposed` since PEP 0011 §16: an agent's edit waits for no accept).
16. **Ask text.** This host opted in to `--ask-text`, so the open question's why quotes the question as today's does.
    The laptop didn't.
17. **Gates** (polish round K-02 … K-04). A gate reads its KPI's counted points: not `reference`, and the
    `headline_role` of the KPI it `applies_to` when that declares one. Its evaluations at one instant read as their
    worst; sliced ones carry `slices {of, fail}` and the timeline names the failing slices, one entry per change.
    Gates are written folder by folder in the note's `vibe-kpi` order, each folder's by its own `order`, and name
    their `folder`; the brief's next leg is the first folder's lowest failing gate.
18. **Live unknown** (K-07). When a machine of a track's sessions, or this one, has a live file past its ttl (or
    none), `sessions.live` and `.working` are null with a `why`, the subtree's `rollup.live` too, and the state why
    ends "· live unknown (…)". So `side-project`, whose sessions ran on the laptop, reads null, never 0.
19. **Copies** (K-06). The same subagent id under two parents (a fork, a moved copy) is one row with `copies`; two
    sessions sharing a subagent or ask id are copies, the later `copy_of` the earlier, its own worked time only the
    beats the earlier lacks; a shared ask waits once. No fixture session is a copy.
20. **Moving slices and KPI moves** (K-08, K-10). `kpis[].moving` ranks the slice series of counted slice points by
    the "improving" change, largest relative first (computed by `rules.moving_slices`, the same function the core
    uses). A timeline KPI move is a changed value; a repeated value is no move.
21. **`bundle.json`'s `newest_input`** (K-12) is the newest line time read (events, records, producer lines; never a
    live file) and what it was. `generated_at` stays the one compute time.

## Named differences from today's home (`storybook/fixtures/synthetic/home.json`)

1. **t-stale reads `working`** (last activity 4 min ago), not `stale`. The builder subagent's own branch,
   `claude/t-stale-cc33`, now beats its parent (PEP 0011 §2.4: branch before parent), so its 3360 s move from
   t-subagent to t-stale.
2. **t-subagent reads `idle`** (1 h 50 min ago), not `working`. Its worked time is 1200 s, not 4560 s; with the
   subagent's 3360 s that is still today's 4560 s.
3. **The whys** name the declared parameter, carry no card text, and say "last activity" (call 4 above).
4. **`vibe-status: paused` is dropped** from t-waiting and t-stale. Today it changed nothing on an activity track;
   under 0011 it is a person's verdict and would win.
5. **The Open links** are the adapter's ("Open in Claude", "Remote control", "Resume"), not compose's.
6. **Other sessions.** Today's "Prusa input shaper" session joins the project by cwd, the catch-all, instead of being
   listed as unpinned. The one Other session is the laptop's scratch session.
7. **New tracks** with no counterpart today: fixture-robotics (the project, now a track), t-needs, t-paused,
   side-project, and t-history-parent with t-history (PEP 0012's test history: both read stale, nothing observed; a
   spec folder is a producer, so t-history is "still", and the parent's join rules make it "still" too).
8. **t-claim's KPIs** come from `producers/syn` instead of an injected projection. It still reads stale for 32 h.
