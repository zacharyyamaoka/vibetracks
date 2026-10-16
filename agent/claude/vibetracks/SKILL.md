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
