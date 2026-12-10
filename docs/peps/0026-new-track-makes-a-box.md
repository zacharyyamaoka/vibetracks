---
type: decision
id: "0026"
title: "New track makes a box: `vt new \"<title>\"` runs blackbox_agent's `blackbox new`, and the dialog runs `vt new`"
package: vibetracks
status: accepted
date: 2026-11-25
tags: [decision]
---

# 0026 — New track makes a box: `vt new "<title>"` runs blackbox_agent's `blackbox new`, and the dialog runs `vt new`

- **Status:** accepted 2026-11-25, on `vt/new-track` (lane F of the Vibe Tracks Agent, scored by `~/vibetracks_agent`'s
  ruler v1: S4.1, S4.2, S4.3, S4.4).
- **Source:** Zach's Daily Note, Nov 24 2026, "# Vibe tracks", frozen in `vibetracks_agent/OBJECTIVES.md` §4: "right now to
  make a new track is basically to it would duplciate the blackbox agent repo. / so I think with the vibetracks cli there
  should be like vibetracks new or something that does that.."; "Ok love this cool how it makes the CLI command that you
  copy and run..."; "wella ctually that should be an option wether you want to publish it yet or not we should support
  local only tracks." And PROJECT - Vibe Tracks, Oct 30: "I 100% should have the option to just run it from within the
  GUI", "it took a bit of time, to long for it to show up".
- **Builds on:** 0024 (boxes are the tracks; the tree file; `vt add`; act/tree), 0020 (Principle #1, parity), 0011 §7
  (the note form `vt new <space> <id> --title`, which stays).
- **Changes:** what `vt new` makes when it is not given `--title`, and what the New track dialog does where the tree
  lists boxes. Nothing about notes, spaces, the tree file's format or a box that already exists changes.

## 1. Criteria

| # | Criterion | Weight |
|---|---|---|
| C1 | A new box is exactly blackbox_agent's starter box (the stock part), never a second template kept here | 30 |
| C2 | Works offline and in the acceptance stage (no network, no `blackbox` on PATH, `/usr/bin/python3`) | 25 |
| C3 | Nothing leaves the machine unless asked; a publish is private unless asked; signed out makes nothing | 20 |
| C4 | The page and the shell do the same thing, and the dialog shows the very command (Principle #1) | 15 |
| C5 | Follows blackbox_agent releases without a Vibe Tracks change | 10 |

## 2. Where the starter box comes from

| Option | C1 | C2 | C3 | C4 | C5 | Total |
|---|---|---|---|---|---|---|
| A. `uvx --from git+https://github.com/zacharyyamaoka/blackbox_agent@v0 blackbox new` | 5 | 0 | 5 | 5 | 5 | 75 |
| B. Copy `~/blackbox_agent/template/` and write the format's files here | 1 | 3 | 5 | 5 | 2 | 59 |
| **C. `blackbox new` itself, vendored and pinned (VENDOR.json); an installed `blackbox` when it is newer** | 5 | 5 | 5 | 5 | 4 | **97** |

A needs the network on its first run, and the stage has none (`unshare -rn`), nor `uvx` on its PATH. B is a second
template: `~/blackbox_agent/template/` at the frozen ref holds only the README's live-page line, its test, the site bar
and the Pages workflow, so the rest of the box (OBJECTIVES, AGENTS, the ledger, ideas, status.json …) would be written
from this repo, and drift from blackbox_agent's own `blackbox new` (blackbox_agent 0.1.x, `package/src/blackbox_agent/box.py`).

C is `blackbox new` unchanged: `tools/vendor_blackbox.py --ref <commit>` copies, from a `git archive` of
`~/blackbox_agent`, the modules `blackbox new` imports (`cli`, `box`, `site`, `lint`, `__init__`, `__main__`), its
`scaffold/` and the three `template/` files it fills, into `vibetracks/vendor/blackbox_agent/`, with `VENDOR.json` (the
commit, the version, a sha256 per file). Pinned now: **blackbox-agent 0.1.7 @ c02f44e**, byte-identical to the released
package `uvx --from git+…@v0` installs (checked file by file). The fold, the dashboard and the skill are not copied:
`blackbox new` never reads them. `vt new` runs it as `python3 -I -B -c "…from blackbox_agent.cli import main…" new
<folder> --name <title> [--owner <login>]`: isolated (no user site, no PYTHONPATH, so nothing shadows the copy) and
writing no bytecode into the package. **An installed `blackbox` is used instead when its `--version` is newer than the
copy's** (Zach's rule: the newest at use time), so a blackbox_agent release reaches `vt new` before anyone re-vendors.
`tests/test_boxes_new.py` holds the copy to VENDOR.json and the box `vt new` makes to the one `blackbox new` makes, file
for file and byte for byte.

## 3. `vt new "<title>" [--parent <track>] [--dir <folder>] [--from <track>] [--publish [--public]] [--json]`

- **The box:** `blackbox new` into `--dir`, else `~/<title as a folder name>` (lower case, ASCII letters and digits, `_`
  between words: "Whimbrel Camera Agent" → `~/whimbrel_camera_agent`, the way Zach's boxes are named). It writes the
  stock files (README with the title as its first heading and the live-page line, OBJECTIVES, AGENTS, PROGRESS, an empty
  ledger.jsonl, ideas, REFERENCES, status.json, specs/, feedback/, solutions/, site/nav.json, the Pages workflow and the
  README's test), `git init -b main` and one first commit. Then the box is listed under `--parent` as `vt add` lists one
  (its id is the folder's name), last among its parent's children.
- **`--from <track>`** (a track id, or a box's folder): copies the files the source's git tracks (every file when it is no
  repo; never untracked or ignored files, never `.git`), sets the copy's README first heading to the new title, and makes
  one first commit, so none of the source's history comes along. With no `--parent` the fork sits right after its
  source, under the same parent. The source is not touched.
- **Refusals make nothing:** an empty or multi-line title, an unknown parent or source, a folder that exists and is not
  empty (say `--dir`), `--public` without `--publish`, `gh` missing or signed out. Every one is checked before anything
  is written; a box that fails half-way (`blackbox new` or `git commit` failing) is removed again. Exit 2 for a refusal,
  1 for a failure.
- **The note form stays:** any `--title` (or `--goal`, `--done-when`, `--target`, `--priority`, `--body`) is
  `vt new <space> <id> --title …` (PEP 0011), exactly as before; `vt new --help` names both.
- WHY a fresh machine works: as `vt add`, `vt new` runs `vt init --no-scan` first when this machine was never set up.

## 4. Publishing (`--publish`, `--public`)

Without `--publish`, `gh` is never run and nothing leaves the machine. With it, `vt new` asks `gh auth status` **before
anything is made**; signed out (or no `gh` on PATH), it stops, names `gh auth login`, and makes nothing. Signed in, it
reads the login (`gh api user`) for the README's live-page line (`--owner`), makes the box, then runs
`gh repo create <folder name> --private --source <folder> --push` once: **private unless `--public`** (OBJECTIVES §10.6:
a first public push is the one step nothing undoes). If the repo cannot be made, the box is kept and listed, and the
message says so and gives the exact `gh repo create` to run (exit 1). Publishing a local track later, from its ···
menu, is not in this PEP.

## 5. The page: the New track dialog where the tree lists boxes

`New track` opens a dialog with **Name**, **Under** (the parent, in the tree's order), **Folder** (optional; its
placeholder is the folder the name makes), **Publish to GitHub** (off each time the dialog opens) and, once that is on,
**Make it public**. Under them, the exact `vt new …` the fields make, kept current as one types (`--parent <id>`,
`--dir`, `--publish`, `--public`, in that order), a line saying what will be made where, **Copy command**, and
**Create**. Create (or Enter in Name) is `POST act/tree {op: "new", title, parent?, dir?, publish?, public?}`, the same
`core.boxes.make` as `vt new`, so the box it makes is the box the command makes. The new track then opens (it is the
selected row) and its parent unfolds. A refusal is a toast and the dialog stays.

Where the tree lists no box yet, the sidebar is the tree of notes (PEP 0024 §6) and New track keeps writing the note's
command, unchanged; `vt new` from a shell makes the first box.

**A new box shows under its parent at once, wherever it was made:** the page reads `tree.json` every second (PEP 0024);
a track that was not in the tree before unfolds its folded ancestors, so a box made by a shell or an agent is on screen
within about a second. A read that never answers is given up after 4 s, so one stalled request can never stop the
sidebar from reading the tree again, and a write's own result is a read that starts after the write.

## 6. Parity (PEP 0020)

`core/parity.py` TREE_WRITES gains `("new", "new", "boxnew")`: act/tree `new`, `vt new`, the dialog's Create.
`core.boxes.OPS` holds `new` (in the tree it is an `add` of the box just made), so `tests/test_parity.py` checks the
three halves both ways. The dialog writes every flag but `--from`; act/tree `new` takes `from` too, and its page control
is the ··· menu's Fork (S2.3), which is not drawn yet: until it is, a fork is the shell's.

## 7. Out of scope

Publishing a local track later (its ··· menu, Open in › GitHub); a Fork item in the ··· menu (S2.3's lane); a box's own
`status.json` `member` on a fork (it keeps the source's until the box's agents write it; the sidebar reads the README's
title); naming a box on GitHub other than its folder.
