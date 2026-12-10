---
type: decision
id: "0034"
title: "The release register: one note per release"
package: vibetracks
status: accepted
date: 2026-12-10
tags: [decision]
---

# 0034 — The release register: one note per release

- **Status:** accepted 2026-12-10, on `main`.
- **Source:** Zach, Daily Note Dec 10 2026: "Add release register to vibe tracks — Do it 1 note per release, so we can view in obsidian
  base as backdoor." His process (`MOC - Freezing and Stable Subassemblies (Thinking Trace)`, "Process ratchet v1"): a sub-assembly is
  stable only when it has a release; raising the bar is a new version, never an edit of a passed release; before going down a layer,
  re-run its test.
- **Builds on:** 0023 (feedback is a folder of notes: the pattern copied, made smaller), 0021 (a page's views are a `.base` file),
  0020 (parity).

## Criteria

| # | Criterion | Weight |
|---|---|---|
| C1 | One release is one note he can open, link and query in Obsidian (the `.base` is the back door) | 35 |
| C2 | A passed release can't be overwritten by vt: a new bar is a new version | 25 |
| C3 | The gate, the evidence and the re-run command are there for every release, so "re-run its test" is one copy | 20 |
| C4 | Small: no new subsystem, no second truth | 20 |

| Option | C1 | C2 | C3 | C4 | Total |
|---|---|---|---|---|---|
| **A. A folder of notes, read like feedback; one verb, `add`** | 5 | 5 | 5 | 5 | **100** |
| B. Records (vt-record/1) with a note face | 3 | 5 | 5 | 2 | 75 |
| C. A table in one note (what the MOC had) | 2 | 1 | 4 | 5 | 59 |

B is PEP 0023's option B again: two truths to keep in step. C is what the register outgrew: one table row is not a page he can link, and
an edit of a cell is an edit of a passed release.

## Decisions

- **The format is the two notes that existed** (`vibetracks/releases/` in the vault, Dec 10): `id`, `subassembly`, `version`,
  `released` (ISO date), `gate`, `result`, `evidence`, `config`, `rerun`, `next`, `tracks`, `filed_by`; free Markdown below.
  File name `<subassembly> <version>.md`, with the characters a Windows path cannot hold in their fullwidth forms (as feedback's).
  `core/release_notes.py` reads it; nothing in it was changed to suit vt.
- **Which folder:** `[releases] folder` in `config.toml` (Zach's: `/home/bam/zach_brain/vibetracks/releases`); with none, each space's
  own `releases/`, as feedback. Both are read; a new note lands in the configured one, else the home space's.
- **Required to file:** sub-assembly, version, gate, evidence, re-run. WHY those five: a release is the bar it passed, the proof, and how
  to pass it again. Result, config and next are optional; `released` defaults to today.
- **One write, `add`, and it refuses.** `vt release add` and `act/release` (the Releases page's Add release) are one function. A
  sub-assembly and version that already has a note, in any folder read, case and spacing and a leading `v` aside, is refused, and the
  refusal names the version after the newest one out ("`--version v0.3`"). The note is written to a temp file and hard-linked into its
  name, so two writers can never both win and Obsidian never sees half a note. **No edit or withdraw verb**, on purpose: the rule is the
  verb's absence. A person can still edit a note in Obsidian; the file is theirs (PEP 0020's third half).
- **Computed values are never written to a note.** `latest` (the newest release of its sub-assembly, by date then version number) is
  the bundle's, `state.json`'s `releases.items[]`, absent when there is none so such a bundle stays byte for byte what it was.
- **Cost:** a release note is parsed once per change (`filecache`, as feedback); the folder holds tens of notes, not hundreds, so a
  pass reads it whole. `act/release` rewrites the served bundle's `releases` block at once (`patch_bundle`) instead of waiting for a
  pass; a hand edit in Obsidian reaches the page with the next pass, which the watcher wakes (the folder is a local root).
- **The sidebar.** Zach, 2026-12-10: Releases is its own row in the sidebar's top nav, directly under Home (Home, Releases, Review,
  Feedback, New track, Search), with its own icon (a tag) and a count on the right, as Feedback has: the number of releases, with how
  many are the latest of their sub-assembly one hover away. It opens `#/releases`.
- **The page.** `#/releases`, also Home's third tab beside Feedback: one data-ui `<data-views>` over the rows, views in
  `<space>/views/releases.base` (Register newest first with Latest; Latest only; By sub-assembly), a drag rewrites it (`act/base`). A row
  opens its note **read-only** in the side panel in Zach's viewer, with Open in Obsidian; its foot says whether it is the latest. A
  track a release names (`tracks`) gets a Releases tab, the same sheet filtered; no other track gains an empty tab.
- **Parity** (`core/parity.py` `RELEASE_*`, `tests/test_release_notes.py`): `add` ⇄ `act/release` ⇄ `reladd`, every body key with its
  flag, `list` a read, `relopen`/`relcancel` page-only.

## Gaps

| id | gap | here |
|---|---|---|
| R-1 | The rule binds vt's writes only: an edit in Obsidian changes a passed release, and nothing flags it | Obsidian's file history and the vault's git have it; a `.captured/` trail like feedback's is the next step if it matters |
| R-2 | `vt release rerun` does not exist: `rerun` is the words to run, not a command vt runs | the gate's own runner stays the owner; a verb would need a sandbox and a result format first |
| R-3 | A share's export carries no release: `core/export.py` builds its `state.json` by allowlist | the owner's page only, until a share asks for it |
| R-4 | A track's tab filters by track id; a note that names a track by title shows on no track | `vt release add --tracks` takes ids |
