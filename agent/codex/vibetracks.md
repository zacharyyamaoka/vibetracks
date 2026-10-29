---
description: Work a Vibe Tracks track — read `vt brief <track>` first, then report with vt claim / vt remember
argument-hint: [track id]
---

The agent is the engine, Vibe Tracks is the driver, and the person sets the destination (PEP 0011 §5).

Run the brief FIRST and follow it for the rest of the session:

    vt brief $ARGUMENTS

(With no track it finds the one this branch, cwd or repo joins. From a checkout without `vt` on PATH:
`python3 -m vibetracks brief <track>`.)

Then:

1. Work toward the brief's **next leg**, on a branch the track joins (`vt/<track>-<topic>`).
2. Verify the way its section 6 says (`vt spec run <track>` when the note declares `vibe-spec`). Never weaken a test
   to get a green: leave it red and say why.
3. Report the way its section 7 says: `vt claim` (checked against what was measured, never trusted) and
   `vt remember`; change the note with `vt set`.
4. Every `vt` verb is yours too (`answer`, `accept`, `reject`, `ack`, `new`, `set`; PEP 0011 §16): vt stamps each
   record as yours.
