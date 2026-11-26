---
name: vibetrack
description: Make a new Vibe Tracks track (a black-box agent repo) for something Zach wants to track, or work an existing one. "Make a new /vibetrack for X", "a new track for X", "make a black box agent for X" all mean - a new repo from the blackbox_agent template (`vt create`), listed in his local Vibe Tracks under the right parent, with researched success proposals, an objective and gates, a ruler and baseline, an idea queue, a first sprint and a New Track Report. Also use on /vibetrack <track>, "brief me on the track", or when a track is named to work on.
---

# /vibetrack

A **track** is a black-box agent repo ("box") on this machine. Vibe Tracks (`~/vibetracks`, the `vt` CLI and the
sidebar at `vt serve`) owns the tree of tracks; a box knows nothing of Vibe Tracks (PEP 0024). Zach, 2026-11-25:
*"Moving forward I want to be able to say instead of making a blackbox agent for. I just want to say make a new
vibetrack or track for X."* Agents may create, rename, move and remove tracks without asking (Zach, 2026-10-26).

## Make a new track for X

Read the [new-track checklist](references/new-track.md) for the repo files, review report and verification.

1. **Load the context for X.** Start with the exact invocation, available chat and workspace instructions. Open
   the relevant vault history, including imported Sources, and inspect existing boxes and proposals. Reuse a box
   that already covers the work.
2. **Create the local track** under the closest existing parent from `vt tree list` with
   `vt create "<X> Agent" --parent <id> --dir ~/<x>_agent`. The command scaffolds and lists it. Save the request,
   provenance, constraints and relevant findings in the box so another agent can work from the checkout.
3. **Research and share the working choice.** Follow the local pass with a search of online primary sources.
   As soon as the evidence supports a choice, post three objective and gate proposals, the five sources that
   most influenced them, what each taught you and which proposal you are taking. Send this in chat while the
   work is active and before freezing the ruler. Set up the ruler and baseline and continue without waiting.
4. **Choose a sprint.** Seed Ideas with at least ten prioritized experiments and their rationale. Share three
   measurable sprint goals and pick one for a few hours to a couple of days (one week at most).
5. **Leave a review Zach can revisit.** Commit the media-rich **New Track Report** in Black box → Analysis and
   the working track files. Share the full idea queue, its strategy, all three goals, your pick and the report in
   chat. Start the first idea as soon as the chosen ruler and sprint are ready. Record what started, then check
   `blackbox check`, `vt check --onboarding`, and the actual dashboard. Publish privately and link the vault hub note.

Many tracks at once: make every folder and tree entry first (`vt create` is quick), so the sidebar shows them all at
once, then fill them in in parallel, one builder per related group, each owning only its own boxes.

## Change the tree

`vt tree move <id> --parent <id> | --top [--before|--after <id>]`, `vt tree rename <id> "<label>"`,
`vt tree remove <id>` (takes it out of Vibe Tracks only; the folder and repo stay, `vt add ~/<folder>` brings it
back), `vt tree pin | archive | section …`, `vt add <folder | git url> [--parent <id>]` for a box that already exists.
In the sidebar: double-click to rename, right-click or ··· for the menu, drag to reorder or nest.

## Work an existing track

From the box checkout, run `vt bind --box . --peers --json` to register your session with the track. Introduce yourself
to the returned active sessions over their native agent messaging, with the lane you intend to take. Confirm who owns
any shared files before editing them. Check active branches and worktrees when a peer's messaging route is unavailable.

Open the box and read its `AGENTS.md` first. It says the order (verify, read the objectives, pick an idea, propose a
solution, score it, keep the losers), and its OBJECTIVES.md is the whole outside view. Never edit the ruler
(OBJECTIVES.md, `specs/`, `ruler/`) except as a new ruler version through a PEP. A track that is still a note in a
space (PEP 0011, the older form) is worked through `vt brief <track>`, `vt claim` and `vt remember`; every `vt` verb is
yours too (PEP 0011 §16).

For a recently created box, use `vt check --onboarding --json .` to see if its first review still needs work.
If the track reports pending, missing, or invalid and your assignment includes onboarding, finish the missing
parts of the new-track checklist in the existing box. Use its current decisions, ruler, ideas and scores as evidence.
