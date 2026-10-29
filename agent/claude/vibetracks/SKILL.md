---
name: vibetracks
description: Work a Vibe Tracks track. Read `vt brief <track>` first (where the track stands, its next leg, its rules of the road and dead ends), then report with `vt claim` and `vt remember` and change the note with `vt set`. Use when the user types /vibetracks, says "vibe tracks", "brief me on the track", "act as dispatcher", or names a track to work on.
---

# Vibe Tracks

The agent is the engine, Vibe Tracks is the driver, and the person sets the destination (PEP 0011 §5). The whole
protocol is one command; this skill only points at it.

1. **Read the brief.** `vt brief <track>`, or `vt brief` alone, which finds the track this branch, cwd or repo joins
   (from a checkout without `vt` on PATH: `python3 -m vibetracks brief <track>`). Read all seven sections and work
   toward its **next leg**. Running it inside your session binds the session to the track.
2. **Work on a branch the track joins**: `vt/<track>-<topic>` (the note's `vibe-sessions.branches`). A dispatcher
   gives each lane its own `vt/<track>-…` branch, so every lane's session joins its track by branch.
3. **Verify** the way section 6 says: `vt spec run <track>` when the note declares `vibe-spec`. Every input from the
   person ends as a test with a one-sentence purpose, a bug test seen failing before the fix, a 🐞 report on the
   feature, or (for taste) an approved screenshot or a `WHY:` line at the code seam. Never weaken a test to get a
   green: leave it red and say why.
4. **Report** the way section 7 says: `vt claim <track> done "…" --target gate:<id>` (checked against what was
   measured, never trusted), `vt claim <track> audit --verdict … --file …` for an audit you ran,
   `vt remember <track> <convention|gotcha|decision|dead_end> "…"`. Note changes go through `vt set`, applied as the person's are.
5. Every `vt` verb is yours too (PEP 0011 §16, Zach, 2026-10-26: "agents have no limitations with Vibe Tracks"):
   `vt answer`, `accept`, `reject`, `ack`, `new` and `set` (any key) work inside an agent session, and vt stamps each
   record as yours.

The Aug 25 panel (`vibetracks serve`, feature notes, `vibetracks inspect`) still runs until the switch-over; it is no
longer the protocol. Its dispatcher briefing (AGENT.md) and per-lane brief (`vibetracks track <area>`) are folded into
`vt brief`.
