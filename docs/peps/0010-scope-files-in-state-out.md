---
type: decision
id: "0010"
title: "Scope: Vibe Tracks defines the file contracts, everything else implements them"
package: vibetracks
status: accepted
date: 2026-10-20
tags: [decision]
---

# 0010 — Scope: Vibe Tracks defines the file contracts, everything else implements them

- **Status:** accepted 2026-10-20.
- **Source:** Zach, Oct 20: "Agreed that we need to split the app from the data... I like the architecture... it kinda just runs stuff, so the AI can make the files and it runs... a state viewer and runner, yes, it's all very elegant. Vibe Tracks doesn't really know anything about the actual tracks either... Vibe Tracks defines the API and then the other things implement to it! That is how you stop the churn."
- **Research:** the vault note "Vibe Tracks — Scope, Sync and Ten Proposals (2026-10-20)", which holds the scope card, the code that breaks it (file:line), and proposals P1–P10. The report is `reports/media/vibetracks-ten-proposals-2026-10-20/` (not in git).
- **Builds on:** 0001 (derived state), 0005 (`vt-kpi/1`), 0007 and 0009 (the feature tree and the process).

## In one sentence

Vibe Tracks computes, from files, whether each work track is moving, improving and waiting on you.

**The test of the scope:** adding a track takes zero app commits. A track is a note plus a producer's folder. It never edits the app.

## Vibe Tracks does

1. **Keeps a registry of tracks as files.** A track is a Markdown note (`vt-track/1`).
2. **Takes in activity through adapters.** There is one adapter per agent (Claude Code, Codex, a plain shell…). Each turns that agent's native logs into one neutral event log (`vt-event/1`). The core never names an agent.
3. **Computes state.** `vt state` is a pure function: files in, `state.json` out (`vt-state/1`).
4. **Shows state.** Every view reads `state.json` and nothing else:
   - `vt status` in a terminal;
   - the home page from `vt serve`;
   - a static export;
   - an Obsidian Base.
5. **Re-runs a track's declared checks.** It only launches them: the runner writes results, and the core reads them (0007).

## Vibe Tracks does not

- **Sync files across machines.** That is `folder-sync`'s job (its own repo, `/home/bam/folder-sync`).
- **Run, launch or steer agents.**
- **Hold a number typed by hand** (0005).
- **Act as a ticket tracker** (0009).
- **Contain any project's code or data.**
  - Projects such as grasping, rig, kinsim and objectdb are producers. They write `vt-kpi/1` folders from their own repos.
  - Track notes live in a data folder, not in this repo.
- **Count tokens itself.** It calls a stock tool such as ccusage.
- **Store prompts, transcripts or code, or host accounts.**

## Layers and interfaces

| Layer | What | Where |
|---|---|---|
| Core | the four file contracts, `vt state`, `vt check`; stdlib Python plus PyYAML; no network, no agent names, no absolute paths, no project code | this repo |
| Adapters | `vt-adapter-<agent>` prints `vt-event/1` lines; KPI producers write `vt-kpi/1` | their own packages or repos |
| Views | `vt status`, `vt serve` (the home and its side panel), `vt export`, an Obsidian Base; they read `state.json` only | this repo (views) |
| Data | track notes, producer folders, the event log | a data folder kept in step by `folder-sync` |

The interfaces are files and commands only:

| Interface | Contract |
|---|---|
| `tracks/<id>.md` | `vt-track/1` |
| `events/<host>/<date>.jsonl` | `vt-event/1` (append-only, one writer; path corrected by 0011 §3: `hosts/` is folder-sync's never-published `peers_dir`) |
| `<producer>/kpi/` | `vt-kpi/1` |
| `state.json` | `vt-state/1` (computed, never edited) |
| Commands | `vt state --json`, `vt status`, `vt check`, `vt serve`, `vt export`, `vt spec run` |

## What follows

The split is P1 + P2 in the proposals:

1. Pull the BAM adapters and `workspace/` out of the public repo.
2. Rebuild the Claude Code reader as the first adapter, with Codex second.
3. Delete what the core no longer needs.

The order and timing follow the proposals' revised sequence. A tripwire stays on: if the split hasn't merged within four weeks, adopt off-the-shelf tools instead (P10).

Until the split lands, new features wait. The open run-panel branch is the one exception Zach picked: its V2 side panel is "the thing other things will go in later".
