---
type: decision
id: "0033"
title: "Live work on Blackbox tracks"
package: vibetracks
status: accepted
date: 2026-11-25
tags: [decision]
---

# 0033 — Live work on Blackbox tracks

Blackbox's committed build describes the box and its ideas. Local session adapters and idea claims describe who is
working on it now. Vibe Tracks serves both from the same track while they update independently.

- `vt bind --box . --peers --json` registers an agent's existing session. Read the returned peer roster and coordinate
  before taking a shared lane.
- `vt box-work show --box .` resolves the checkout to its track. `vt box-work claim <id> --box .` claims a card for
  the current session. `done` records local completion and `release` returns the card to the queue. Run the box's
  evaluation and record its outcome independently.
- The Ideas Board and In progress views use the same transactions. The owner page approves requests from its box
  iframe and keeps the write token on the owner surface. A local user can operate claims and assign registered agents.
- Claims are host-local at `box-work/<track>/claims.json` under Vibe Tracks' home. A file lock makes claim and owner
  checks atomic across the CLI and server. Ownership follows a uniquely matching title if legacy idea IDs renumber.
  A disappeared or ambiguous title is reported with the old owner rather than reassigning the claim.
- The Agents tab reads the last successful activity observation. Session states come from adapter events and live
  snapshots. An expired observation shows unknown activity. The tracker reports the latest dashboard commit,
  the served revision, and claims whose owners have no confirmed active session.
- Home and the sidebar count working sessions from that same roster before summing the tree. Tracks with no
  confirmed, current roster still use their published agent notes. A count change reaches the page on its next
  tree poll, and dashboard assets keep using the base tree.
- The local API is `GET /box/<track>/data/live-work.json` (`bb-live-work/1`). Static exports continue to use the
  committed ideas and proposer history.

The first roster can be partial while Vibe Tracks joins the longer session history. The source supplies its own
timestamp and coverage. The observing request's clock never claims that the adapter has seen a newer session.

The owner server requests those observations from one persistent child process. Its parsed-event cache stays warm
across refreshes, and the HTTP process can send dashboard assets while the child scans history. Closing the server
stops the child. A failed refresh leaves the last roster marked stale, and the next poll can start a replacement.
