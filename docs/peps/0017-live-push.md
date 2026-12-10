---
type: decision
id: "0017"
title: "Live push: the page repaints when new data lands, not on a timer"
package: vibetracks
status: proposed
date: 2026-10-28
tags: [decision]
---

# 0017 — Live push: the page repaints when new data lands, not on a timer

- **Status:** proposed 2026-10-28; built on lane `lane/vt-live-push` from `claude/vibetracks-contracts` @ 311d2f5, not
  merged. **Amended 2026-11-13 (§7): state when someone will read it.** With no page open, vt serve computes state for
  what a person made and at the minute floor; a page brings back §1's cadence, and its arrival computes at once.
- **Source:** Zach, 2026-10-28 (verbatim): "why updated every 15 minutes? I feel while its open.. and its react.. and its
  using data-ui.. as soon as new data is added it should be able to just like repaint in an intelligent way no?" and
  "its helpful for all the data to be as current as possible like the 15 min delay doesn't seem smart".
- **Builds on:** 0011 (P6: views only read bundles; §6 vt serve, its token and origin rules; contract A3, the tick),
  0013 (the data-ui seam; G-14 live update), 0015 (live KPIs, freshness).
- **Evidence:** `reports/media/vibetracks-live-push-2026-10-28/` (main checkout; not in git): the clip and the timings.

## 1. Where the time went (measured)

From "a producer wrote a file" to "the pixel changed", before this PEP:

| hop | what waits | before | after |
|---|---|---|---|
| 1. the producer's cadence | ClaudeParty's timer, every 15 min | 0-15 min | unchanged here (ClaudeParty's to change) |
| 2. vt serve notices | the tick: ingest every 10 s, but **state only when the ingest changed something, or every 60 s** (a change that is only agent events, at most every 30 s, 2026-11-11); a producer file is not an ingest change | 0-60 s (0-10 s while an agent session is beating) | the watcher's look: 0-1 s, plus 0.15 s of quiet; with no page open, the minute floor (§7, 2026-11-13) |
| 3. vt state computes | the whole fold; on this machine's real data **11 s**, 80 % of it re-checking the schema of every event line (122k) | 11 s | 3.5 s (each line's check is remembered by its text); 2026-11-13, on the grown data: 12 s, then 4.6 s (each file parsed once per change, §2.3) |
| 4. the page hears of it | the 10 s poll of bundle.json | 0-10 s | the push: as the pass ends |
| 5. the page draws | state.json, the track file, the producer's series, the redraw | ~0.2 s | ~0.2 s |

End to end on a throwaway machine (the fixture spaces, no agent sessions, headless Chromium, 10 trials each, a random
pause before each so a timer is not met at one phase: `node tests/browser/live_push.mjs --measure 10 --jitter 60000`,
the "before" with `VT_REPO=` an export of 311d2f5):

| | write → track file (hops 2-3) | track file → pixel (hops 4-5) | write → pixel, median | min - max |
|---|---|---|---|---|
| before (311d2f5) | 37.8 s | 0.58 s | **38.3 s** | 12.6 - 55.1 s |
| after | 0.60 s | 0.11 s | **0.69 s** | 0.38 - 1.1 s |

The "before" page hop reads 0.6 s only because the throwaway machine's 10 s passes and the page's 10 s poll kept one
phase; in general it is 0-10 s. On this machine's real data hop 3 adds 3.5 s after the change (11 s before), and the
first pass after a start is still a cold 11 s.

## 2. The decision

1. **vt serve watches what vt state reads** (`views/live.py`, `Watcher`): each space folder, the host-local producer
   folders the notes declare, the spools, `config.toml`. Every second it compares each file's size, modification time
   and inode; on a change it waits for 0.15 s of quiet (at most 1 s: a producer writing its series, then its catalog)
   and wakes the tick. The woken pass is the same pass (ingest, apply, state, sync) under the same lock and writer
   rules, forced to recompute state (`core/service.loop(wake=…)`). WHY a scan, not inotify: the standard library has no
   file-change API and vt runs on Linux, macOS and Windows (no new dependency, README's core rule); a look at the
   ~1.7k files of the real machine takes 13 ms. WHY a modification time is fine although vt state never reads one
   (0011 §1, "Time"): it only triggers a look, it never reaches the bundle.
2. **Never watched:** a space's `exports/`, this host's own `events/<host>/` and `records/<host>/`, dot names (a temp
   file before its rename), and `<vt home>` apart from its spool. These are the tick's own output; watching them made
   it wake itself pass after pass (the test that proves it went red that way).
3. **vt state remembers each line's schema check** (`state.valid_line`), keyed by the line's exact text and the schema:
   a verdict depends on nothing else. The fold still runs whole; the bundle is byte for byte the same (tested on the
   golden fixtures, cold and warm). **And what each file says** (`core/filecache.py`, 2026-11-13): a file is parsed
   again only when its stat (size, modification and change time, inode) moves, and one changed in the last 2 s is never
   kept (git's "racily clean"), so a pass re-reads only what changed. The kept values are shared and never changed by
   a reader (`tests/test_filecache.py` checks a whole pass); the bundle is byte for byte a cold read's.
4. **vt serve pushes** (`Hub`, `GET /api/events`, Server-Sent Events): `hello` with the bundle's version, `state`
   `{version, at, changed}` each time `state.json` or a track file changes (looked at after each pass and every
   second, so a `--no-tick` lane whose bundle another `vt state` writes pushes too), a comment every 15 s. Its rules
   are act/*'s: a loopback Host, this launch's token in `X-VT-Token`, this server's Origin when one is sent. The page
   reads it with `fetch` (an EventSource cannot send the header).
5. **The page reads the bundle again on each event** (`static/push.js`, `VT.refresh(true)`): state.json and every
   track file revalidated (an unchanged one answers 304), the KPI document reassembled when its track file moved. A
   push that lands mid-read runs once more after it, never dropped.
6. **The poll is the fallback.** While the stream is down (refused, cut, or silent for 40 s) the page polls every 10 s
   as before and reconnects after 1, 2, 5, 10, 30 s. The page says **"live"** only while the stream is up, else
   **"updated N ago"** (Home's bar, a track's foot); the title says why.
7. **The live chart appends in place.** A new reading changes the KPI document, and data-ui's `<data-dashboard>` has
   only `load()` (a redraw), so the Overview's hero view is built again; its `<vt-kpi-live>` element is kept per track
   and KPI and handed back, so the same ECharts instance takes the point (`setOption`, merged), with its range and
   hover kept.

## 3. Release channels

Preview and lanes are vt serve itself: the stream is direct. Stable goes through the stable-preview-switcher's Stable
server (`stable.proxy: {"/": "serve"}`), whose forwarder streams a response chunk by chunk (`read1`, then flush:
CONTRACT §6, "streamed responses passed through"). Proved in a scratch clone (its own SPS state and ports, a
scratch HOME): `sps promote`, then one stream read directly from the release's vt serve and one through the Stable
server, a producer point appended: both `state` frames arrived 1,109 ms after the write, the same version. The
switcher needs no change.

## 4. Why these options (criteria first)

| # | Criterion | Weight |
|---|---|---|
| C1 | Current: a new point on screen in seconds while the page is open | 40 |
| C2 | The contracts hold: P6, one writer, the lock, the token and origin rules | 25 |
| C3 | No new dependency; Linux, macOS, Windows | 20 |
| C4 | Small: the existing tick and the existing page reads, nothing re-architected | 15 |

| Option | C1 | C2 | C3 | C4 | Total |
|---|---|---|---|---|---|
| **A. watch + wake the tick + SSE + remembered line checks** | 5 | 5 | 5 | 4 | **97** |
| B. tick every 1 s | 3 | 5 | 5 | 5 | 80 (an 11 s state pass every second: the fold is the cost) |
| C. inotify through ctypes | 5 | 5 | 2 | 3 | 77 (Linux only; a second path for macOS and Windows) |
| D. a WebSocket | 5 | 4 | 5 | 2 | 81 (two-way is not needed; the proxy tunnels it, but SSE is plain HTTP) |

## 5. Checks

- `tests/test_live_push.py`: a point appended to a producer folder reaches an open stream within 4 s with the tick's
  own timer pushed to an hour (only the watcher can do it); the tick's own writes never wake it; a bundle written by
  someone else is pushed; the token, Origin and Host rules; closing the server ends its streams; the poll reads the new
  point with no stream; the watcher's skips and its settle; the memo's bundle equals the uncached one and the golden.
  Mutation-tested red: the watcher not waking the tick (2 tests), the token check removed, `<vt home>` watched.
- `tests/browser/live_push.mjs` (the live page, headless Chromium): "live" shown; the headline shows a new point
  within 3 s; across the update the scroll, the open side peek and the run panel stay, no frame lacks the number or
  the chart, the live chart is the same ECharts instance with one reading more; with the stream refused the page says
  "updated N ago" and the poll brings the next point. Mutation-tested red: no push (the page never says live), a new
  chart per dashboard load.

## 6. Gaps

| id | gap | here |
|---|---|---|
| G-22 | data-ui: a `<data-dashboard>` data-only update (new rows, no redraw of its panels) | the Overview's dashboard is loaded again on a new reading; the hero's live chart is kept outside it (§2.7); no blank frame measured |
| Q-2 | The page still redraws `#vt-home` from strings (on a change, and every 10 s for its ages): the kept parts survive it, the rest is rebuilt. A diffing render is a change to every part's `after()` hook | not done: the shell's render model is its own decision |
| Q-3 | The first pass after vt serve starts checks every line (11 s on the real data) | as before |

## 7. State when someone will read it (amended 2026-11-13)

- **Source:** the brief for Zach, 2026-11-13: cut vt serve's remaining idle CPU "by not recomputing state when nothing
  will read it, without making any reader see staler data than today's contract promises". Zach is not looking at the
  dashboard most of the time: the Stable serve log since Oct 27 has a page reading the bundle in 26 of 217 logged hours.
- **Before:** after §2.3's file cache (b036eb6) a warm state pass costs 4.8 s CPU, and vt serve still ran one every
  20-30 s with nobody looking: the agent-event stream every 30 s (row 2), and a watcher wake each time ClaudeParty's
  producers wrote (`~/.local/state/claude-200x-sidebar/kpi/`: bad-moves and blocked-agents every minute,
  account-similarity less often; a 150 s look at every watched file found 5 changes, all in those folders). The live
  Stable log: about 2.6 state passes a minute.
- **Lane:** `vt/lazy-state`, red first at dcd25f9 (and 96077c4 for the lane's page).

### 7.1 The rule

1. **A reader is a page** (`views/serve.Served.reader`): an open `GET /api/events` stream, or a bundle file
   (`bundle.json`, `state.json`, `tracks/<id>.json`) read over HTTP in the last `READ_KEEPS_S` (60 s: a page whose
   stream is down polls every 10 s; one whose stream is up reads the bundle on every push). Any vt serve of the owner
   bundle, ticking or not, touches `<vt home>/reader` while a page reads it (at most every 5 s), so the launch that
   ticks computes for a lane's `--no-tick` page too (§2.4). `/health` is not a reader.
2. **With a reader:** §1 row 2, unchanged.
3. **With none:** state in the pass that finds what a person made: a record (a CLI verb, a click, a claim), an urgent
   event (an ask, a session's end, an error turn), a hand edit (PEP 0020), and a watcher wake for a file a person writes
   (a note, `space.yaml`, a share, a view file, a raw file, config.toml, a feedback note, a peer's records or notes).
   Everything else waits for the floor, `STATE_EVERY_S` (60 s) after the last state: the agent-event stream, a
   producer's files (a declared `vibe-kpi` or `vibe-history` folder, a space's `producers/`, a peer's `producers/` and
   `events/`), and the spools (ingest judges what a spool file says: a record or an ask still computes at once). A
   floor pass starts sync too, never inside half its interval, so the online copy (built at most once a minute) is
   that pass's bundle.
4. **A reader arriving** wakes the tick; that pass computes (or the next one, when the ingest lock skipped it).
5. **Unchanged:** ingest every 10 s, sync every 30 s, apply with every state (it reads records and notes, which are a
   person's, so it runs in every pass where its input changed), `vt service run` and `vt tick` (no reader signal:
   today's cadence), `--no-tick` and `--as` (no tick).
6. **Where:** `core/service.loop(demand=, person=)`; `views/live.Root(kind=)` and `Watcher(person=)` tell a person's
   file from a producer's; `views/serve.Served.reader`, `.arriving`, `.mark`. The WHY sits at the rule in
   `core/service._passes`.

### 7.2 Every reader of what the state pass writes

What the pass writes: the owner bundle (`<vt home>/bundle`: bundle.json, state.json, tracks/<id>.json) and, after it,
each space's raw files (`spec/<track>.csv`, PEP 0020). "Today" is main b036eb6 on this machine; "a pass" is one state
pass (4.8 s CPU warm; seconds to tens of seconds of wall time under the machine's load).

| # | Reader | Reads | Today | No page open, now | Page open, now |
|---|---|---|---|---|---|
| 1 | The page (Stable, Preview, a lane), its act/*, trail, spec and shares GETs | the bundle over HTTP, pushed on change | agent events within 30 s + a pass; a producer point or a person's edit within ~1 s + a pass | (no page) the first one paints the last floor bundle, its age shown, and its arrival's pass pushes a current one: measured, a bundle at most a pass old 1-11 s after the page opened (5 trials) | unchanged |
| 2 | `vt brief`, `vt spec <track> list`, `vt iteration <track> list` (agents, through the vibetracks skill; Zach) | the owner bundle while it is under `brief.FRESH_S` (120 s) old, else a cold fold in memory (~12 s on the real data) | a bundle up to 30 s + a pass behind for agent events, ~1 s + a pass for producer points; records at once | a bundle at most 60 s + a pass behind; records, asks and edits at once; never the cold fold (`STATE_EVERY_S + INTERVAL_S < FRESH_S` is a test) | unchanged |
| 3 | `vt feedback mine` (hourly user timer) | session joins in tracks/*.json, no age check | ≤ 30 s + a pass | ≤ 60 s + a pass | unchanged |
| 4 | The online copy, vibetracks.dev (this machine writes the home space and is signed in, so it pushes) | the owner bundle, copied in the sync pass at most once a minute (core/online.py) | copies 60-90 s apart of a bundle up to 30 s + a pass old: worst ~2 min | copies of the floor's own bundle (the floor pass starts sync): worst ~90 s + a pass | unchanged |
| 5 | The raw files (a person in a spreadsheet, an agent with `cat`; each machine's own copy) | projected from the bundle after each state pass | rows at once on a record; the computed `result`/`why` ~1 s + a pass after a producer write | rows at once (records, hand edits); `result`/`why` within 60 s + a pass | unchanged |
| 6 | `rawfile.absorb` (a hand edit, in the tick) | the bundle, with what records say on top (`_overlaid`: it was built for a bundle behind the records) | ≤ 30 s behind | ≤ 60 s behind, records on top as before | unchanged |
| 7 | A saved feedback note (PEP 0023) | patched into the bundle at once, then a full pass | ~1 s, then a pass | ~1 s, then a pass at once (a person's file) | unchanged |
| 8 | Other machines | nothing of this one's bundle: state is never synced (PEP 0011 §3); they read the synced inputs, which ingest, apply and sync keep writing | n/a | n/a | n/a |
| 9 | Share exports | `vt export`'s own computation, on the writer's `vt tick` / `vt service`; vt serve never exports | n/a | unchanged | unchanged |
| 10 | Alerts | no push channel of its own: a need, an ask, a red gate reach a person through 1, 2 and 4 | asks at once, gates with the producer point | asks at once; a gate from a producer point within 60 s + a pass; online within ~90 s + a pass | unchanged |
| 11 | ClaudeParty and its Monitor, storage-monitor, the release-channels runtime, hooks, cron | none reads the bundle, the online copy or vt serve's API (searched 2026-11-13); ClaudeParty is a producer | n/a | n/a | n/a |

### 7.3 The freshness bound

- **With a page open: unchanged** (§1).
- **With none:** what a person made, within one pass, as before; everything else within the floor and one pass (60 s,
  looked at every 10 s, plus the pass itself: up to ~80 s under this machine's load), the minute PEP 0011 contract A3
  promises ("at least once a minute, so a producer's new points are picked up"), which a quiet machine got before too.
  The seconds of §2 were always for an open page (§4, C1: "a new point on screen in seconds while the page is open").
- **The first page after idle** paints the last floor bundle (as old as the bound above; the page says its age), and
  the pass its arrival wakes pushes a current one: measured on copies of the real data, 5 trials:

  | load | the page opened on a bundle | one at most a pass old, after |
  |---|---|---|
  | ~45 | 32 s old | 11.3 s (the pass its arrival woke) |
  | 32 | 75 s old | 1.1 s (a floor pass was already running) |
  | 35 | 69 s old | 1.8 s (the same) |
  | 23 | 16 s old | 3.2 s |
  | 24 | 23 s old | 4.3 s |

  Main, for comparison (one trial, load ~45): a 27 s old bundle, then the next pass's push 21 s later.

### 7.4 Measured

Side by side on copies of the real spaces, feedback folder and vt home (no sign-in, so no sync rounds and no online
copy in either), the same live agent stream (the real adapters over the real Claude and Codex homes) and the same live
producers (the notes' host-local folders, ClaudeParty's among them), the same machine load (load average about 50):
main b036eb6 against this change, 600 s each phase, CPU from /proc (the process, its reaped adapter polls and its live
notes-watch child), state passes counted from each bundle's `generated_at`.

| vt serve, 600 s each | CPU, % of one core | state passes a minute | RSS |
|---|---|---|---|
| no page open, main b036eb6 | 34.5 % (207 CPU-s) | 2.6 | 735 MB |
| no page open, this change | **22.7 %** (136 CPU-s) | **1.0** | 725 MB |
| a page open, main b036eb6 | 36.0 % (216 CPU-s) | 2.6 | 734 MB |
| a page open, this change | 36.7 % (220 CPU-s) | 2.7 | 715 MB |

Load average about 50 in the first phase, 41-46 in the second. With a page open the two are the same within noise, as
they must be. With none, state passes fall 62 % and the CPU 34 %: a state pass costs about 4.4 CPU-s here
((207 - 136) / (26 - 10)), and the ~15 % of a core that stays is the rest of each 10 s pass, the same in both: the
adapter polls (child processes, ~6 %), the notes watcher's child (~2 %), the watcher's look at 3.5k files, ingest's
fold and flush. That remainder is the next lever, not this one's.

### 7.5 Why this option (criteria first)

| # | Criterion | Weight |
|---|---|---|
| C0 | No reader sees data staler than the contract promises it | gate |
| C1 | CPU with no page open | 40 |
| C2 | How soon a reader that arrives (a page, the CLI) sees current data | 25 |
| C3 | Small and reversible: one tick, the contracts kept (P6, one writer, the lock, A3) | 20 |
| C4 | No new way for the bundle to stop updating silently | 15 |

| Option | C0 | C1 | C2 | C3 | C4 | Total |
|---|---|---|---|---|---|---|
| A. State only while a page is open (no floor) | fails | 5 | 3 | 4 | 2 | out: the online copy freezes while no page is open here, every `vt brief` folds cold (~12 s), the raw files' results freeze |
| **B. A reader signal; with none, a person's news at once and the minute floor, the online copy on the floor** | holds | 2 | 4 | 4 | 4 | **64** |
| C. The floor alone, page or not | fails | 3 | 1 | 5 | 5 | out: an open page waits up to a minute for a producer point (§2) |
| D. The CLI asks vt serve for a pass and waits for it | holds | 2 | 2 | 3 | 3 | 47 (a pass of wait on every brief, and a pass per brief) |

C1 scores the cut in vt serve's CPU with no page open: 5 at 90 % or more, 4 at 70 %, 3 at 45 %, 2 at 25 %. Not an option
here but its complement: recomputing only the tracks whose inputs changed would cut the cost of each pass, where B cuts
their number; it is a rewrite of the fold.

### 7.6 How to revert

- `git revert -m 1 <the merge>` (named in the merge's message).
- Or keep the code and always compute as before: in `views/serve.py`, give `Ticker` no `demand` (`demand=None`), one
  argument; the watcher's `person` and the reader then change nothing.

### 7.7 Checks

- `tests/test_tick_readers.py` (the loop on a fake clock): no reader, 3 minutes of agent events and a producer writing
  every 20 s compute at 0, 60, 120, 180 s (main: 10 passes); a record, an ask and a note edit at once, a producer
  write waits; a page leaving or arriving; an arrival in a skipped pass; a floor pass starts sync; the floor under
  `brief.FRESH_S`. `tests/test_serve_readers.py` (vt serve on a throwaway machine): a producer point waits with no
  page, and the page that opens gets it within `PUSH_MS`, byte for byte a cold `vt state --now` at the same time; a
  note edit computes with no page; a stream is a reader and `/health` is not; a read ages out; a lane's page is a
  reader for the launch that ticks; the watcher's kinds. Red first on main (12 of 14; the two guards pass there).
- Mutation-tested red: the reader check removed (6 tests), a producer's wake taken for a person's (4), a reader's
  arrival forgotten after a skipped pass (1), no sync on a floor pass (1), the watcher calling every change a person's
  (1), a bundle read not a reader (3), a stream not a reader (its count and its marks: 1), the lane's mark ignored (1).
- The gate: 1912 passed, 1 skipped (main: 1897 passed, 1 skipped). The storybook half was not run: this lane has no
  `storybook/node_modules`, and no page file changed.

### 7.8 Gaps

| id | gap | here |
|---|---|---|
| Q-4 | A tab left open in the background keeps its stream, so it is a reader (the page's poll already stops while hidden; its stream does not). Closing the stream on `visibilitychange` would make it lazy too, at a pass of wait when it is shown again | not done: a page change |
| Q-5 | `vt service run` keeps today's cadence: it has no reader signal (not installed on this machine) | as before |
| Q-6 | Nothing here reaches Zach until Stable is made from it: the Stable vt serve runs a release from before b036eb6 (76 % of a core, measured 2026-11-13, pid 140227, no page open) | Make Preview Stable |

## 8. What the file cache keeps resident (amended 2026-11-25)

- **Source:** the Sim to Real Agent's report, 2026-11-25 01:49-01:51 MST, with the host paging MEMORY LOW at 7.6 %
  available: the Stable vt serve at 3.04-3.18 GB RSS (peak 3.49 GB, up 15 h, a release from before §2.3's file cache),
  Preview at 1.96 GB 41 min after a restart (peak 2.05 GB), nearly all of it anonymous. Lane `vt/serve-memory`.
- **The cause, measured** on a copy of this machine's spaces, feedback folder and vt home (main 8ba03b2, the tick's
  passes in one process, each kept file's parsed value sized object by object): after the first state pass the cache
  held 1.25 GB of a 1.55 GB RSS (peak 2.64 GB). It is a cache that grows with its inputs, not a leak of passes: three
  passes held the same, and RSS stayed within 2 %.

  | what the cache held | files | on disk | kept, main | kept, this change |
  |---|---|---|---|---|
  | a spec run's items (`records._item_rows`), every row in full, once per run | 120 | 166 MB | **558 MB** | 4.1 MB |
  | the event log's lines (`Reader.lines`), every value its own string | 105 | 233 MB (134 MB kept as lines) | **458 MB** | 260 MB |
  | the producers' series and tables (`_jsonl_lines`) | 98 | 57 MB in the spaces, and 14 host-local files | 228 MB | 142 MB |
  | the line memo (`state._VALID`, 400k entries) | | | 63 MB | at most 40 MB (250k) |

  The items are ClaudeParty's unit suite (`~/.local/state/claude-200x-sidebar/kpi/unit-tests/`, a host-local folder a
  note declares): ~2,800 rows a run, 120 counted release runs since Oct 28, and the issue guards (`State.guards`, the
  proof timeline) read every run since an issue was reported, so every run's items stayed resident, ~5.5 MB more with
  each run (several an hour on Nov 24-25). That and the event log are what grew between the readings.
- **The change** (`core/filecache.py`, `core/records.py`, `core/state.py`): a kept item row is the four fields a
  verdict reads (`records.VERDICT_FIELDS`: item_id, title, success, features), one shared row per distinct row across
  runs; every kept file's repeated string values are one string each (`filecache.shared_keys`, a bounded table, as its
  keys already were); a kept beat that turned old since its file was read is dropped to its time once the window has
  moved an hour (`state._aged`), so a long-running vt serve holds the window, not its uptime; the line memo is bounded
  at 250k. What a reader gets is unchanged: every value equal, the bundle byte for byte a cold read's (the golden
  tests), every verdict and hit the full rows give (`tests/test_serve_memory.py`). No reader in §7.2 changes.
- **Measured**, side by side on that copy (its own vt home, no sign-in, so no sync rounds), one scratch vt serve at a
  time with `--tick` from main 8ba03b2 and from this change, for 600-720 s each with the same stand-in agent stream (an
  adapter writing beats and turns for 8 sessions every 10 s) and a page polling `bundle.json` every 10 s and reading
  `state.json` and every track file on each new one (`VT.refresh`), so state ran at an open page's cadence. RSS and
  peak from `/proc/<pid>/status`; CPU from `/proc/<pid>/stat` (the process and its reaped adapter polls) between the
  first and the last state pass, divided by the passes between:

  | vt serve, a page open | RSS at start | after the first state pass | after 10 passes | at the end | peak | state passes a minute | CPU-s a state pass |
  |---|---|---|---|---|---|---|---|
  | the copy, main 8ba03b2 | 44 MB | killed by the host's memory guard at 1.52 GB, 72 s into its first pass (MemAvailable under 6 %) | | | | | |
  | the copy, this change (720 s) | 44 MB | 756 MB | 824 MB | 840 MB | 859 MB | 2.4 | 10.3 |
  | a slice, main 8ba03b2 (600 s) | 44 MB | 863 MB | 972 MB | 974 MB | 985 MB | 2.7 | 7.2 |
  | a slice, this change (600 s) | 45 MB | 458 MB | 488 MB | 543 MB | 553 MB | 2.8 | 6.6 |

  The slice is the same copy with the event log from Nov 18 on (53 MB) and ClaudeParty's last 40 unit runs (64 MB),
  so main fits beside the host's other work. Both slices level off from ~7 minutes on (main 951-981 MB, this change
  514-543 MB); CPU a state pass is the same or lower (load 35-39 in both). Preview, which is main on the live data
  with the live stream, read 1.73-1.96 GB.

  One process on the whole copy, each pass forced to compute (`service.loop` as the Ticker runs it), cold then warm
  (the two ran 20 minutes apart at load ~35; the slices above are the CPU comparison):

  | | RSS after pass 1 | peak | RSS after pass 3 | CPU, pass 1 (cold) | CPU, passes 2-3 (warm) |
  |---|---|---|---|---|---|
  | main 8ba03b2 | 1,555 MB | 2,644 MB | 1,537 MB | 64.1 s | 5.6 s, 7.1 s |
  | this change | 706 MB | 1,014 MB | 741 MB | 61.6 s | 7.4 s, 8.5 s |

- **Checks:** `tests/test_serve_memory.py`: 40 runs of the same 400 tests hold less than 4 times one run (main: 40
  times, 29.9 MB), a kept row holds the four fields, one row per distinct row (a test that passes and fails is two;
  `1` is never `true`); every verdict and every hit's title, features and success are the ones full rows give (the
  guard: green on main too); kept event lines share their host, schema, source, type and session id, a kept beat
  costs under 750 bytes (main: ~990); a beat that turned old is kept as its time only, with the window part way
  through a file and past it, each a cold read's lines, times and counts; the value table is bounded and skips long
  text. Red first on main (7 of 8). Mutation-tested red: no shared values (3 tests), full item rows (2), rows copied
  per run (2), rows keyed so `1` equals `true` (1), no aging (1), aging a day too far (1). The golden-bundle tests of
  `tests/test_filecache.py` pass unchanged.
- **How to revert:** `git revert -m 1 <the merge>`, or one part at a time: `records._item_rows` back to keeping each
  row (`slim = row`, no `_ROWS`), `filecache.shared_keys` back to keys only, the `_aged` branch of `Reader.lines`
  removed, `_VALID_MAX` back to 1,000,000.
- **Stable keeps the old memory until it is made from this.** The Stable vt serve runs release 806db09f (main 4beb594,
  2026-11-11, before §2.3's file cache): it keeps no file cache but parses every file in every pass (~800k event lines,
  every counted run's items, every series), so what it holds is a pass's working set, not profiled here (it must not
  be attached to): 3.2 GB RSS at the report. Make Preview Stable to give it this change.

### 8.1 Gaps

| id | gap | here |
|---|---|---|
| M-1 | The kept event log is still the largest holder (260 MB): every line since the first, as a dict, because the fold runs whole each pass. Folding each closed day once would hold sessions, not lines | not done: a rewrite of the fold (§7.5's complement) |
| M-2 | A producer series line keeps its own nested dicts (`labels`, `source`, `slice`), most of them equal to the line before's; sharing equal small dicts as the item rows are shared is the next cut for the series | not done, not sized (folder-sync's series: 31 MB on disk, kept 104 MB on main, 66 MB now) |
| M-3 | The first pass after a start is cold (~65 s of CPU on this machine's data) and is the peak | as before |
