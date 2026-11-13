# 0017 — Live push: the page repaints when new data lands, not on a timer

- **Status:** proposed 2026-10-28; built on lane `lane/vt-live-push` from `claude/vibetracks-contracts` @ 311d2f5, not
  merged.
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
| 2. vt serve notices | the tick: ingest every 10 s, but **state only when the ingest changed something, or every 60 s** (a change that is only agent events, at most every 30 s, 2026-11-11); a producer file is not an ingest change | 0-60 s (0-10 s while an agent session is beating) | the watcher's look: 0-1 s, plus 0.15 s of quiet |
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
