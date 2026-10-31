# 0023 — Feedback is a folder of Markdown notes

- **Status:** accepted 2026-10-31, on `lane/vt-feedback-files`.
- **Source:** Zach, 2026-10-31 (`Sources/Daily Notes/Daily Note - Oct 31 2026.md`): "In the spirirt of kiss... Lets basically use normal markdown files.. Obsidan already supports reordering properties, changign their visibility, etc." and "just put the Vibe tracks data folder within Obsidan".
- **Supersedes:** PEP 0018 §3.2 and PEP 0020's raw file for feedback (spec items keep theirs), PEP 0020's marks on the page, the inbox. **Builds on:** 0016 (proof and work), 0017 (the push), 0021 (one dataset, one `.base`, every write through `F.store`: the swap it was built for).

## Criteria

| # | Criterion | Weight |
|---|---|---|
| C1 | One piece of feedback is one file he can open, edit and link in Obsidian | 35 |
| C2 | Nothing he already has is lost, and his words stay his | 25 |
| C3 | A save shows on the page in about a second | 15 |
| C4 | Other people's spaces, and a machine with no vault, keep working | 15 |
| C5 | Small: fewer moving parts than the CSV face | 10 |

| Option | C1 | C2 | C3 | C4 | C5 | Total |
|---|---|---|---|---|---|---|
| **A. The notes are the source of truth** | 5 | 5 | 5 | 4 | 5 | **98** |
| B. Notes as a face over the records, as the CSV was | 3 | 4 | 3 | 5 | 1 | 69 |
| C. Keep records, link to a note per row | 2 | 3 | 3 | 5 | 3 | 62 |

B keeps two truths to reconcile, the thing the vault's own sync and history make unnecessary. C's cost is the same file with none of the gain.

## Decisions

- **One flat folder, one note per row, newest first.** `[feedback] folder` in `config.toml` names it. With none, each space's own `feedback/` holds its rows, and each peer's synced copy is read too, so a shared space works with no vault. `core/feedback_notes.py` says the format.
- **Properties:** `polarity`, `added`, `from`, `filed_by`, `words`, `tracks`, `tags`, `source`; automatic `reacting_to`, `model`; `became`, `withdrawn`; a stable `id`. `added` is ISO, local, the form Obsidian's own date property writes, so a Base sorts it. **Sections:** `# Observed`, `# Desired` (`Not sure` is literal, and has a view), `# Why`.
- **Tracks are tags.** None is required; an untagged row is just a row, so the inbox track and `move` are gone. A row with several tracks shows on each; its proof and work are kept on the first that exists, or the one its `became` names.
- **Computed values are never written to a note.** Status, repeats and conflicts are the bundle's. Repeats and conflicts are a computed view over the whole registry; the `Mark it` controls and `vt feedback repeat|conflict` are gone. A `relation` record already said still folds. `became` stays a property: a person says it.
- **His words stay his.** `words: exact` refuses an agent's rewrite of Observed or Desired; an agent adds `--comment`, an `[!ai]` callout under Why.
- **Producer rows stay producer rows.** `/rate`, failures and stale issues show in the same sheet and link to their own note; nothing copies them. An edit of one is still an override record.
- **Every write is the file.** `vt feedback`, `act/feedback`, `vt feedback mine` and the panel's `act/note` write it, atomically; `act/note` carries the sha256 it read, so a save never lands on a file Obsidian changed since. A hand edit needs no step at all.
- **One sheet.** The top-level page is the whole folder, a track's tab that sheet filtered by `tracks`. Withdrawn rows stay in their own view.
- **The panel is the note**, in Zach's viewer (`vendor/like-obsidian`, the fork in `/home/bam/like_obsidian_md_viewer` built as one bundle), mounted through data-ui's `el.pageRenderer`. Wikilinks resolve against the whole vault, in Obsidian's order (`views/vault.py`).

## A pass is too slow for a save

A full `vt state` takes about 15 s on Zach's data, so a watcher of its own looks at the notes 4 times a second and patches `state.json` with the notes that moved (`feedback_notes.patch_bundle`, the same `row_fields` a pass uses); the pass it wakes computes the rest. **WHY only the notes that moved:** the patch shares a process with the pass, and each file read gives up the GIL to a thread that keeps it for 5 ms, so reading the whole folder took up to 12 s (measured); one read is 1 ms. **WHY its own watcher:** the general one stops for seconds every 10 s to re-read what the notes declare.

## Stage 0: a page must not outlive its kit

Zach's error, "does not provide an export named 'fmtClock'", read from his Preview window's own HTTP cache: `data-ui.js` loaded Oct 30 11:57 (261,770 bytes, no `fmtClock`), the vendor update landed 13:44, and at 14:56 the next day that page's first table view fetched the new `views/table.js`, which linked against the old core in its module map. No file was wrong, and no cache header could have helped: a page's module map outlives any response. **The family:** any lazy chunk after any vendor update, in a window left open. **The fix:** a kit's URL names its build (`/vendor/data-ui@<manifest>/`), so one build is one module namespace; any other version is a 410, never a chunk of the new build; the page reads `VENDOR.json` on each route change and each bundle read, and reloads once, never mid-typing. `tests/test_kit_versions.py`.

## Moving over

`vt feedback migrate --to <folder> [--dry-run]`: idempotent, words as written, attachments copied beside the folder and embedded with `![[../attachments/<name>]]`, withdrawn rows kept, `words`, `from` and `filed_by` from the record. An agent's row is `words: exact` only when its words are in the note it names, verbatim. It replaces a space's old `views/feedback.base`, keeping it as `feedback-pre-0023.base`, and names the folder in `config.toml`.

Until it runs, a machine on this code shows only producer rows: the records stay, untouched, and nothing reads them. WHY no read-through: two sources of truth for a day is how they stay two.

## Gaps

| id | gap | here |
|---|---|---|
| N-1 | With no shared folder, an edit of a peer's note lands in this machine's folder under the same id, and the two diverge | a vault has one folder; a space's `feedback/` is per machine |
| N-2 | `added` with no zone reads as this machine's time; a row's order can shift by an offset across zones | Obsidian's own form; fixtures pin UTC |
| N-3 | `model` on a migrated mined row is absent: the record names the miner's model, not the session's | new mined rows take it from the transcript when the adapter says it |
| N-4 | `from: Zach` on an agent's own-words row is the record's person; it cannot be told from the agent's own observation | `vt feedback migrate` counts them |
