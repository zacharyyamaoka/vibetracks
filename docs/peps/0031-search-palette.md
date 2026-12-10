---
type: decision
id: "0031"
title: "Search: a palette on Ctrl+K, Ctrl+O and Ctrl+P over the tracks, their pages and their boxes' files"
package: vibetracks
status: accepted
date: 2026-11-25
tags: [decision]
---

# 0031 — Search: a palette on Ctrl+K, Ctrl+O and Ctrl+P over the tracks, their pages and their boxes' files

- **Status:** accepted 2026-11-25, on `vt/search` (a side lane of the 2026-11-25 dispatcher; the Vibe Tracks Agent's ruler
  v3 scores it as S2.11). Numbered 0031: the next free number on every branch that day.
- **Source:** Zach, 2026-11-25 (`zach_brain/Sources/Daily Notes/Daily Note - Nov 25 2026.md`, ~line 1331), with a
  screenshot of Claude's sidebar ("+ New", "🔍 Search  Ctrl+K", "Artifacts"): *"pleae support a search bar … bind it
  also to the hot keys ctrl K ctrl O and ctrk P for now. Please find a good off the shelf lirbary for doing the search.
  You can reference to see what claude transcripts did, and claude party. perhaps you can also look at how like the squick
  switch in obsidan works. Ok regardless my goal is to be abel to like quickly jump to any section in the app with that
  text. Priority should be given to the open vibe track. My use case was that I wanted to see where else it spoke about
  like ruler v1 so I wanted to search the files for ruler v1. Coomuciate wiht the keyboard search agent, and it can provide
  the backend for your search."* `vibetracks_agent/specs/S2.11-search.md` is the item.
- **Builds on:** 0024 (boxes are the tracks; tree.json), 0028 (a box opens on its own site; §8 the address and the frame
  host; C1: Vibe Tracks never writes a box), 0030 (how a stock package is vendored), 0020 (parity).
- **Changes:** a Search row in the sidebar's top rows; one palette (`static/search.js`, `static/search.css`); two read-only
  routes (`GET /search`, `GET /search/catalog`, `core/search.py`); one vendored package (MiniSearch 7.2.0); the backend
  contract shared with the Keyword Search Agent (§5). Registration lines only in the other lanes' files: `serve.py` (the
  two routes, 2 lines), `sidebar.js` (the row, 2), `index.html` (3 tags), `core.js` (the magnifier icon, 1),
  `box-frame.html` (relay the three keys, 7), `boxes.js` (`openAt`, `get`, `list`, 13).

## 1. Criteria

| # | Criterion | Weight |
|---|---|---|
| C1 | Jump to any place that says the text, the open track's first (his words; S2.11) | 30 |
| C2 | Claude's palette: its row, keys, look and behaviour (zero relearning; ClaudeParty already ported it) | 20 |
| C3 | Fast on his real boxes: keystroke to results p50 ≤ 150 ms, vt serve p50 ≤ 50 ms | 20 |
| C4 | Off the shelf where a part exists: the matcher a measured stock library, the full text a stock idea (ClaudeParty's and the transcript viewer's ripgrep-or-scan) | 15 |
| C5 | Read-only and swappable: never writes a box (0028 C1); the Keyword Search Agent can drop a better backend in without touching the page | 15 |

Placement, scored: **A. Claude's centred Ctrl+K panel (picked, 95)**; B. ClaudeParty's palette anchored under the
sidebar's Search row (80: right for ClaudeParty's 300 px window, cramped in a whole-window app where Claude's own Ctrl+K
is the centred panel, `claude-hub/test/fixtures/real-gui/10-search-modal.png`); C. Obsidian's quick switcher as is (70:
names only, no full text, no grouping; its two good habits are kept: an empty query lists what was opened last, and a
pick opens where it lives).

## 2. The palette (`static/search.js`, `static/search.css`)

- **Open:** Ctrl+K, Ctrl+O, Ctrl+P (⌘ on a Mac) from anywhere on the page, a text field included, in the capture phase
  with `preventDefault` (Ctrl+O and Ctrl+P are the browser's Open and Print, which the app never needs); the sidebar's
  **Search** row (Claude's magnifier, "Search", **"Ctrl+K" at the row's right end**, below New track and above the
  tracks: Claude's order, New then Search); `VT.actions.search`. **From inside a box's frame too:** the frame host
  (`box-frame.html`, on the box's origin) listens on the box page's window for the three keys and posts `{vt: 'box-key',
  key}` to the page, which opens the palette only for a message from one of its own box frames and takes the focus back
  (`window.focus()`, then the input). A box page could post it as well; all it can do is open the palette.
- **Close:** Escape, ✕, a click outside. The focus goes back where it was.
- **Look:** Claude's palette as ClaudeParty measured it (`claude-hub/app/src/styles/palette.css`): a 16 px query box
  with ✕, the type tabs **All · Tracks · Pages · Text** (with counts), a 1 px rule, 12 px muted group words, rows of 8 px
  radius with a 20 px icon slot, the match **bold in the primary ink**, a long line cut with an explicit "…" (never a
  silent trim), "↵" on the highlighted row, the key hints at the foot and, once full text answers, "N places · T ms".
  Dark values are Claude's measured ones (panel `#20201f`, highlight `rgb(49,49,48)`, rule `#373636`).
- **Keys:** the first row is highlighted as results come; ↑ ↓ move (wrapping), Enter opens, ← at the query's start or →
  at its end changes type (Claude's), a mouse hover moves the highlight, and a press inside never takes the focus from the
  query box (ClaudeParty's).
- **Groups, in this order** (C1: the open track first in all of them):
  1. **Tracks** whose name matches (≤ 5);
  2. **Pages and sections of the open track**: its dashboard tabs, its files and their headings (≤ 8);
  3. **the open track's places**: every line of its files that says the text, its title as the group's heading and
     "N places" at the right; the first 20 drawn, then "Show N more in <track>" (Enter on it draws them all, ≤ 100);
  4. **other pages and sections** (≤ 5), with the app's own pages (Home, Review, Feedback);
  5. **every other track's places**, one group per track in vt serve's order, 4 drawn each, then "Show N more".
  WHY the open track's places before other tracks' sections: first seen with "ruler v1" on his tree, where eight other
  tracks' headings filled the panel and the open track's own places were below the fold.
- **Empty query:** the open track's tabs, then the tracks opened last (`VT.seenAt`): Claude's "Needs attention / Recents",
  Obsidian's recent files.
- **A row:** the quick switch's rows read the title (match bold) over "<track> · <file>:<line>"; a place reads
  **`<file>:<line>` › its heading** over the line itself with the match bold; the right end says where Enter opens it
  (Landing, Spec, Spec note, Feedback, Ideas …). A place's line keeps at most 40 characters before its first match, from
  a word's start, with "…" where it is cut (ClaudeParty's lead-in re-cut): a row holds about 110 characters, and a match
  late in a long line was first seen hidden under the row's own ellipsis.
- **The index is built off the keys:** when the catalog arrives (the page's idle read) and right after the palette opens;
  a keystroke only searches it. WHY: building it takes 90-300 ms for his 8.7k items, first seen as a 170 ms first key.

## 3. The matcher: MiniSearch 7.2.0, measured on his boxes

The quick switch matches in the page, at every keystroke, over **9,154 items** read from his 49 boxes on 2026-11-25 (49
tracks, 490 dashboard tabs, 1,579 files by title and path, 7,036 headings of level 1-3). **30 queries with a known target**
(track names whole and partial, typos "kinematc", "trajetory", an abbreviation "kincal", spec ids "S2.11", note titles
and file names), each **typed one key at a time**: every prefix is a timed search (358 searches). Node 22, the same
haystack for each (a track's title and id, a file's title and path, a heading's text).

| Library (version) | Build | p50 / keystroke | p95 | max | Wanted item first | in top 5 | MRR |
|---|---|---|---|---|---|---|---|
| **MiniSearch 7.2.0** (prefix, fuzzy 0.2, AND) | 87 ms | **0.24 ms** | 3.7 ms | 9.1 ms | **27 / 30** | 29 / 30 | **0.933** |
| FlexSearch 0.8.212 (forward) | 136 ms | 0.008 ms | 0.56 ms | 9.6 ms | 24 / 30 | 28 / 30 | 0.856 |
| uFuzzy 1.0.19 (intraMode 1) | 15 ms | 0.84 ms | 3.3 ms | 19.5 ms | 17 / 30 | 29 / 30 | 0.729 |
| Orama 3.1.18 (tolerance 1) | 494 ms | 0.58 ms | 10.9 ms | 33.7 ms | 17 / 30 | 22 / 30 | 0.657 |
| fuse.js 7.5.0 (threshold 0.4) | 10 ms | 40.6 ms | 125 ms | 465 ms | 5 / 30 | 26 / 30 | 0.496 |

**MiniSearch**: the best ranking by a clear margin (BM25 over tokens, prefix and fuzzy per term) and well inside a frame
at every keystroke; FlexSearch is faster but ranks worse, and all five miss "kincal". Its UMD build is one file with no
dependencies, so the page loads it as a plain script (no build step, no network: C4). Re-run: `tools/search_bench/`
(`build_corpus.py` reads the boxes read-only, `bench.mjs` the five libraries at the pinned versions; results in
`tools/search_bench/results-2026-11-25.json`).

**Not MiniSearch for the full text:** an index of every line (54,917 non-empty lines, 4.8 MB to ship to the page) takes
1.2 s to build in the page, and its token AND is not a phrase: for "ruler v1" it returns 1,619 lines of which 716 say
the phrase (the scan below finds 719). The full text stays on vt serve.

**Vendored** like 0030's Headless Tree: `vibetracks/home/static/vendor/minisearch/` holds the npm tarball's
`package/dist/umd/index.js`, `package/package.json` and `package/LICENSE.txt` byte for byte, with `manifest.json` (each
file's sha256) and `VENDOR.json` (version, the registry's sha512 integrity, the manifest's hash). Refreshed only by
`tools/vendor_minisearch.py`, which checks the tarball against the pinned integrity before it writes anything
(`--tarball` for a machine with no network); `tests/test_search.py` holds each file to its hash. Loaded as
`static/vendor/minisearch/index.js` (`window.MiniSearch`), before `static/search.js`.

## 4. Where a pick opens

The page asks `VT.boxes.openAt(track, page, frame)` (boxes.js): the route moves as a row's click moves it, and the frame
is sent to `frame`, the box page's own hash, at once. The server says what shows a file (`core/search.py`, `where`):

| File | Shows on (a box with a dashboard) |
|---|---|
| `README.md`, and any file no tab shows (`AGENTS.md`, `CLAUDE.md`, …) | the landing (`#/track/<id>/landing`), the closest page |
| `OBJECTIVES.md` | `#objective` when the box is linked, else `#spec` |
| `specs/<id>-….md` (front-matter `id`, else the name's leading id) | `#node=spec:<id>` when linked, else `#spec` |
| `feedback/*.md` (front-matter `id`) | `#node=feedback:<id>` when linked, else `#feedback` |
| `ideas.md` · `REFERENCES.md` · `NOTES.md`, `notes/` · `PROGRESS.md`, `docs/`, `reports/` | `#ideas` · `#references` · `#notes` · `#analysis` |

**Linked** = the box has a `SOURCES.md`, from which its dashboard builds `state.links`. WHY: without links the viewer's
note and objective pages draw only "Where each spec came from is not cited yet" (`bb-links`' empty state, seen on
`vibetracks_agent`'s S2.11), so the tab that lists the note is the page that shows it. A box with no dashboard (a box
with only a README, a site with no dashboard) shows every hit on its landing. A track and a tab open as their row does.

**Not done:** a hit in a dashboard tab or a note's page opens that page, not scrolled to the line (the dashboard routes by
its hash and takes no line), and a hit in a file no page shows opens the landing. A hit on a README of a box with no site
lands on the README, whose top is on screen. Text fragments (`#:~:text=`) would scroll to the words, but the box page sits
two frames deep on another origin, where Chromium does not apply them (measured 2026-11-25, Playwright's Chromium: a
top-level page with `#:~:text=needle%20phrase` scrolled to 9,530 px; the same document as the inner frame of a frame on
the other loopback name stayed at 0). The way to the line is the frame host, which shares the box page's origin: told
the text, it can find it in the page once drawn (`window.find`, or a walk of its text) and scroll to it. That is a
change to box-frame.html and boxes.js's frame address, left for after vt/speed-frames lands. Opening the file at its
line in an editor is the other next step (the row menu's Open in › already knows his editors).

## 5. The backend: one contract with the Keyword Search Agent

Zach: *"Coomuciate wiht the keyboard search agent, and it can provide the backend for your search."* The Keyword Search
Agent (`~/keyword_search_agent`, a black box that benchmarks off-the-shelf search backends) froze this with us on
2026-11-25 (its OBJECTIVES.md §1, ruler v1); there is one contract, not two.

- **A doc is one section of one file:** `{id, scope, file, title, heading, line, text}`. `scope` the track id; `title`
  the file's title (its first `#` heading, else the front matter's `title`, else its name); `heading` the heading path
  (`"S2.11 Search… > Why"`, `""` for the preamble); `line` the 1-based line the section starts on; `text` its lines,
  the heading line included. `id` is `<scope>/<file>#L<line>`, opaque to the page. Headings inside fenced code are text.
- **A backend** is an object with `index(docs)` and `search(query, k=20, scope=None) -> [{id, score, line?}]`, plain
  dicts, best first. A section may come back once per matching line, `line` absolute in the file; a backend that cannot
  find lines leaves `line` out and the page shows the section's start. Ranking `scope`, the open track, first is the
  backend's job: vt serve does not re-rank. At most `k` distinct sections.
- **In Vibe Tracks:** vt serve loads `VT_SEARCH_BACKEND` (`"package.module:factory"`; default
  `vibetracks.core.search:PhraseScan`) once. A name that does not load is said in every answer (`backend_error`) and
  PhraseScan answers instead. vt serve calls `index(docs)` with the whole list whenever a file changed, and `search` for
  each request. Stdlib only on the page's machine (vt serve runs on `/usr/bin/python3`, and there is no system ripgrep on
  his workstation), so an in-app backend is Python; the agent marks its stdlib-only solutions and names the best one
  against C3's budget.
- **PhraseScan** (the default; the agent's control): the query as one phrase, case folded, any run of spaces between its
  words, found in every section's text in memory (a substring test of its longest word skips most sections first). One
  hit per matching line. Score: 1000 for the open track; the file's weight (README 60, OBJECTIVES 55, specs/ 50,
  feedback/ 45, ideas.md 40, NOTES.md and notes/ 35, docs/ 30, PROGRESS.md 25, the rest 20); +25 when the section's
  heading or the file's title says it; +10 for the heading line itself. Ties keep the tree's order, then the file's, then
  the line's.
- **The corpus** (`Corpus`): every box of the tree (archived ones last), its Markdown as git lists it (`git ls-files
  --cached --others --exclude-standard`: tracked and untracked, never ignored), else a walk without `.git`,
  `node_modules`, `site`, `.venv`, `venv`, `dist`, `build`, `outputs` or caches; under either, no path through a `vendor/`
  or `node_modules/` folder, no LICENSES / THIRD_PARTY / NOTICES roll, nothing in the box's built `site/`. WHY git's list:
  on his 49 boxes a plain walk reads 401k lines, 329k of them generated build output (`outputs/`); git's list is 74k
  lines, 1,602 files, 8,151 sections. Kept in memory; looked at again at most once a second **in the background** (each
  file's mtime and size; a box is listed again when its git index or a folder holding its Markdown moved, and every
  30 s regardless), so a keystroke never waits on the disk, and a saved file is found about a second later.
- **Read-only:** nothing here writes a box or Vibe Tracks' home (`tests/test_search.py` holds every file of three boxes
  to its bytes and mtime around a search).

## 6. The two routes

`GET /search?q=<text>&track=<open track id>&k=<sections, default 1000, ≤ 5000>` → `vt-search/1`:

```json
{"schema": "vt-search/1", "q": "ruler v1", "track": "vibetracks_agent", "backend": "PhraseScan",
 "places": 746, "truncated": false, "took_ms": 21.3, "search_ms": 20.1,
 "corpus": {"version": "4d4f683bdb383c27", "files": 1602, "sections": 8151},
 "tracks": [{"track": "vibetracks_agent", "title": "Vibe Tracks Agent", "open": true, "linked": false, "count": 14,
             "hits": [{"id": "vibetracks_agent/specs/S2.11-search.md#L12", "file": "specs/S2.11-search.md", "line": 14,
                       "heading": "S2.11 Search… > Requirement", "title": "S2.11 Search…", "score": 1050,
                       "where": {"kind": "spec", "id": "S2.11"},
                       "text": " abel to like quickly jump…", "ranges": [[123, 131]], "cut_before": true, "cut_after": false}]}]}
```

Groups in the backend's order (the open track's first when the backend honours `scope`); `count` every place of that
track returned, `hits` the first 100; `truncated` when `k` sections came back (the page writes "1000+").
`GET /search/catalog` → `vt-search-catalog/1`: `{version, items: [{t, f, h, w, l?}], linked: {<track>: true}}`, every
file (title `h`, path `f`, where it shows `w`) and heading of level ≤ 3 (with its line `l`), behind an ETag (its version)
so the page's read on each open is a 304 until a file changed; the page reads it once when idle after load. Both answer
the owner's page only (a share bundle: 404) and are as readable as `tree.json` and `/box/<id>/…` already are to a page on
either loopback name.

## 7. Measured

On his tree (49 boxes, 1,602 files), vt serve on this branch over a throwaway HOME, Playwright's Chromium at 1400×900;
10 queries typed at 110 ms a key (102 keystrokes, 54 full-text answers drawn), timed in the page with
`performance.now()` from the key's input event to the rows drawn (`window.__vtSearch.samples`), 2026-11-25 20:19 UTC:

| What | p50 | p90 | max |
|---|---|---|---|
| vt serve's own time per answer (`took_ms`) | 10.4 ms | 23.2 ms | 49.2 ms |
| keystroke → quick-switch rows on screen | 3.5 ms | 8.9 ms | 49.4 ms |
| keystroke → full-text rows on screen (40 ms debounce + vt serve + draw) | 85.2 ms | 132.6 ms | 165 ms |
| the first answer after vt serve starts (git lists 49 boxes, reads 1,602 files) | ≈ 1 s, once: the page's idle catalog read pays it | | |

In process, "ruler v1" (746 places in 44 tracks) takes 20-40 ms; a typical phrase ("search palette", "S2.11", "pause")
5-17 ms. Common two-letter prefixes are slower (≈ 100-150 ms for "ru", "the"): the page asks for full text from two
characters, as Claude's palette does, and the quick switch answers from the first. The box frames were blocked for
the timed run (the machine was short of memory that hour, and a box's dashboard runs in a renderer of its own, on
another origin, so it does not share the palette's main thread); every other check ran with them.

## 8. Parity (PEP 0020)

The palette writes nothing, so it has no verb to pair. Its data-act (`search`, the sidebar row) only opens it. An agent has
the same reach without the page: `GET /search` from any shell (`curl`), or `grep` in the boxes, which is what the page
does. A `vt search` verb is a small follow-up if an agent should not need vt serve running.

## 9. Landing beside the other lanes of 2026-11-25

`vt/speed-frames` rewrites boxes.js's frame code (one frame per box, kept: `go(f, t, path, version, keep)`). `X.openAt`
sits right beside `go()` on purpose, so the merge conflicts there instead of breaking quietly; resolved, it is:

```js
X.openAt = (id, page, frame) => {
  const t = byId.get(id);
  if (!t) return false;
  VT.go(VT.boxPage.hashOf(id, page || ''));
  const f = frames.get(t.id) || make(t);
  go(f, t, wanted(t, { page }), null, frame ? { search: '', hash: frame } : null);
  f.v = String(t.site_version || '');
  f.used = ++clock;
  return true;
};
```

`box-frame.html`'s key relay is 7 lines inside its `load` listener, next to its hashchange listener (speed-frames adds a
ready message in the same file). `serve.py`'s two lines sit after the `/box/` route (speed-prebuild edits the same
handler); `core/search.py` reads only `boxes.read`, `boxes.full_path` and `boxes._title`.

## 10. Checks

`tests/test_search.py`: which files a box has (git's list, the walk, the exclusions), a file as sections, which page
shows a file, PhraseScan (every place once per line, the open track first, the contract's repeated ids and `k`, a long
line cut with its "…"), a backend from `VT_SEARCH_BACKEND` and one that does not load, a changed file found after the next
look, searching writing nothing, the two routes (grouping, the ETag, a bad `k`, a share's 404), MiniSearch vendored as
pinned and loaded before the palette; and in a browser over three fixture boxes (a linked one with a dashboard, a files
one, one with only a README): the three keys open the palette with its input focused and Escape closes it, the Search
row's "Ctrl+K" ends ≤ 32 px from its right end below New track and above the tracks and a click opens it, "ruler v1"
lists the open track's places first and a hit names `README.md:5`, Enter on a README line of the box with no site opens
its landing with the line on screen, Enter on a spec line of the linked box opens `#node=spec:S1.1`, and Ctrl+K pressed
inside a box's frame opens the palette. The Vibe Tracks Agent's ruler v3 group `search.mjs` (S2.11) checks the same
from outside: 7 of 7 against this branch at 9c15718 (`ruler/stage.py run --seed 1 --only S2.11`, its own fixture of
boxes, real keys and pointer).
