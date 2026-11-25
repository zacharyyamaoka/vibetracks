---
description: Make a new Vibe Tracks track (a black-box agent repo) for X, or work an existing track
argument-hint: [new track for X | track id]
---

A track is a black-box agent repo on this machine; Vibe Tracks (`vt`) owns the tree of tracks. Zach, 2026-11-25:
"make a new vibetrack or track for X" means a new repo from the blackbox_agent template, listed in his local Vibe
Tracks under the right parent, with its objective, gates, spec, references, ruler and baseline filled in.

Follow the Claude skill, which is the same protocol:

    ~/vibetracks/agent/claude/vibetrack/SKILL.md
    ~/vibetracks/agent/claude/vibetrack/references/new-track.md

In short: find X in his words (vault first), pick the parent from `vt tree list`, run
`vt create "<X> Agent" --parent <id> --dir ~/<x>_agent`, fill in the template per the checklist, check with
`blackbox check`, publish to a private GitHub repo, write the vault hub note `AGENT - <X>.md`, and hand over.

To work an existing track: read its box's `AGENTS.md` and `OBJECTIVES.md` first (a note-form track: `vt brief $ARGUMENTS`).
