---
type: decision
id: "0028"
title: "A box opens on its own site: built by blackbox_agent into Vibe Tracks' cache, live, and its state word read right"
package: vibetracks
status: accepted
date: 2026-11-25
tags: [decision]
---

# 0028 — A box opens on its own site: built by blackbox_agent into Vibe Tracks' cache, live, and its state word read right

- **Status:** accepted 2026-11-25, on `vt/box-sites` (lane S of the Vibe Tracks Agent, scored by `~/vibetracks_agent`'s
  ruler v2: S1.1 kept, S1.4; the real-box site is not measured by v2, so it is proved on Zach's own boxes). Amended
  2026-11-25 by §8 (a track opens on its box's dashboard; lane D, `vt/dash-first`), §8.1-8.3 (a track's page shows
  fast when it is clicked; lane F, `vt/speed-frames`), §9 (every box built before it is clicked, the tree bounds
  the cache), §10 (`GET /tree.json` reads no box that has not moved), §11 (answers leave at once: no Nagle) and §12
  (a box page's files are served from the kept view); lane S, `vt/speed-prebuild`.
- **Source:** Zach's Daily Note, Nov 24 2026, "# Vibe tracks", frozen in `vibetracks_agent/OBJECTIVES.md` §1: "on my
  computer I basically like download the blackbox agent repos / And when you click each page that is eaxactly what it
  ends up showing"; "The cool thing is beacuse its local, we can literatly like see the data updating live." Seen
  2026-11-25 by serving Vibe Tracks main over six of his real boxes: each opened on its README, and robot_viz_agent
  (`watching`) and agent_activity_agent (`running`) read Unknown.
- **Builds on:** 0024 (boxes are the tracks; `GET /box/<id>/`, the iframe on the other loopback name, a site change
  reloading only the frame), 0025 (a parent's roll-up), 0026 (`blackbox new` vendored and pinned; an installed newer
  `blackbox` wins).
- **Changes:** what `GET /box/<id>/` serves for a box that builds its site with blackbox_agent, `GET /tree.json`'s
  `site_version` / `site_build` for it, the state words a box's `status.json` may use, a parent roll-up's `blocked`, and
  the vendored copy of blackbox_agent (now the whole release). A box with a committed `site/index.html` (the acceptance
  fixture's) and a box with neither are served exactly as before.

## 1. Criteria

| # | Criterion | Weight |
|---|---|---|
| C1 | The page is exactly the box's own: what its own Pages workflow deploys, from the stock part, never a look of ours | 30 |
| C2 | A box holds nothing for Vibe Tracks and nothing here writes one (S1.2) | 25 |
| C3 | Live: a new commit shows on the open page within seconds, the sidebar untouched (S1.4) | 15 |
| C4 | Bounded: vt serve's memory does not grow with the sites (lane M is shrinking it); the disk cache has a ceiling | 15 |
| C5 | Works offline and in the acceptance stage (no network, no `blackbox` on PATH), and follows blackbox_agent releases | 15 |

| Where the site comes from | C1 | C2 | C3 | C4 | C5 | Total |
|---|---|---|---|---|---|---|
| **A. `blackbox build --box <folder> --ref <HEAD> --out <vt home>/cache/…`, the vendored release (an installed newer `blackbox` wins), one build per box, served from disk** | 5 | 5 | 4 | 4 | 5 | **93** |
| B. `blackbox serve` per open box, framed by its port | 5 | 5 | 2 | 1 | 3 | 69 |
| C. Fetch the box's GitHub Pages site | 4 | 5 | 1 | 5 | 0 | 62 |
| D. Draw the box's `state.json` with Vibe Tracks' own parts | 1 | 5 | 4 | 4 | 4 | 66 |

B is a long-lived process per box (memory per box, a port each, a restart on every commit). C is behind every push by a
CI run, and private boxes have no Pages at all. D is the second look PEP 0024 retired.

## 2. How a box builds its site: read from the box, first match wins (`core/box_sites.py` `kind`)

| kind | when | served from |
|---|---|---|
| `package` | a `.github/workflows/*.yml` line (comments aside) uses `…/blackbox_agent/.github/workflows/site.yml@…` or runs `blackbox build` | `<vt home>/cache/box-sites/<folder name>-<hash>/<HEAD sha>/`, what `blackbox build` wrote |
| `files` | its `site/index.html` | the box's `site/`, as files (PEP 0024 §5, unchanged) |
| `readme` | neither | its README, rendered (PEP 0024 §5, unchanged) |

WHY the workflow decides, and before `site/index.html`: the workflow is the box's own statement of how its live page is
built, so the local page is the one it deploys; and the package never uses a box's `site/index.html` (`blackbox check`
calls it stray), so a leftover one must not shadow the real landing. All of Zach's boxes on 2026-11-25 (vibetracks_agent,
trajectory_tracking_agent, claude_party_agent, robot_sdk_agent, robot_viz_agent, agent_activity_agent,
blackbox_agent_agent) are `package`; the ruler's fixture boxes carry the pre-package template's workflow (it publishes the
committed `site/`) and a `site/index.html`, so they stay `files`.

## 3. The build and its cache

- **What builds:** `blackbox build --box <folder> --ref <sha> --out <tmp>` then a rename to `<sha>/`. It reads the box
  through `git archive` / `git show` at that commit and writes only `--out` (blackbox_agent's own rule), so nothing lands
  in the box. Which `blackbox`: PEP 0026's rule, now for every verb: an installed `blackbox` whose `--version` is newer
  than the vendored copy, else the copy, run `python3 -I -B`.
- **The vendored copy is now the whole release** (`tools/vendor_blackbox.py --repo <release checkout> --ref v0.1.8`):
  every file of `src/blackbox_agent/` at the tag (the CLI, `scaffold/`, `fold/`, `dashboard/`, `template/`, `skill/`),
  425 files, 17 MB on disk (5 MB in git), byte for byte the package `uvx --from git+…@v0` installs, with a sha256 per
  file in `VENDOR.json`. One copy serves `vt new` (PEP 0026) and the build; `blackbox new`'s files are unchanged from
  0.1.7 (0.1.8 changed only the reusable workflow).
- **When** (amended by §9: every box of the tree is built in the background): vt serve queues a build when a package box is opened (`GET /box/<id>/`) and its HEAD is not built, and when
  the page's one-second `GET /tree.json` finds that a box with a build has a newer HEAD (HEAD is read from the box's git
  files, never a process). One worker thread per vt serve builds the queue in order, one `blackbox build` process at a
  time; a box folder's build holds an OS lock, so Stable and Preview (one vt home) never build the same box twice. A
  failed build is not retried by the same vt serve until HEAD moves.
- **Trust:** the build runs the box's own fold tools at that commit when it has them (`ablations/costs.py`,
  `ablations/study.py`, run by blackbox_agent's fold as a subprocess on a `git archive`), exactly as `blackbox serve` and
  the box's own CI do. So listing a box is trusting its code, as running its tests would be. All of Zach's boxes are his
  own; a box `vt add`-ed from someone else's URL keeps its page sandboxed on the other origin (PEP 0024 §5), but its build
  runs here. An opt-out key on the tree entry (build it never, show its README) is left for when a foreign box is listed.
- **While it builds:** the older build is served (the page stays on the last commit, then moves); before the first one,
  a one-line page says it is being built. A box whose build fails shows its README with the reason above it.
- **Bounded** (amended by §9: in vt serve the tree is the bound): one finished build per box (the previous one is removed when the next lands), at most 16 box folders and
  512 MiB in all (the least recently built go first; the newest build is always kept); a `.tmp-*` older than an hour (a
  build whose process died) is removed. WHY bytes, not only a count: most sites are 17 MB (the stock dashboard), but a box
  that commits its own media is more (trajectory_tracking_agent: 167 MB), and this machine's disk is 97 % full. vt serve
  keeps no site in memory: each file is read from disk per request, as a `files` box's are. The cache is a cache:
  deleting `<vt home>/cache/box-sites/` loses nothing.
- **Measured on Zach's boxes (2026-11-25):** a build takes 0.7-2.2 s (trajectory_tracking_agent 15.7 s, 167 MB);
  claude_party_agent's does not build at all with blackbox-agent 0.1.8 (its fold divides by a zero objective,
  `fold/lib/ideas_model.py` `_pct`), so it shows its README with that reason above it until the package is fixed.

## 4. `GET /tree.json`, per box

- `site_version`: for `package`, the commit of the build being served (null before the first); for `files`, its
  `site/index.html`'s mtime (unchanged). The page already reloads the frame, and only the frame, when it changes (PEP
  0024 §5), so a new commit reaches the open page as: commit → build → `site_version` moves → `location.replace`.
- `site_build`: `{"kind": "package", "head", "built", "phase": built | building | pending | failed, "error"}`, or
  `{"kind": "files" | "readme"}`. `site` is true when there is a site to show.

## 5. One state vocabulary (`core/box_states.py`)

ai-team-status/1 names no closed list of `status` words, so the words in use are mapped in one table:

| `status.json` says | the page shows | whose word |
|---|---|---|
| `working`, `on_track`, `running` | Working | the format; the AI Team directory; agent_activity_agent (its loop is running) |
| `idle`, `watching` | Idle | the format; robot_viz_agent ("asleep … done until an input moves") |
| `blocked`, `waiting_on_zach`, `needs_you` | Needs you | PEP 0024; the AI Team directory |
| `done`, `paused`, `error` | Done, Paused, Error | the page's own words |
| anything else, or none | Unknown | |

Case, spaces and dashes are forgiven ("Waiting on Zach"). The box's own word stays in `raw_state` and in the state's
`why`. A parent's roll-up keeps `counts` in the boxes' own words (PEP 0025) and gains `blocked`: how many descendants
wait on Zach, whatever word each wrote; the sidebar's and Home's "N blocked below" read it.

## 6. The sidebar at a short window (S1.4)

The list keeps its scroll when the sidebar is drawn anew, and when the window gets shorter the selected row is scrolled
back into the list's view (only then, so a person's own scroll is never moved). WHY: at 1400×420 the box S1.4 opens sat
half under the account footer, so its row could not be clicked.

## 7. Out of scope

Watching a box's working tree (the package builds commits, never uncommitted files, so a rebuild would show nothing
new); building boxes never opened (taken back by §9); sharing the 17 MB dashboard between builds (hard links); moving the ruler's fixture
boxes to the package format (ruler v3, Zach's call).

## 8. Amendment, 2026-11-25: a track opens on its box's dashboard

Zach, 2026-11-25: "In vibe tracks I like how when you go to the track it opens straight on the dashboard page." Until
here a track opened on its box's landing (`/box/<id>/`, "THE GOAL … Open the dashboard →"), one click short of the page
he reads. Lane D (`vt/dash-first`); scored by ruler v2 as `dash-first-1` against `bb-0110-1`.

- **The default page** (`core/box_sites.py` `default_page`): `dashboard/` when the site being served has
  `dashboard/index.html` (every package box once built; a files box that commits one), else the landing, exactly as
  before (a package box before its first build, the ruler's fixture boxes, a box with only a README). `GET /tree.json`
  says it per box as `site_default` (`"dashboard/"` or `""`). What `GET /box/<id>/…` serves, the build, the cache and
  the other origin are unchanged: the landing is still `/box/<id>/`, and the box's own links between the two (its site
  bar's name → `index.html`, the landing's "Open the dashboard" → `dashboard/`) work as on its Pages site.
- **The address names the page** (`static/boxpage.js`): `#/track/<id>` is the page the track opens on (so a sidebar
  click, a typed or pasted `#/track/<id>` and the keyboard open the dashboard), `#/track/<id>/landing` the landing, and
  any other page of the box's site its own path (`#/track/<id>/comparison/`). The address still names the track (S1.1).
- **The address follows the frame.** The frame's page cannot be read from the page (another origin, on purpose, PEP
  0024 §5), so the frame is a small host on the box's origin (`static/box-frame.html?src=/box/<id>/<path>`) around the
  box's page: it reads its frame's address on each load and hash change and says it with `postMessage`; the page checks
  the sender and the box, and rewrites its own address with `replaceState`. So the frame's own navigation is the one
  history entry (Back and Forward move the frame, and the address follows it), nothing reloads, and a reload opens the
  page the address names. A new commit (S1.4) reloads the frame on the page and tab it is on, where it went back to the
  landing before.
- **WHY a host and not a script added to the box's pages:** the box's pages are served byte for byte as it built them
  (C1); a script in them would be a change of ours inside the box's page, and a box's own Content-Security-Policy could
  refuse it. The host holds no token and listens to nobody (the page moves it by replacing its address), and it frames
  only `/box/…` pages of its own vt serve. **WHY not a redirect of `/box/<id>/` to the dashboard:** the address would not
  follow the frame, a reload would lose the landing, and `/box/<id>/` would stop being the landing every other reader
  (the ruler, a copied link) expects.
- **Not here:** the dashboard's own tab (`dashboard/#spec`) is not in the address, so a reload of the page opens the
  dashboard on its first tab (a live reload keeps it); a box whose `nav.json` names another home dashboard
  (`site.home`) still opens on `dashboard/` (all of Zach's boxes on 2026-11-25 name it).

## 8.1 Amendment, 2026-11-25: a track's page shows fast when it is clicked

Zach, 2026-11-25: "how fast the screens apper when you click them right now they take wayyyyy to long to load"; his
screenshot showed the main pane blank white after a click. Measured on his Preview (headless Chromium): every click built
the box's frame anew, so even a box opened a second earlier loaded in full, 94-112 requests and 2.5-5 MB (the stock
dashboard is ~90 ES modules, each revalidated, none shared between boxes), 0.9-1.2 s from the click to the dashboard at
best and 7.6 s with a slow server. Lane F (`vt/speed-frames`) changes only the page's side; vt serve's side (prebuilt
sites, a cheaper `tree.json`) is lane `vt/speed-prebuild`.

- **Each box opened keeps its frame** (`static/boxes.js`). The pane holds one frame (and frame host) per box opened, not
  one for all: the box the route names is shown, the others are parked out of the pane (their own size, so their page
  keeps its layout, tab and scroll; out of the viewport, so the browser renders nothing of them, runs no animation
  frame and hit-tests none; `inert`, `aria-hidden`). Opening a kept box shows its frame as it was left, asking vt serve
  for nothing; a route naming another page of its site moves it there as before. At most `KEEP` (8) frames are kept,
  the least recently opened going first. WHY 8: each kept dashboard frame measured 14 MB (PSS of every browser process,
  site isolation on, a forced GC before each reading, 12 of Zach's boxes kept one after another) and the page's own
  renderer 98 MB, so the 7 parked frames at most double the app's renderer memory; and 8 stays well under the 16 box
  sites vt serve kept built at the time (§3). With §9 keeping builds for the whole tree, the desktop browser now
  holds 24 frames. Browsers reporting up to 4 GB of memory hold eight. The eight-frame limit evicted every dashboard
  in an 18-track loop. [The paired browser run](../../reports/dashboard-revisits-2026-11-25.html) measures revisits and
  the increase in renderer memory.
- **A kept frame follows its box** (S1.4): when `tree.json`'s `site_version` for a kept box moves to a new build, its
  frame reloads in place (`location.replace`, so no history entry), shown or parked, on the page and tab it was left
  on; a parked frame that was on the page its track opens on follows that page (the "building" landing → the dashboard).
  A parked frame whose build vt serve removed (`site_version` back to none) is left as it is until a build lands. WHY:
  reloading it would ask for that build again, which removes the next kept box's build, round the kept boxes.
- **The address and history are §8's, per frame:** the frame host of the box on screen says where its page went and
  the address follows with `replaceState`; a parked frame's word never moves the address. A row's click is the one new
  entry (a hash change); Back and Forward between two boxes show each kept frame as it was; a frame's own navigation
  stays its one entry. A box removed from the tree loses its frame.
- **Measured** (2026-11-25, a scratch `vt serve` over a copy of Zach's tree and builds, 8 of his boxes, headless
  Chromium, the time from the row's `pointerdown` to that box's dashboard painted in the pane, the median of 8 opens;
  the machine was shared, load 50 on 24 cores): opening a box again went from 494 ms and 100 requests (all 304s) to
  148 ms and none of its site (the requests left are the page's own one-second polls; the click's own press, 90 ms in
  the probe, is inside both numbers).
- **A box starts loading on the press** (§8.2, `static/boxes.js` `prepare`): the press (`mousedown`) of a link that opens
  a box (a sidebar row, a row on Home; the primary button, no modifier key, not on the row's own ··· menu or fold) makes
  that box's frame and starts its site loading, so the load overlaps the press (however long the button is down) instead
  of starting at the click. The press moves nothing on screen: the frame loads unseen, in the pane but invisible
  (`data-frame="loading"`), so the browser renders it (out of the viewport it would not run the animation frames the
  stock dashboard waits on before it draws); the click then shows it. A box already kept is left as it is. A press that
  turns into a drag or goes nowhere leaves a frame kept like any other, within `KEEP`. WHY not on hover: a
  pointer on its way down the list crosses many rows, each a ~100-request load on the one vt serve, and loads at once
  slow each other (measured: 6 dashboards loading together took 4.5 s each, against 1.1 s alone), so a hover would slow
  the box actually clicked; the press is the first moment the box is chosen. Measured (the probe's 90 ms press): the first
  request for the box's site went from 120-170 ms after the press to 8-12 ms (medians per pass, 4 of Zach's boxes); the
  time to the drawn page moves by the same amount but was inside the shared machine's noise (load 50-90 on 24 cores).
- **No blank pane while a box draws itself** (§8.3). The frame host says, with each word, whether the box's page has
  drawn itself yet: `{vt: 'box-frame', href, ready}`. The stock dashboard says so itself (`window.__dash.ready`, the word
  blackbox_agent's `dashboard.js` names "what a headless check waits on", or an error in `__dash.errors`); any other page
  (a landing, a README, the "building" line) has drawn itself by its `load`. `ready` is per page of the frame: once
  true it stays true for that page (the dashboard's own tab changes say nothing new). A page that never says is taken
  as drawn after 17 s, the dashboard's own longest wait before it says ready (400 animation frames, ~6.7 s at 60 Hz, then
  up to 10 s for a note); the page gives a frame whose host never speaks (vt serve restarting under it, an error page)
  the same 17 s. A host that sends no `ready` is taken at its word: drawn.
  - **From a box:** the box clicked loads in the pane, invisible, and the last box's page stays on screen exactly as it
    was until the new one has drawn, then the two swap in one frame. The kept page is `inert` meanwhile (it is no longer
    the route's: nothing in it can be clicked), and a thin line in the accent colour moves along the pane's top.
  - **From Home** (no box on screen to keep): the pane in the page's own colours says "Opening <name>…" until the page
    has drawn.
  - The address, the sidebar's selection and the page title move at the click, as before; a frame moving within its own
    box (a link in it, Back, a live reload) stays on screen as before. The line and the label show only after 100 ms,
    so a switch done by then (a kept box, a press's frame already drawn) shows neither: under 0.1 s a change reads as
    instantaneous (Nielsen, *Usability Engineering*, 1993, ch. 5).
  - WHY keep the last page rather than a placeholder each time: the white Zach saw was the dashboard's own empty
    `<body>` (`background: #fff`) waiting for its ~90 modules, and a placeholder in the page's colours is as blank in the
    light theme (`--page` is `#fcfcfb`); a held page then one swap is one change on screen where a placeholder is two,
    and it is how Chrome itself moves between two pages of one site (paint holding: the old page stays until the new
    one's first paint).
- **Measured, §8.1-8.3 together** (2026-11-25, a scratch `vt serve` over a copy of Zach's tree and builds, 8 of his boxes,
  headless Chromium; the time from the row's `pointerdown`, a 90 ms press, to that box's dashboard drawn and on top of
  the pane, stamped in the pages; the machine was shared, load 50-70 on 24 cores, so main and this lane were driven
  in one browser, one open each in turn, 16 opens per row):

  | Open | main | §8.1-8.3 | paired difference (median) |
  |---|---|---|---|
  | again, in the same page | 1079 ms (max 2244), 101 requests, 31 kB | 143 ms (max 226), none of its site | -864 ms |
  | first, cold HTTP cache | 1360 ms (max 2415), 101 requests, 2.7 MB | 1303 ms (max 2239), the same | -160 ms |
  | first after a reload, warm cache | 974 ms (max 2147), 101 requests, 31 kB | 762 ms (max 2109), the same | -166 ms |
  | the first request for the box's site | 121-137 ms after the press | 5-7 ms after the press | |

  The pane is never blank on the way (`tests/test_box_frames_kept.py` `NoBlankPaneTest`: the last page's pixels are
  unchanged until the new one has drawn). A first open still asks vt serve for the box's ~100 files (the stock
  dashboard's ES modules, each revalidated), which is vt serve's side (lane `vt/speed-prebuild`). Tried and not kept:
  hearing the dashboard's `ready` through a MutationObserver as well as the frame host's 16 ms timer, and painting the
  loading frame at opacity 0.001 rather than hiding it; neither moved the 30-150 ms from "drawn" to "on screen"
  (measured both ways).

## 9. Amendment, 2026-11-25: every box is built before it is clicked, and the tree bounds the cache

Zach, 2026-11-25: "how fast the screens apper when you click them right now they take wayyyyy to long to load" (he
clicked Blackbox Agent Agent and the pane stayed white). Measured on his Preview: 15 of his 24 boxes had never been
built, a box was built only when first opened, one build at a time (0.3-6.7 s each, behind whatever was queued), and the
cache kept 16 boxes, fewer than his tree, so a box opened again later was often built again. Lane S
(`vt/speed-prebuild`).

- **Built in the background** (`core/box_sites.py` `prebuild`, `views/serve.py` `prebuild`): soon after vt serve starts
  (a thread, page open or not) and whenever a read of the tree finds a package box whose HEAD is not built (a box that
  joined the tree, a new commit), the box joins a background queue, the tree's open boxes before its archived ones. A
  failed build is still not retried until HEAD moves.
- **`PREBUILD_AT_ONCE` = 4 at a time** (never more than the machine's cores). Measured by building all 24 of his boxes
  from nothing at load average 32 on 24 threads: one at a time 82 s, two 42 s, three 30 s, four 23 s, six 25 s, eight
  24 s; past four the longest single build (trajectory_tracking_agent, ~20 s) is the floor, and each build only gets
  slower.
- **A box being opened jumps the queue:** `GET /box/<id>/` of a box whose HEAD is not built starts its build at once on a
  thread of its own (taking it out of the queue), so it never waits for the four background builds; one already
  building is waited for.
- **The tree is the bound:** every box in vt serve's tree keeps its one build, and the folder of a box that left the tree
  is removed at the next build. WHY no count or byte cap in vt serve: a cap below the tree evicts what the background just
  built, and the next pass builds it again, forever. Measured: his tree of 47 boxes on 2026-11-25 builds to 1.18 GB (most
  boxes 17-24 MB, trajectory_tracking_agent 171 MB), with 37 GB free. `MAX_BOXES` / `MAX_BYTES` (16 / 512 MiB) still
  bound a build made with no tree known (a script, the tests).
- **The disk floor:** no background build starts while the cache's disk has less than 1 GiB free, GNOME's own low-disk
  line on this machine (gsd-housekeeping `free-size-gb-no-notify` = 1); a box being opened still builds.
- **Unchanged:** what is served, the cache's layout and lock (Stable and Preview never build one box twice), the older
  build served while a new one builds, `GET /tree.json`'s fields.

## 10. Amendment, 2026-11-25: `GET /tree.json` reads no box that has not moved

Measured the same day: the page asks for `/tree.json` every second, and each read computed every box's facts again
(~15 stats and a few small reads per box) before it could answer even a 304. Idle that is 10 ms; but every stat in vt
serve's process gives up the GIL to the tick's pass beside it, which keeps it for 5 ms (the reason `live.NotesWatch` is a
process), so under the tick a 304 took 0.3-2.6 s on his Preview, and every other request, the box page's own ~95 files
included, waited behind it. Lane S (`vt/speed-prebuild`).

- **A child process looks at the boxes** (`views/boxwatch.py` `BoxWatch`; stdlib, `-S`, no module of ours): every 1 s
  (the page's own ask) it takes each box's signature, the size and time of every file the box's facts read (the required
  files, site/index.html, site/dashboard/index.html, site/data/state.json, ideas.md, .git/config), every `*.md` in
  agents/ and feedback/, every workflow, HEAD and the ref it names (read from the git files), and the box's cache folder
  and build.json, and prints the boxes whose signature moved. One look of his 47 boxes costs it 5-6 ms.
- **A read stats the tree file and answers** (`TreeView.current`): when the tree file has not moved, the kept view is the
  answer (a 304 for the page's ETag) and no box is read. The boxes the child reported, and the boxes whose build state
  moved in this process (`box_sites.epochs`: queued, built, failed), are read again by a thread of vt serve's own,
  woken by each report, page open or not; the other boxes' facts are taken as kept (`boxes.view(..., trusted=...)`).
  The page's next read gets that view. WHY a read never waits for that thread: a read stuck behind 47 boxes read again
  (the child's first look reports every box) took 4.3 s under a tick-like load.
- **Unchanged contract:** the ETag (a 304 until something changed), the fields, live updates, S1.4. A box's change shows
  within ~2 s of the write (at most one look and one ask; it was one ask). A tree edit (`vt tree`, act/tree, a hand edit)
  shows on the very next read, and so does a note filed by act/boxfeedback. With no child (it could not start, or died),
  every read computes the view exactly, as before. Each new view queues the background builds of §9 (it replaces the
  per-read check). `/rollup/*.json` start from the same view.
- **Measured** (his 47-box tree in a scratch vt home, a thread holding the GIL in vt serve as the tick's pass does):
  a 304 took p50 291 ms / max 1.2 s before, 15 ms / 92 ms after; idle, ~10 ms before, 1.5-2 ms after.

## 11. Amendment, 2026-11-25: answers leave at once (no Nagle)

Measured on the click path: every file of a box's site took 43 ms to arrive on a kept-alive connection, even idle. vt
serve writes an answer as two writes, the headers and then the body; with Nagle's algorithm on, the body waits until the
headers are acknowledged, and the browser delays that acknowledgement (Linux: at least 40 ms; macOS ~100 ms). A
dashboard's 95 files over six connections took 700 ms that way. vt serve's handler now sets `TCP_NODELAY`
(`disable_nagle_algorithm`): 1.2-1.9 ms per file, 180 ms for the 95. No answer changes; every route, the page's own files
and bundle included, gains the same. Lane S (`vt/speed-prebuild`).

## 12. Amendment, 2026-11-25: a box page's files are served from the kept view

Each of the ~95 files of a box's page read the tree file, the box's workflows, its HEAD (two or three git files), the
cache folder's listing (twice) and build.json, and took the real path of the build and of the file: 177 syscalls per
file (counted with strace on his robot_sdk_agent's dashboard), each of which waits for the tick's GIL. Lane S
(`vt/speed-prebuild`).

- **From the kept view** (`TreeView.track`): the box's folder and its `site_build` come from §10's view (one stat of the
  tree file). A package box whose view says `built` is served from `<cache>/<box>/<built sha>/` at once; anything else
  (pending, building, failed, a files or readme box) takes the path of §3 and §9 as before, and so does a file the
  view's build no longer holds (a build replaced in the second since the view).
- **No realpath when nothing on the way is a link** (`serve._open_in`, package builds only): the cache folder's real
  path is kept per box, and the file is opened under it with no link allowed on any component, which, with the plain
  parts `/box/` already insists on, is the file the full check would find. When that open fails (a link inside the
  build, no such file), the full check runs as before: a link inside the build is still followed within it, one out of
  it still refused. A box's own folder (files and readme boxes) always takes the full check: a person may move or
  relink it.
- **bundle.json** (`Served.bundle`, asked by every `/box/` and `/tree.json` answer) is read again only when its stat
  moved.
- **Measured:** 177 → 51 syscalls per file (strace, the same 190 requests); a GIL-holding thread beside it, sequential
  files p50 18-42 ms → 13-21 ms. With a half-typed hand edit of the tree file, a box's files are now served from the
  last good tree (they were 404 until the edit parsed), as the sidebar already was.

## 13. Amendment, 2026-11-25: every Blackbox dashboard uses the current package

- **Version parity.** Local Vibe Tracks shall build every package-backed Blackbox site with the newest Blackbox
  package available to the running channel (its bundled version or a newer installed `blackbox`). A dashboard on an
  unchanged box commit shall receive shared features such as **Copy for AI** as soon as its rebuild finishes. Track
  repositories do not need their own upgrade commits.
- **Background refresh.** At launch and when the available package version advances, Vibe Tracks queues any stale
  site across the tree. It serves the last successful site while the upgrade runs and if it fails. The tree reports
  which package version is served, which is selected, and any build error. A build from an older package cannot replace
  a newer successful build of the same box commit.
- **Open dashboards update.** The site identity changes when the new output is published, even at the same box commit,
  so a visible dashboard reloads in place. The idea board's claim revision still identifies the box commit.
- **Copy for AI.** Use the shared builder's handoff. If the package's leak check rejects embedded context, retry
  with the stock repo-only handoff and run the same check. It still includes the chat name, repo, and agent workflow.
- **Acceptance.** Upgrade a running Vibe Tracks instance with multiple package-backed sites already cached and verify
  they all refresh without a visit or a new box commit. In Preview, Copy for AI on Sim to Real Agent and Trajectory
  Tracking Agent must paste the handoff for the selected track, including its exact chat name.

## 14. Agent context in the local Blackbox workspace

**Files** browses the Git tree at the displayed dashboard commit. Open a file to read rendered Markdown or its source.
The file tree identifies submodules, symlinks, binary files and files too large for inline preview. The page reads each
preview on demand. A dashboard still rendering the previous successful build reads that commit's files.

**Skills** gives the same repository an entry point for agent behavior. `AGENT.md` is the overview when present.
Existing projects can use their `AGENTS.md` or `CLAUDE.md` as the overview until they add `AGENT.md`. A portable skill
lives at `skills/<name>/SKILL.md`, with its supporting files alongside it. Existing `.agents/skills/` and `.claude/skills/`
are also discovered. The portable copy takes precedence when a skill has more than one copy. The skill list uses the
stock Data UI table and opens the original Markdown. Copy for AI points the receiving agent to this same context.

The repository browser serves committed blobs only in the local owner workspace. Files and Skills load repository data when opened.

The stock landing page starts with one **Progress** chart. When the ledger contains numerical gate measurements,
its picker switches between the objective and each gate’s recorded worst-task values. **How it’s scored** follows.
The 3D Lens supplies the scoring rules when its left panel covers the objective and every declared gate.
The stock scoring rules remain available for tracks and runs without a complete 3D explanation.

The landing ends with **Agent guide**. It reads the same committed overview as Skills when the reader approaches
that section. Set `landing.agent_guide` in `site/nav.json` to select a committed Markdown guide. Trajectory Tracking
uses this to show its track-specific guide while `AGENTS.md` links the host to that guide and the shared Blackbox
guide. Local Copy for AI includes both guides when the shared guide is present. Links to committed repository files
open their previews in Files.

[Progress and scoring walkthrough](../../reports/landing-progress-2026-11-27.html)

[Workspace walkthrough](../../reports/agent-context-2026-11-27.html) · [Landing guide walkthrough](../../reports/agent-guide-landing-2026-11-27.html) · [Five context proposals](../../reports/agent-context-proposals-2026-11-27.html)
