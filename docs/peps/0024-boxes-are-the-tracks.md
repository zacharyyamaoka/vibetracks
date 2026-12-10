---
type: decision
id: "0024"
title: "Boxes are the tracks; the tree is Vibe Tracks' own file"
package: vibetracks
status: accepted
date: 2026-11-25
tags: [decision]
---

# 0024 — Boxes are the tracks; the tree is Vibe Tracks' own file

- **Status:** accepted 2026-11-25, on `vt/boxes-as-tracks` (lane A of the Vibe Tracks Agent, scored by
  `~/vibetracks_agent`'s ruler v1: S1.1, S1.2, S1.3, S1.5).
- **Source:** Zach's Daily Note, Nov 24 2026, "# Vibe tracks", frozen in `vibetracks_agent/OBJECTIVES.md` §1:
  "All vieb tracks now is though is just a side bar"; "on my computer I basically like download the blackbox agent repos /
  And when you click each page that is eaxactly what it ends up showing"; "None of the agents should have a vibetracks.toml
  / each agent is compeltely indpdent and self contained"; "Its vibe tracks that basically like defines that parent child
  relationship."
- **Builds on:** 0011 §14 (one concept, a track), 0017 (a hand edit shows within a tick), 0019 (black-box design: a box
  is the unit of work), 0020 (Principle #1, parity).
- **Changes:** what the sidebar lists. Until now a track was a note in a space (`tracks/<id>.md`, `vibe-parent:`); from
  here a track the sidebar lists is a **box**, and where it sits is written in Vibe Tracks' own file. Nothing about notes,
  spaces, records or the bundle changes.

## 1. Criteria

| # | Criterion | Weight |
|---|---|---|
| C1 | A box holds nothing for Vibe Tracks, and no verb ever writes one (S1.2) | 30 |
| C2 | The tree is one plain file a person can read and edit, and a hand edit shows at once (S1.3, parity) | 25 |
| C3 | Opening a track shows that box's own site, as the box builds it (S1.1) | 20 |
| C4 | Zach's data today (spaces, notes, records, feedback) is untouched and still reachable | 15 |
| C5 | Small: the missing seam only; the next lanes (pins and menus, view menu, roll-ups, `vt new`) build on it | 10 |

| Where the tree lives | C1 | C2 | C3 | C4 | C5 | Total |
|---|---|---|---|---|---|---|
| **A. One JSON file per machine, `<vt home>/tree.json`** | 5 | 5 | 5 | 5 | 5 | **100** |
| B. A note per box in a space (`tracks/<id>.md` naming the folder) | 5 | 3 | 5 | 4 | 3 | 82 |
| C. A file in each box (`vibetracks.toml`) | 0 | 4 | 5 | 5 | 4 | 66 |

C is what Zach proposed and withdrew the same evening. B keeps a track's place in a synced space, so two machines with
different folders fight over one note, and a hand edit waits for a state pass (seconds to a minute) before the sidebar
moves. A is read on every request, so an edit shows within a second, and the tree is per machine (OBJECTIVES §10.2: a box
travels by its own git remote).

## 2. The tree file: `<vt home>/tree.json` (`vt-tree/1`)

`<vt home>` is `$VT_HOME`, else `~/.vibetracks` (this machine only, never synced). JSON, written as
`json.dumps(tree, indent=2) + "\n"` through a temporary file and a rename, so a reader never sees half a file. Schema:
`schemas/vt-tree-1.schema.json`.

```json
{
  "schema": "vt-tree/1",
  "pinned": ["petrel_planner_agent"],
  "sections": ["Robots"],
  "tracks": [
    {"id": "heron_belt_agent", "path": "~/heron_belt_agent"},
    {"id": "petrel_planner_agent", "path": "~/petrel_planner_agent", "parent": "heron_belt_agent"},
    {"id": "siskin_motion_agent", "path": "/data/siskin_motion_agent", "parent": "heron_belt_agent",
     "section": "Robots", "aliases": ["Siskin"], "archived": true}
  ]
}
```

- **`tracks`**, in order: one entry per box. `id` is the box folder's basename (a second folder with the same name gets
  `-2`), the name every verb takes. `path` is the folder (`~/…` when under HOME). `parent` is another entry's id; siblings
  sit in the order their entries do. The track's name comes from its README's first heading. `aliases` is a list of
  additional names for search. Earlier `label` values are read as aliases. `section` names an entry of `sections`; `archived: true` hides it. A key left out is its default.
- **Open to new keys:** a reader ignores an entry key it does not know, and every verb keeps it as written, so a later
  key needs no migration. The next one planned is a track's append-only `status` list for Pause/Resume
  (`vibetracks_agent` PEP 0002: `{at, status: paused | active, by}`, latest wins, empty is active), which the Agent
  Activity Agent reads from this file.
- **`pinned`**: ids, in pin order (the first pinned sits on top). **`sections`**: the named sections, in order.
- A pin or a section is where a row is *shown*; its `parent` and place are kept, so unpinning or leaving a section puts it
  back where it was.
- **Hand edits** are read on the next request (the page asks every second). An unknown parent, a cycle, a duplicate id or
  a pin of no entry is shown as a problem and drawn as if absent; a file that does not parse keeps the last good tree on
  screen and says why. Nothing is ever rewritten to "fix" a hand edit.

## 3. `vt add <folder | git url> [--parent <track>] [--dir <folder>] [--json]`

- A folder is a box when it holds the files every box on this machine has: **README.md, OBJECTIVES.md, AGENTS.md,
  ledger.jsonl and status.json** (the blackbox_agent format; `specs/`, `feedback/` and `site/` may be empty, and git keeps
  no empty folder). A folder that is not a box is refused, exit 2, with every missing name; the tree file is not touched.
- A URL (`https://`, `ssh://`, `git@host:`, `file://`) is cloned first into `--dir`, else `~/<repo name>`; a clone that is
  not a box is removed again (it is the one folder `vt add` made) and refused the same way.
- `--parent` names a track by its id (its folder's basename). The box is appended as that parent's last child, or as the
  last top-level track. Adding a box already listed changes nothing and says so.
- WHY it may set the machine up: on a machine where `vt init` never ran, `vt add` runs it first (`vt init --no-scan`:
  this machine's id, the config, the home space), because `vt serve` and the roll-up pages need them and a fresh machine's
  first verb may well be `vt add`. It does so only after the folder passed, so a refused add writes nothing.

## 4. The other tree verbs: `vt tree …` and `POST act/tree`

One function, `core.boxes.apply(tree, op, …)`, behind both halves (parity, PEP 0020); each writes the tree file only.

| CLI | act/tree body | Page control |
|---|---|---|
| `vt tree move <track> [--parent <track> \| --top] [--before <t> \| --after <t> \| --index N]` | `{op: move, id, parent, before?, after?, index?}` | a drag in the sidebar; ··· Move up / Move down |
| `vt tree pin <track>` / `unpin` | `{op: pin \| unpin, id}` | ··· Pin / Unpin (P) |
| `vt tree aliases <track> [<alias> …]` (omit aliases to clear) | `{op: rename, id, aliases}` | ··· Edit aliases |
| `vt tree rename <track> <label>` (`""` clears it) | `{op: rename, id, label}` | Legacy single-alias form |
| `vt tree archive <track>` / `unarchive` | `{op: archive \| unarchive, id}` | ··· Archive (A) |
| `vt tree section-add <name>` / `section-remove <name>` | `{op: section-add \| section-remove, name}` | view menu New section |
| `vt tree section <track> <name>` (`""` takes it out) | `{op: section, id, name}` | ··· Move to section › |
| `vt tree remove <track>` | `{op: remove, id}` | ··· Delete (D), after its confirmation |
| `vt add <folder \| url> [--parent]` | `{op: add, source, parent?}` | the box's folder or URL in the New track dialog |
| `vt tree list [--json]` | `GET /tree.json` | the sidebar |

A move into its own subtree is refused. **Delete removes the track from Vibe Tracks only** (OBJECTIVES §10.4): the box's
folder and repo are never touched; its children take its place under its parent. `act/tree` takes the same four checks as
every write (loopback Host, the page's Origin, this launch's token, a JSON body) and the bundle's `edit` capability.

## 5. How a box's site is served

- `GET /tree.json`: the tree and, per box, what the box itself says: its README's first heading, `status.json`'s
  `status` as the state word (`working`, `idle`, `done`; `blocked` reads as Needs you), when it last changed
  (`updated_t`), whether it has `site/index.html`, and any problem (missing folder, not a box). Computed per request from
  the files' stats, so there is no cache to go stale; its `version` changes with any of them.
- `GET /box/<id>/<path>`: the box's `site/` as files (`site/index.html` for the folder itself), exactly as the box built
  it. A box with no `site/index.html` gets its README, rendered by the vendored marked + DOMPurify the page already uses
  (PEP 0006), with the box root as the base so its relative images resolve. Read-only; nothing under `.git` or a dotted
  name; no symlink out of the box; the owner's page only (a share has no boxes).
- **The address names the track:** `#/track/<id>`, the route every track already has. A box id takes the route; a note
  track keeps its page when no box has its id.
- WHY the main pane is an iframe on the *other* loopback name (`localhost` when the page is on `127.0.0.1`, and back):
  a box's site is its own code, and `vt add <url>` may bring someone else's. On another origin it cannot read the page's
  token or call `act/*` (they refuse an origin without the token), and it still loads its own modules and data as it
  would from `file://` or GitHub Pages. The iframe lives outside the page's re-rendered root, so the 10 s re-render never
  reloads it, and a box's `site/index.html` changing on disk reloads only the frame, in place (`location.replace`: no
  history entry, the sidebar keeps its scroll).

## 6. What today's note-based tracks become

Nothing is deleted or migrated. **When the tree file lists a box, the sidebar lists the boxes** (Pinned, the tree, the
named sections); the note tracks stay in the bundle, on Home, Review and Feedback, and at their `#/track/<id>` addresses.
With no tree file, or one that lists nothing, the sidebar is exactly today's tree of notes. Folding note tracks into
boxes, or retiring them, is a later PEP of Zach's.

## 7. Parity (PEP 0020)

`core/parity.py`'s `TREE_WRITES` holds each `vt tree` op with its `act/tree` op and its page control;
`tests/test_parity.py` reads it against `core/boxes.py`'s ops, the `vt tree` parser and the controls in `boxes.js`, in
both directions. The third half is the file itself (§2).

## 8. Out of scope here (the next lanes build on §2-§5)

Claude's full ··· menu (Open in, Mark as unread, Fork), the view menu's Group by / Sort by / Show / Reset / View all
(this lane's view button holds New section), Headless Tree's core under the drag (since PEP 0030; this lane's drag was a small pointer
handler over the same `act/tree move`, to be swapped, the op unchanged), Home and the roll-ups over boxes, and `vt new`
copying the starter box.
