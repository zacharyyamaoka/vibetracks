---
type: decision
id: "0027"
title: "Claude's menus over the boxes: the ··· menu, Pause / Resume, the view menu"
package: vibetracks
status: accepted
date: 2026-11-25
tags: [decision]
---

# 0027 — Claude's menus over the boxes: the ··· menu, Pause / Resume, the view menu

- **Status:** accepted 2026-11-25, on `vt/menus` (lane C of the Vibe Tracks Agent, scored by `~/vibetracks_agent`'s
  ruler v2: S2.3, S2.6, S2.7, S2.10).
- **Source:** Zach's Daily Note, Nov 24 2026, "# Vibe tracks" (two screenshots of Claude Desktop's menus, frozen in
  `vibetracks_agent/site/assets/claude-row-menu.png` and `claude-view-menu.png`): *"of course on each track we can also
  support like this 3 dot menu as well"*, *"so one goruping is for example all of them flat shorted by recent / One could
  be to group it by like the parents, etc..."*; and Nov 25, relayed from the Agent Activity Agent's chat
  (`vibetracks_agent/feedback/2026-11-25-pause-a-track.md`, its PEP 0002): *"I should be able to like pause a track. I
  think in the 3 button menu You can give like a pause/resume, archive, delete, So if I want a track to not improve for
  some reason I can pause it."*
- **Builds on:** 0024 (the tree file, `act/tree`, one `core.boxes.apply`), 0020 (parity), 0011 §2.5 (`by`, stamped by
  vt, never the caller).
- **Changes:** the box rows' ··· and right-click menu, the tracks list's view button, and one new entry key in
  `<vt home>/tree.json`: a track's append-only `status` list. Nothing else in the file, and nothing in a box.

## 1. Criteria

| # | Criterion | Weight |
|---|---|---|
| C1 | Claude's menus, item for item: labels, order, letters, separators (*"Its nice not having to relearn new UIs"*) | 35 |
| C2 | Who paused a track is recorded where the Agent Activity Agent already reads, in PEP 0002's shape, signed by vt | 25 |
| C3 | Nothing writes a box (S1.2); each write is one `core.boxes.apply` op with its CLI verb (parity) | 20 |
| C4 | Today's sidebar is the default: nothing moves until he picks another grouping | 10 |
| C5 | Small: the missing seam only, on PEP 0024's file and verbs | 10 |

| Where a pause lives | C1 | C2 | C3 | C4 | C5 | Total |
|---|---|---|---|---|---|---|
| **A. An append-only `status` list on the track's tree entry** | 5 | 5 | 5 | 5 | 5 | **100** |
| B. A `paused: true` flag beside `archived` | 5 | 1 | 5 | 5 | 5 | 80 |
| C. A record in the bundle's event log (`vt-record/1`) | 5 | 3 | 3 | 5 | 2 | 72 |

B says *that* it is paused but not *who* paused it, which is the one thing the Agent Activity Agent needs (a person's
pause closes a track; an agent's does not). C puts a per-machine tree fact into the synced log and makes a pause wait a
state pass to show.

| Where the view choice lives | C1 | C2 | C3 | C4 | C5 | Total |
|---|---|---|---|---|---|---|
| **A. This viewer's page state (`VT.S`, localStorage), like the folds** | 5 | – | 5 | 5 | 5 | **100** |
| B. The tree file (`"view": {…}`) with a `vt tree view` verb | 5 | – | 4 | 5 | 2 | 82 |

A grouping changes how one viewer draws the list, not the tree: Claude keeps it per app, and `core/parity.py`'s
`VIEW_PREFERENCES` already says a view preference writes no data and has no verb (the boxes' own are listed in
`BOX_VIEW_PREFERENCES`).

## 2. The ··· menu (and the right-click menu, the same one)

Claude's items in Claude's order, Claude's letters, Claude's separators, no icons, Delete in red:

| Group | Item | Letter | What it does |
|---|---|---|---|
| 1 | **Open in ›** | | Browser tab (the box's own site, on the other loopback name, PEP 0024 §5); VS Code / Cursor (`vscode://file/<folder>`, `cursor://file/<folder>`, listed only when vt serve finds the editor on this machine); GitHub (only when the box's `origin` remote is on github.com) |
| 2 | **Pin / Unpin** | P | `vt tree pin` / `unpin` |
| | **Mark as unread / Mark as read** | U | this viewer's "new since you looked" (Claude's blue dot): unread until the track is opened or marked read |
| | **Edit aliases** | | `vt tree aliases` (search names, one per line) |
| | **Fork** | F | New track's own dialog (PEP 0026) with this box as its source: `vt new "<name>" --from <id> [--parent <its parent>]`, its Create the same `act/tree new` (one path, the CLI's) |
| 3 | **Move up / Move down** | | `vt tree move --before` / `--after` (Move up absent on the first sibling, Move down on the last; both only in the manual tree, Group by Parent + Sort by Manual, where the order is the one shown) |
| | **Move to section ›** | | `vt tree section` |
| 4 | **Pause / Resume** | Z | `vt pause` / `vt resume` (§3): Pause on an active track, Resume on a paused one |
| | **Archive / Unarchive** | A | `vt tree archive` / `unarchive` |
| | **Delete** | D | `vt tree remove`, after its confirmation (the box's folder is never touched) |

A letter runs its item while the menu is open. `Z` because P is Pin's and Z is free (vibetracks_agent PEP 0002).

## 3. Pause / Resume

- **The record** (vibetracks_agent PEP 0002, "The record"; the Agent Activity Agent reads it from this file): the track's
  tree entry keeps an append-only `status` list; the latest record wins and no list (or an empty one) is active.

  ```json
  {"id": "heron_belt_agent", "path": "~/heron_belt_agent",
   "status": [{"at": "2026-11-25T08:10:00Z", "status": "paused", "by": {"person": "zach@…", "via": "page"}},
              {"at": "2026-11-25T09:00:00Z", "status": "active", "by": {"person": "zach@…", "agent": "claude-code",
               "sid": "claude-code:…", "via": "cli"}, "why": "back on"}]}
  ```

  `by` is vt's stamp, never the caller's: the page's `act/tree` takes no `by` (an unknown field is refused) and vt serve
  stamps the person with `via: page` (`views/act.py` `stamp`, the session variables cleared at start, as every page
  record); `vt pause` stamps with `core/records.py` `stamp(config, agent_session(), "cli")`, so a verb run inside an
  agent's session is that agent's record. `why` is written only from `--why` (or act/tree's `why`), byte for byte.
- **Ops:** `pause` and `resume` in `core.boxes.apply`, behind `vt pause <track> [--why "<text>"] [--json]`,
  `vt resume <track> [--why …]` and `POST act/tree {op: pause | resume, id[, why]}`. A pause of a paused track (or a
  resume of an active one) changes nothing and says so: the record is a change of state, and a second pause by an agent
  would otherwise bury a person's.
- **The look:** a paused row shows a pause glyph (two bars, an SVG titled Paused) in its status dot's slot and its title
  in the muted ink (`--ink-3`); Resume puts the state dot and the title back. The row's hover says who paused it and
  when. The box's own state is unchanged (the dot comes back as it was).
- `GET /tree.json` adds per track `paused` (the latest record when it reads `paused`, else null); a hand-edited `status`
  that is not a list of records is drawn as active and named in `problems`, never rewritten.

## 4. The view menu

The tracks list header's view button (Claude's filter icon) opens: **Group by ›** (None, Parent, State) ·
**Sort by ›** (Manual, Last updated, Created, Name) · **Show ›** (Archived, Done) · separator · **New section** ·
separator · **Reset to defaults** · **View all**. Each submenu's current pick is on the right of its item, as Claude
shows it, and checked in the submenu.

- **Defaults: Parent + Manual, archived hidden, done shown**: today's tree, so nothing moves until he picks.
- **Group by Parent** is the tree (children indented under their parent, the fold chevron); **None** is every track in
  one flat list at one indent; **State** groups under the state words (Blocked, Working, Idle, Paused, Done, Unknown;
  a paused track under Paused). Pinned stays on top and the named sections below in every grouping.
- **Sort by Manual** is the tree file's order; **Last updated** newest first (`status.json`'s `updated_t`, the box's
  own word for its last activity); **Created** newest first (the first row of the box's `ledger.jsonl`, else its first
  commit); **Name** A to Z (the repository README title). In the Parent grouping a sort orders siblings.
- **New section** asks for a name and adds an empty section (`vt tree section-add`, as before). **Reset to defaults**
  puts the four picks back. **View all** opens Home, the table of every track.
- The picks are this viewer's (`VT.S.boxView`, `vt-home-ui-v1` in localStorage): they survive a reload and a vt serve
  restart, as the folds do. `core/parity.py` `BOX_VIEW_PREFERENCES` names them. A drag, Move up / Move down and
  Alt+↑ / Alt+↓ work only in the manual tree (Parent + Manual): elsewhere the rows are not in the file's order.

## 5. Parity (PEP 0020)

`TREE_WRITES` gains `("pause", "pause", "boxpause")` and `("resume", "resume", "boxresume")`; the third half is the
`status` list in the file, which a person may append to by hand. Mark as unread / read, Open in, the view menu's picks
and Fork are page-only (`TREE_PAGE_ONLY`): the first three write nothing, and Fork opens New track's dialog, whose
Create is PEP 0026's `new` (`boxnew`).

## 6. Out of scope

Headless Tree under the drag (S2.8, PEP 0030), the roll-ups (PEP 0025), `vt new` itself (PEP 0026). Vibe Tracks stores `why` and
never reads it to decide anything; what a pause *means* for an agent is the Agent Activity Agent's.
