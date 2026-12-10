---
type: decision
id: "0032"
title: "Vibe Tracks finds the boxes on this machine by itself; a box taken out stays out"
package: vibetracks
status: accepted
date: 2026-11-25
tags: [decision]
---

# 0032 — Vibe Tracks finds the boxes on this machine by itself; a box taken out stays out

- **Status:** accepted 2026-11-25, on `vt/box-discovery` (lane D). Numbered 0032: 0031 is `vt/search`'s search palette,
  open beside this lane.
- **Source:** Zach, 2026-11-25: "Ok I don't see the SPPM Agent in vibe tracks either right now though... So one thing is
  making the blackbox agents another is adding them to vibe tracks. and having the folders locally." The cause, found the
  same day: all 26 boxes then on the machine were made with `blackbox new`, which knows nothing of Vibe Tracks (by design,
  PEP 0024 C1); listing one was a separate `vt add` each builder had to remember, and `sppm_agent` and
  `gpu_activity_agent` were missed. Vibe Tracks owns the tree, so Vibe Tracks looks.
- **Builds on:** 0024 (the tree file, `vt add`, `vt tree remove`, the five files that make a box), 0026 (`blackbox new`
  vendored), 0028 §9-§10 (the box watch's thread and the prebuild queue), 0020 (parity).
- **Changes:** `vt serve` lists boxes that appear on the machine; `vt tree discover`; act/tree `discover`; a line on Home;
  tree.json's optional `removed`; a new file `<vt home>/discovery.json`. A box, `blackbox new` and every other verb are
  unchanged.

## 1. Criteria

| # | Criterion | Weight |
|---|---|---|
| C1 | A box made outside Vibe Tracks (`blackbox new`, a clone) is in the sidebar without anyone remembering a step | 30 |
| C2 | A person's choice holds: a box taken out stays out; a box placed under a parent keeps it; nothing is listed over a choice not yet made | 25 |
| C3 | A box holds nothing for Vibe Tracks and `blackbox new` stays ignorant of it (PEP 0024 C1) | 20 |
| C4 | Cheap and quiet: stat-level work off the request path, no process per folder, never a write from a lane | 15 |
| C5 | Parity: a CLI verb, a page control, and the file (PEP 0020) | 10 |

| Option | C1 | C2 | C3 | C4 | C5 | Total |
|---|---|---|---|---|---|---|
| **A. vt serve looks under the roots every 30 s and lists what appeared since its first look; what was already there is offered on Home** | 5 | 5 | 5 | 5 | 5 | **100** |
| B. The same, listing everything unlisted at every look, the first included | 5 | 1 | 5 | 5 | 5 | 80 |
| C. `blackbox new` runs `vt add` (a hook in blackbox_agent) | 3 | 5 | 0 | 5 | 4 | 66 |
| D. A registry boxes write themselves into (`~/.boxes`) | 3 | 5 | 1 | 5 | 4 | 63 |
| E. An inotify/fanotify watch on HOME | 5 | 5 | 5 | 3 | 5 | 92 |

B is the plain reading of the ask, and it breaks C2 on day one: the vibetracks_agent ruler's stage puts boxes in HOME,
unlisted, and hands them over with `vt add <box> --parent <p>` while `vt serve` runs (S1.5; the fold and speed groups'
package boxes). A look that lists them at the top level first turns that `vt add` into "listed already (under the top
level)", and the parent is lost. The same holds for any box someone left out on purpose before this PEP. C needs every
box maker to know Vibe Tracks (PEP 0024 retired exactly that) and misses clones and older starters. D is C with a file.
E is exact but platform-specific, and needs a watch per folder for no gain: a look is one stat per folder, ~2-5 ms.

## 2. What discovery finds (`core/boxes.py` `discover`)

Every folder a **root** names that holds the five files every box has (`missing(folder) == []`, PEP 0024 §3), except:

- one the tree lists (by its own path or the folder it resolves to) or a person removed (§5);
- a **git worktree** (its `.git` is a file: the box it checks out is listed, or found, where it lives), and anything under
  a track workflow's worktrees (`*-worktrees`, `.claude/worktrees`);
- one **inside another box** (`blackbox_agent_agent/outputs/boxes/*`), one inside `<vt home>` (its build cache), and one
  under a cache or package tree (`node_modules`, `__pycache__`, `site-packages`, `.cache`, `.venv`, `.git` …).

**Roots** are globs of folders: `<vt home>/config.toml`'s `[boxes] roots`, default `["~/*"]` (every folder directly in
HOME, where Zach's boxes live as `~/<name>_agent`). `roots = []` turns discovery off; a value that is not a list of text
reads as the default. A relative root (`work/*`) is under HOME, as `~/work/*` is: never the working directory, which vt
serve leaves once its config is read (27ce5bc), so it says nothing about where a box is. A `*` never matches a dotted name unless the pattern starts with a dot (glob's rule).

**Cost:** one `scandir` per root (a folder's type comes from the listing, no stat), then one stat per folder that is no
box, the rarest file first (`OBJECTIVES.md`); the other checks run only for the few that are. No process, no git.
Measured on Zach's machine 2026-11-25: 303 folders in HOME, 4.7 ms warm (63 ms the first time, cold); a 50-folder home in
the test is a few ms against a 50 ms bar.

A found box is listed **at the top level**, its id its folder's name (`-2` when taken), as `vt add` lists one. WHY never
under a parent: the blackbox_agent format has no field that names one (checked on Zach's boxes: the README says what the
box is, never where it sits), and Vibe Tracks owns the hierarchy (PEP 0024), so it does not guess one.

## 3. The verbs

| CLI | act/tree body | Page control |
|---|---|---|
| `vt tree discover [--json]` | (`GET /tree.json`'s `found`) | Home's line: "N boxes found on this machine, not in the tree" |
| `vt tree discover --add [--json]` | `{op: discover}` | that line's **Add all** |

`act/tree discover` takes no other field: vt serve looks itself, with this machine's roots, so a page never chooses which
folders are read. Its answer is `{added: [ids], said, found}`. `core/parity.py` `TREE_WRITES` has the row
(`discover`, `tree discover`, `boxdiscover`); the third half is the file (a person lists a box with an entry, and keeps
one out with its folder in `removed`). Like `vt add`, `--add` sets the machine up first on its first write.

## 4. vt serve's own look

- **Who looks:** the launch that serves the owner bundle (`<vt home>/bundle`). When it ticks (Stable, Preview), it lists
  what it finds (below); when it does not (a lane's `--no-tick`), it only draws it as `found` (a lane writes nothing of
  Zach's); a launch over any other bundle (a test's, a share's) never looks.
- **When:** at start, then every `DISCOVER_EVERY_S` = 30 s, on the box watch's own thread (`views/boxwatch.py`
  `TreeView`, PEP 0028 §10), not a loop of its own: the thread that owns the tree's view also owns its writes. A box it
  lists is in the next view, so its build joins the prebuild queue (PEP 0028 §9) like any other.
- **What it lists: what appeared since its first look on this machine.** The first look writes
  `<vt home>/discovery.json` and lists nothing:

  ```json
  {"schema": "vt-discovery/1", "since": "2026-11-25T21:30:00Z", "offered": ["~/old_agent"]}
  ```

  `offered` is what was already there, unlisted, at that first look. A later look lists every box found that is not
  offered; an offered box stays on Home's line until a person adds it (Add all, `vt add`), and leaves the record once it
  is listed, removed or gone (a box made again at that path later is new). The file is written only when it changes. A
  record that is absent or unreadable is a new first look: the boxes found are offered, never lost.
- **Measured live** (`tests/browser/box_discovery.mjs`, a ticking vt serve on a throwaway machine, headless Chromium):
  the box already there is on Home's line and not in the sidebar; a box made with `blackbox new` while vt serve ran was a
  sidebar row 29.9 s later, at the top level, with no `vt add`; Add all listed the offered one and the line went.

On Zach's machine today the first look offers nothing: every one of his 49 boxes is listed (a read-only dry run of
`discover()` against `/home/bam`, 2026-11-25, found 0; against an empty tree it finds all 49).

## 5. Removed stays removed: tree.json `removed`

`vt tree remove <track>` (and the page's Delete) appends the entry's `path`, as it was written, to a top-level `removed`
list. Discovery never lists a folder on it; `vt add` (or `vt new`) of that folder takes it off, and an emptied list leaves
the file. A `removed` that is not a list (a hand edit) is never written over: a remove is refused (409) until it is fixed.

```json
{"schema": "vt-tree/1", "pinned": [], "sections": [], "tracks": [...], "removed": ["~/old_scratch_agent"]}
```

**Backward compatible, still `vt-tree/1`:** the key is optional and absent until the first remove, so a tree with none
reads and writes byte for byte as before; `schemas/vt-tree-1.schema.json` names it. A reader from before this PEP
(`boxes.read` keeps only `schema`, `pinned`, `sections`, `tracks`) ignores it. **One gap while versions mix:** such a
reader also *writes* without it, so until Stable is promoted past this commit, a tree write from Stable (a drag, a pin, a
rename on 4394) drops `removed`, and Preview's next look lists a removed box again, at the top level. Promote Stable soon
after this lands; a box that comes back that way is one Delete away.

## 6. Out of scope

Guessing a parent (§2); roots beyond HOME by default (a `[boxes] roots` line adds any); a file watch instead of the 30 s
look (option E); a Remove on Home's line for one offered box (Delete after Add all does it, and `vt tree remove`).
