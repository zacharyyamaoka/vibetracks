---
type: decision
id: "0020"
title: "Feedback: two media boxes, one raw file, repeats and conflicts, mined rows, and Principle #1"
package: vibetracks
status: proposed
date: 2026-10-30
tags: [decision]
---

# 0020 — Feedback: two media boxes, one raw file, repeats and conflicts, mined rows, and Principle #1

- **Status:** proposed 2026-10-30; built on lane `lane/vt-feedback-media` from `main` @ b3ce420, not merged.
- **Source:** Zach, 2026-10-30, relayed by the dispatcher; his words are binding and quoted in §1.
- **Builds on:** 0011 (records, one writer per file, refs), 0011b (sync), 0016 (issues), 0017 (the push), 0018 (feedback), 0019
  (spec items, iterations).
- **Changes:** 0018's amber "desired?" hint and required polarity are gone. 0019's G-4 is closed: the page writes spec items
  and iterations. The README's "does not store prompts": a mined row keeps the sentences a person said that are feedback,
  never a transcript (§7).
- **Principle #1 is a rule of the whole app from here on:** `CLAUDE.md`, and `tests/test_parity.py` holds it.

## 1. Zach's words (2026-10-30)

- "I like the idea but I just don't know if its to constraininga taxonomy.. LIke just two empty multi media boxes I think
  would be far more general." and "very oftena picture is worth 100% words right."
- "Yes lets track repeats and conflicts as well in spec/and feedback"
- "Principle #1 please ensure that as a human I can do everything that AI can do, and that the AI can do everything the
  human can do. that means like I do get full control of the file... In that sense like I like excel how raw bones it is
  but then also I can be as hands off as I want."
- "Its just I kinda want to like just jump in there and start adding this feedback..."
- "in rpactice it will be much faster for the AI to kinda like mine the feedback from my conversation... And so yes the
  feedback should almost link back to the conversatino transcript right... if its being mined... that is possibiliy where
  like URIs that open to aparticular point could be helpful."
- "I think I had this already but like there are so many things that seem to want to link to things... It does feel good if
  there was like a central repoistory for all of these documents so they can remain linked together some how. deifntily not
  desireable to have like duplicates copies of verything..."

## 2. What he already had (found first, reused, nothing second)

| He had | Where | Used here |
|---|---|---|
| **The central repository: the vault**, and `External File Bridge`'s rule, "persistent addresses with ephemeral vault presence": any file gets one stable address, with no copy, symlink or cache | `Projects/pyblocks/External File Viewing in Obsidian`, `link-for` | Nothing new is a store. A row points; a file lives once |
| Every chat as a note, named by session | `Settings/Scripts/export-transcript.py`, `backfill-transcripts.py`, `Sources/Chats/` | A mined row names the note. The raw JSONL is read only for the message's id and words |
| The citation form: `[[note#^block]]`, block ids kept across a re-export | `feedback_source_links_and_block_ids` Rule 3, `carry_block_ids` | The row's `ref`. A block id is added only when a row is filed (Rule 2) |
| The link tool | `link-for` | Prints the `ref` |
| The note editor | `obsidian-edit.py` | Writes the block id |
| A producer in this style | `vibetracks-bam/producers/rate/convert.py` | Its filing rule (exact words, a link back) kept; its home not (§3.3) |

**Two things the brief assumed have moved, both today:** `link-for --line` now refuses a vault note and `--line` is not a
form to store (a `date modified` stamp had shifted one link within minutes; `/rate` 09:20), so a row carries a block link;
and a chat note freezes at its first export, so 49 of 74 sample rows had no line to land on until re-exported (§8).

A web page can't follow a `[[link]]`, so the row also carries `url`, the same place as `obsidian://open?…#^block`. WHY a URI
is right here though Rule 3 refuses one: Rule 3 is about text in a note, and this is the page; the stored identity stays
the block link, and the moment's own ids (`session`, `message`) outlive a renamed note.

## 3. The decisions

### 3.1 Where a track's feedback lives

| # | Criterion | Weight |
|---|---|---|
| C1 | Full control: one plain file, any row, no tool ("as raw as Excel") | 30 |
| C2 | Sync: an edit on any machine is never lost to another (0011b; one writer per folder) | 25 |
| C3 | Nothing lost: a bad edit is named, history and who stay | 20 |
| C4 | Additive: records, `vt feedback`, `act/feedback` and 0018's fold unchanged | 15 |
| C5 | Excel-plain for a person | 10 |

| Option | C1 | C2 | C3 | C4 | C5 | Total |
|---|---|---|---|---|---|---|
| **A. Records stay the journal; each machine keeps a CSV that is a two-way face of them** | 4 | 5 | 5 | 5 | 5 | **94** |
| D. Each machine's file holds only its own rows, merged in the fold | 2 | 5 | 4 | 3 | 4 | 70 |
| E. `vt feedback export` and `import` | 1 | 5 | 4 | 5 | 3 | 68 |
| B. The file is the truth, written by the writer host only, as a note is | 3 | 2 | 3 | 2 | 5 | 56 |
| C. One file, synced | 5 | 0 | 1 | 2 | 5 | 50 |

**A: the file is the face, the records are the journal.** A person opens `<space>/feedback/<track>.csv`, edits any cell, adds a
line, deletes a line; each change becomes a record within a tick, and the file shows what everyone else did. It is the
truth on the desk and the log is the truth on the wire. WHY not the file itself: C is what folder-sync exists to prevent
(two machines, one file: the last upload wins, silently), and B makes the file read-only on every machine but one, which
is not "full control". A's C1 is 4 because a deleted line is a withdraw (records are never rewritten) and a person's own
extra column stays on that machine.

**How a hand edit is told from a stale copy, with no hidden state.** The last column, `rev`, is a fingerprint of the row as
last written; the header cell `rev <stamp>` fingerprints which rows the file holds. A row that still matches its `rev` was not
touched, however old, so a copy left open never reverts anything. A row that differs was edited; if its `rev` is not the
row as it is now, it changed elsewhere, and it is held and named, never merged by guess (clear its `rev` cell to apply it).
This is `vt set`'s `base` fence, per row. A row missing from a file whose stamp is current was deleted on purpose; from a stale
copy it was never seen, and comes back. Three or more rows gone, over half of them, is held as a mistake (folder-sync's
`max_delete`). A deleted file is written again; it withdraws nothing.

### 3.2 The format

| Option | Opens in a spreadsheet (35) | Hand-editable (25) | A bad edit stays small (20) | Line breaks (20) | Total |
|---|---|---|---|---|---|
| **CSV (RFC 4180), UTF-8 with a BOM** | 5 | 4 | 3 | 5 | **87** |
| TSV with `\n` escapes | 3 | 4 | 5 | 3 | 73 |
| JSONL | 1 | 2 | 5 | 5 | 57 |
| Markdown table | 1 | 4 | 5 | 2 | 55 |

The BOM makes Excel read UTF-8. Read back: a BOM or none, LF or CRLF, comma, semicolon or tab, columns in any order. The
cost is CSV's two classic mistakes, an unquoted comma and an unclosed quote, and both are named by line (a live run hit
the first by accident: "this row has 14 cells and the header has 13: a comma inside a cell needs the cell in double quotes").

### 3.3 Where mining lives

| Option | Rows are ordinary rows (35) | The core names no agent (25) | In the gate (25) | Uses the vault's tools (15) | Total |
|---|---|---|---|---|---|
| **`vt feedback mine`, with `said` and `classify` modes on each adapter, and a link command** | 5 | 5 | 5 | 4 | **97** |
| A producer in `vibetracks-bam` | 1 | 5 | 1 | 5 | 52 |
| All in the core | 5 | 0 | 5 | 4 | 72 |

A producer folder belongs to the tracks that list it, its lines can only be overridden, and it must be a pure function of its
input, which a classifier is not. A mined row lands on any track and is the person's from then on. `said` is the one
adapter mode that reads words: it prints to the verb that asked and never reaches `vt ingest`, so PEP 0011 §2.3's canaries
stand. The link command (`[feedback] transcript_link` in `config.toml`; `tools/transcript_link.py` for an Obsidian vault) keeps
every vault path out of the code.

### 3.4 Marks: one `relation` record, not fields on the rows

A mark belongs to a pair: it needs no override on a producer's row, clears from either side, joins a row to a spec item,
and one fold serves both tables. **The earlier one stays the anchor:** rows joined by repeat marks are one group whatever was
marked against what, and its anchor is the earliest live member, so a withdrawn anchor hands over to the next.

### 3.5 Attachments

`<space>/attachments/<sha256:32>.<ext>`, the extension from the bytes, never a claimed name; raster images and MP4/WebM only
(no SVG or HTML: they would run in the page). One copy per machine that attached it, identical by construction; folder-sync
carries it to `hosts/<peer>/`. A row can arrive before its file: it reads "not on this machine yet", never a broken image.

## 4. The contract (additive)

- **`vt-record/1` `feedback`** gains `observed_media`, `desired_media` (names; an edit replaces the list), `link {kind: transcript |
  note | url, ref?, url?, session?, message?, at?, join?}`, `said_at`, `moved_from`, `moved_to`. Polarity is optional everywhere
  (absent is negative, as 0018 §3.1 already read it). A row needs something in at least one box.
- **`vt-record/1` `relation`** (new type): `{kind: repeat | conflict, a, b, cleared?, why?}`. The latest of a pair wins; `cleared`
  clears a mark and dismisses a suggestion for good. Older readers skip it and count it as newer (0011 §2).
- **`by.via`** gains `file` and `mine`. A hand edit can't say who typed it: vt saw a file change.
- **Bundle:** `issues.items[]` gains `observed_media`, `desired_media` (`{name, kind, ref | missing}`), `link`, `repeat_of`, `repeats
  {count, dates, ids}`, `conflicts`, `suggest`; `issues.repeat_rate.<track>` and `issues.withdrawn`; `spec_items[]` the same marks;
  the track file gains `raw_files` and `spec_withdrawn`. Each only when there is one: a bundle with no feedback is byte for
  byte what it was. Exports carry none of it (0016 I-1, and the spec item allowlist).
- **`repeat_rate`:** of the rows said (`kind: feedback`), how many say something already said; null with none, never 0; beside
  it the last 30 days, because an all-time rate can never reach the objective, zero. Marks only, never a suggestion. Not a
  KPI: what was said never becomes what was measured (0011 §3).
- **Suggestions** (`core/relations.py`): word overlap after folding case and small words; ≥ 0.6 with the same sign is a maybe
  repeat, ≥ 0.45 with opposite signs a maybe conflict. Shown as maybes, counted nowhere.

### The raw files

`<space>/feedback/<track>.csv`, `<space>/spec/<track>.csv`, each machine's own, the last column `rev`:

| Table | Columns (vt state fills the last ones; an edit there is ignored) |
|---|---|
| feedback | `id, polarity, observed, observed_media, desired, desired_media, repeat_of, conflicts, became, link` · `filed, status` |
| spec | `id, verb, statement, verify, status, feature, description, tests, kpi, sources, repeat_of, conflicts` · `result, why` |

A line with no id is a new row. A media cell takes a stored name or a file's path (stored, then the cell names it). `kpi` and
`sources` read as `vt spec --kpi` and `--source` do. A person's row order and own columns are kept. A spec item's rules are
`records.spec_plan`, one function for the CLI, `act/spec` and this file. The tick: `absorb` before ingest, `project` after
state, under the ingest lock so Stable and Preview never take one edit twice. vt's own write wakes nothing (0017's watcher).

## 5. Principle #1: the parity table

`core/parity.py` is the table; `tests/test_parity.py` reads it against argparse, `act.py` and each `data-act` in the three tabs,
in both directions, and fails when a verb, a flag, a body key or a control has no other half (six tests take a half away and
see it fail).

| Table | Verbs, each on the CLI, the page and (where a cell can say it) the raw file |
|---|---|
| feedback | add · edit · withdraw (delete the line) · restore · move · repeat · conflict |
| spec | add · edit · defer · activate · withdraw · repeat · conflict |
| iteration | add · edit · withdraw |

**Closed here:** 0019 G-4 (`act/spec`, `act/iteration`; "new spec item from this row" is a form, not a command to copy); `vt feedback
restore` and a Withdrawn filter; a row's link and un-linking `became` on the page; a producer's ± on the page; a spec item's id
and Future on the page; a withdrawn spec item's way back.
**One exception, with its reason in the table:** `vt feedback mine` has no button: it spends a model's time on purpose, and what
it files is ordinary rows. `--title` stays CLI-only (0018's optional name; the page shows a row's words).

## 6. The page

Observed and Desired are two boxes: words and any number of pictures, pasted, dropped or picked, in any mix (`act/attach`
stores the bytes, the row names them). A thumbnail opens `media.js`'s viewer. A row's Status cell says "said 3 times", "repeat of
fb-…", "conflicts with VT-076.1", and "maybe a repeat of fb-… yes no". Mark opens a row under the row, the Became picker's
pattern: no side panel. The head says the repeat rate and the raw file's path, and a problem names its line above the table.
Source links to the transcript. The Spec tab has the same marks and every verb; Iterations declares a candidate. A pick lives
in the page's state, because a push redraws the table between a pick and its click (the live run caught it).

## 7. Mining

`vt feedback mine [--since] [--until] [--limit] [--dry-run]`. Only what a person typed: top-level transcripts, no `isMeta`, no
sidechain, no `sdk-*` session, harness lines and pasted blocks out. Sonnet through the logged-in CLI, no tools, no settings, no
saved session. **Never twice:** a message any row names is skipped, withdrawn rows included, on every machine. **Exact words:** a
quote must be found in the message (only white space may differ), else it is dropped and counted. **Never the same words
twice:** a found row whose words (case, white space and punctuation aside; observed, desired or both together) equal, or sit
whole-word inside, the words of any row on any track, withdrawn ones included, or of a row found earlier in the run, is the
same moment pasted again: not filed, counted as `duplicates`. The shorter text needs 4 words (`mine.MIN_WORDS`), equality
included, so "too slow" said twice is two moments; the same idea in other words is a real repeat and is filed. **No guessed
track:** the classifier is given each track's id, title and first purpose line and names the track the feedback is about (a
real id only); else the session's join as `vt state` computed it, else `vibe-sessions`, else the `inbox` track; a weak rule the
session's own branch contradicts goes to the inbox too. The rule that decided is on the row (`link.join`); `vt feedback inbox move <id> --to <track>`
takes it home, its date with it. A pasted image comes as an attachment. The watermark is this machine's, moves only forward, and stays where it was when a run fails.

## 8. What was measured

- **Mining, 120 real messages (Oct 27-30), `--dry-run`:** 83 candidates, 9 dropped as not his exact words, **74 rows**. Read by
  hand: **72 are feedback (97 %)**; "yes perfect" and one bare directive are not. 68 say what about what on their own (92 %); four
  more read "this looks great" and need their link. **Recall was not measured.** Tracks: the first run filed 10 of 11
  `digital-brain` rows from vault worktrees of other products by `cwd`; the signals rule (added from this, tested, recomputed
  on the same rows, not re-classified) sends those to the inbox: 60 rows on tracks, about 2 doubtful, 14 in the inbox. **Links:**
  25 of 74 land on today's notes, 74 of 74 after a re-export (computed in memory, nothing written). Opening a `url` in Obsidian
  was not tested; the vault's block links landed 32 of 35 in a headless Obsidian on Oct 30.
- **Suggestions on those 74 rows: none fired.** The best pair overlaps 0.19, and it is a real repeat in other words ("the sim to
  real thing" twice). So word overlap finds a near-verbatim repeat and no more: honest and cheap, and weak. Lowering the bar
  would nag. A repeat said differently needs an agent to mark it, and `repeat_rate` counts only marks.
- **A hand edit on the live page, no reload: 1.1 s** (`tests/browser/feedback_media.mjs`).

## 9. Checks

`tests/test_rawfile.py` (a case table and 7 mutants of `compare`; end to end by `vt tick`: a cell, a new line, a deleted line, a bad
edit, a deleted file, a path in a cell, two machines, a spreadsheet holding the file open, spec), `tests/test_relations.py` (the
anchor, the fold, the rate, 9 mutants, both tables), `tests/test_attachments.py`, `tests/test_parity.py`, `tests/test_mine.py`,
`storybook/stories/pages/Feedback.stories.js` and `BlackBox.stories.js` (a real `ClipboardEvent` with a `File`, marks, the link, the
page's writes), and `tests/browser/feedback_media.mjs`, which pastes through the system clipboard on a live `vt serve`.

## 10. Gaps and limits

| id | gap | here |
|---|---|---|
| M-1 | A file edit is stamped `via: file`: vt can't tell a person from an agent | the honest-actor line of 0011 §2.5 |
| M-2 | A spreadsheet holding the file open gets edits read at each save, and a new row waits for it to close (it would never see the id) | a text editor is immediate |
| M-3 | Excel converts what looks like a number or a date, and a cell starting with `=` is a formula to it; vt stores what it reads and never alters a cell | use CSV UTF-8; named, not guarded |
| M-4 | A person's own column stays on that machine: it is the file's, not the row's | sync it when one is missed |
| M-5 | A run that dies inside one message can file its first row and lose its second: never a duplicate, sometimes a miss | a person adds the row |
| M-6 | Codex has no `said` mode yet; it is skipped and said | the same two modes |
| M-7 | Mining's recall is unmeasured; a real run is not scheduled and has filed nothing | Zach's call |
| M-12 | A repeat in other words is not suggested (§8); until an agent marks them, `repeat_rate` undercounts | the next step: `vt feedback mine` asks the classifier which earlier rows a new one repeats, as suggestions |
| M-8 | The global Feedback page shows rows, not their pictures | the track's tab has them |
| M-9 | Attachments are never deleted; a video goes to every machine | folder-sync's selective pull (0011 §3, ask 2) |
| M-10 | A share's export carries no feedback (0016 I-1), so no attachments | owner bundle only |
| M-11 | `.mp4` and `.webm` are not shown online (0011b's account service) | the owner's own page |

Decision record: this file. WHY comments at the seams point here: `core/rawfile.py`, `core/relations.py`, `core/attachments.py`,
`core/mine.py`, `core/parity.py`, `vt_adapters/claude_code/said.py`.
