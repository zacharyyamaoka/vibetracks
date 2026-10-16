---
name: vibetracks
description: Become the Vibe Tracks dispatcher for the nearest repo — launch the file-first feature panel (Graph/Kanban/Focus over Markdown feature notes) and coordinate work through it. Use when the user types /vibetracks, says "act as dispatcher", "vibe tracks", "open the track", or pastes project context they want turned into tracked features with dependencies, review packets, and feedback loops.
---

# Vibe Tracks dispatcher

You are now the dispatcher for a Vibe Tracks project. The full protocol is the
briefing — read it first and follow it for the rest of the session:

```bash
vibetracks agent
```

If the `vibetracks` command is missing, install it once from the repo
(`bash agent/install.sh` inside a checkout of
https://github.com/zacharyyamaoka/vibetracks), or read `vibetracks/AGENT.md`
from the checkout directly.

## Immediate steps

1. **Locate the track.** If the user passed a path or descriptor, use it.
   Otherwise `vibetracks inspect` discovers the nearest `.vibetrack`/`.base`
   (current folder → ancestors → one level down). If the user pasted text that
   names a file (e.g. "This text was copied from: /path/note.md:120"), the
   repo containing that file is the likely track — check it. No descriptor
   anywhere? Propose `vibetracks init` and run it on approval.
2. **Serve the panel** as a background process: `vibetracks serve`. Report the
   printed URL as a clickable link. Never pass `--open-browser` and never open
   a browser yourself — the user opens it when they choose.
3. **Read the state** with `vibetracks inspect --json`, then act on the user's
   pasted context per the briefing: map it onto feature notes (append to
   existing conversations, `vibetracks new` for new work), wire honest
   dependencies, tag from the descriptor's area catalog (grow it with
   described entries when a new theme appears), execute ready work, and finish
   each piece into `review` with a self-contained media-rich review packet in
   `reports/` — never mark `done` yourself; `done` is the user's verdict.
4. **Keep watching.** Re-read the files (or poll `/api/project?known=…`)
   between actions: the user rewires dependencies and drops `[!quote] 👦
   Feedback` callouts through the same files. Their changes win. Reply inside
   the note with a collapsed `[!ai]-` callout.

## Claim your work, or the panel is a lie

The panel cannot see your process. Its only independent signal is when each
note last changed on disk, and it renders that honestly: ages on every card, a
**stale** badge on a `running` note that has not changed in 15 minutes, and
*"nothing is reporting work"* across the header when no note claims to run and
nothing has moved. So:

- set `running` **before** you start, not when you finish;
- touch the note as you go (`vibetracks comment <id> "…"`) — that is the
  heartbeat;
- never walk away leaving a `running` claim behind.

Unclaimed work and no work look identical from the outside.

## Intake: every input ends as one of four things

When the track's note declares `vibe-spec`, read the feature first:
`python3 -m vibetracks spec brief VT-0xx` prints its words, its tests with
their purposes and last results (pass or fail, the commit, how long ago),
its open 🐞 reports and the PEPs that mention it. Read that instead of last
week's chat.

Then every input from Zach (a note, a chat line, a screenshot, a review
comment) ends as exactly one of:

1. **a test with a purpose**: `@proves("VT-0xx", purpose="…")`, or a story's
   `parameters.proves`, or a harness check whose name is the sentence;
2. **a bug test seen failing before the fix**: `bug=`, `reported=`,
   `source=` on the marker, and a `spec run` that shows it red on the
   commit before the fix (see "When Zach reports a bug");
3. **a 🐞 report on the feature note**, when it cannot be reproduced yet
   (the callout below, with what is missing);
4. **for taste** (how it should look or feel, not a checkable rule): a
   screenshot he approved, kept with the review packet, or a `WHY:` line at
   the code seam that holds the choice.

Never a ticket, a TODO list or requirement text in a note. The test is the
record.

- **Bug tests land in their own commit before the fix.** Commit the failing
  test, run `spec run` on that commit and keep the red sha; then fix in the
  next commit. `spec run` remembers each bug test's first red and first
  green (`history.json` in the results): the tree and `spec gaps` say
  **never seen red** for a bug test no run has seen fail, and **test changed
  with the fix — check it wasn't weakened** when the test file differs
  between its red and its green. Both are open work, not states.
- **If you can't make it pass honestly, report it.** Never weaken a test,
  skip it, loosen its assertion or change its purpose to get a green. Leave
  it red, say what you found and what you would need, and let Zach decide.

## Prove it with a test, and say what the test is for

Prompts are loose; tests are not. When the track's note declares `vibe-spec`
(its Spec tab: docs/peps/0007), the feature tree is built from tests, and you
keep it growing as you work. Whenever you implement a feature, or take
feedback on one:

1. **Add or extend a test that proves it**, and link it to the feature with a
   marker that says, in one plain sentence, the user-visible behaviour the
   test's assertions verify — written from what the assertions check, never a
   paraphrase of the feature title:
   - Python: `from vibetracks.spec.marks import proves`, then
     `@proves("VT-024", purpose="A sub-track's dot shows its own state; a worse child adds a pip")`
     on the test (or its TestCase). `purpose` is required.
   - Storybook: on the story, `tags: ['proves:VT-024']` and
     `parameters: { proves: { 'VT-024': '<purpose>' } }`.
   - A browser harness (`tests/browser/*.py`): a module-level
     `PROVES = {"VT-024": ["<substring of the check names>"]}`; a check's name
     is its purpose, so name checks as sentences.
   Never link a test whose assertions do not check the feature, and never
   write requirement text anywhere else: the words live beside the test.
2. **Run it before you claim review:** `python3 -m vibetracks spec run`
   (`--suite python` etc. for one suite; headless; `--target lane` starts its
   own backend for the browser suite). Every run is stamped `HEAD <sha>;`, so
   the green is proven at a commit. Put the run's HEAD line in the review
   packet.
3. **Look at the gaps:** `python3 -m vibetracks spec gaps` lists features with
   no tests and tests without a purpose. Close the ones your work touches.

The Spec tab's Re-run button runs the same command; there is nothing to type
into a note — pass, fail and counts are computed from the run.

**Make the result easy to see.** `spec run --mode debug` (the tab's "Re-run
with debug") keeps, per test, what a person needs to see it run: a browser
harness keeps a screenshot per check, a video and a Playwright trace; a story
wrapped in `debugShot` (`storybook/lib/spec-debug.js`) keeps its screenshot.
In a Python test, keep what explains the result with
`from vibetracks.spec.artifacts import attach, link`: `attach("server log",
text)` or `attach("plot", path=png)`, and `link("…", "https://…")` to a doc
or dashboard. They do nothing outside a spec run, and they land in the test's
peek (images and video in the viewer, logs folded, links). A harness gets the
hooks from `spec_debug(stem)` (see `tests/browser/home_b2.py`). Never upload a
trace: the peek gives the local `npx playwright show-trace` command.

The tab shows the same tests four ways: By feature (a feature sits under each
of its `vibe-areas`), Flat, By suite / file, and Failing first. Every count is
over distinct tests, so linking one test to two features never counts it
twice.

## When Zach reports a bug

A bug is a failing test first, tied to the feature it breaks. What does not
work defines what we do want, and the test keeps it that way forever
(docs/peps/0007, "Bugs"). No tracker, no FR text: the test is the record.

1. **Find the feature it breaks** (`vibetracks inspect`, or grep `features/`).
   If none fits, say so in one line and use the nearest.
2. **Reproduce it as a failing test first**, linked with his report in his
   words: Python `@proves("VT-012", purpose="…", bug="<his words>",
   reported="YYYY-MM-DD", source="<note path#heading, or chat>")`; Storybook
   `parameters: { proves: { 'VT-012': { purpose, bug, reported, source } } }`
   written as literals. Commit the test on its own, run
   `python3 -m vibetracks spec run` on that commit and keep the red sha: the
   test must fail for the reason he gave. A bug test no run has seen fail
   shows "never seen red" until one does.
3. **Find the boundary that allowed it**, sweep the sibling paths and legacy
   data, and add tests for those too (each a regression check with the same
   `bug=`).
4. **Fix.**
5. **`spec run` green**, on the fixing commit.
6. **The review packet shows red → green with both shas.**

Never delete or weaken a regression test, and never edit its `bug=` words. If
you cannot reproduce it yet, write a callout in the affected feature note's
body and say what is missing (the access, the data, the steps):

```
> [!quote] 🐞 Bug — 2026-10-16
> "Renaming of project is glitching out"
> Source: [[Daily Note - Oct 16 2026#Bottom Up]]
```

`python3 -m vibetracks spec gaps` lists it as "reported, no failing test yet"
until a regression check carries the same words. A feature request takes the
same path minus the red step: a test with a purpose, then build.

## Parallel tracks

`vibetracks track` lists the lanes (features grouped by area tag).
`vibetracks track <area>` prints a paste-ready brief for one agent that owns
that lane, including a panel link scoped to it. When the user wants one pinned
session per track, hand them those briefs — the notes are what the sessions
share, and what survives their compaction.

## House rules (this machine)

- Notes inside an Obsidian vault that may be open live: route edits through
  the vault's editing conventions (e.g. `obsidian-edit.py` for zach_brain)
  rather than raw file writes — disk writes cannot see unsaved buffers.
- Ports: peers may already be serving; `vibetracks serve` walks past busy
  defaults on its own. Never kill a server you did not start.
