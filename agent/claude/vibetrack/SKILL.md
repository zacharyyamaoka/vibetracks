---
name: vibetrack
description: Create a Vibe Tracks track and own its work through verified success, with its AGENT - <name>.md hub note in the vault, finish onboarding, or brief or work an existing track. Use on /vibetrack, "a new track for X", "make a black box agent for X", or "brief me on the track".
---

# /vibetrack

A **track** is a black-box agent repo ("box") on this machine. Vibe Tracks (`~/vibetracks`, the `vt` CLI and the
sidebar at `vt serve`) owns the tree of tracks; a box knows nothing of Vibe Tracks (PEP 0024). Zach, 2026-11-25:
*"Moving forward I want to be able to say instead of making a blackbox agent for. I just want to say make a new
vibetrack or track for X."* Agents may create, rename, move and remove tracks without asking (Zach, 2026-10-26).

## Make a new track for X

Read the [new-track checklist](references/new-track.md) for the repo files, review report and verification.

1. **Load the context for X.** Use the exact invocation, chat turns and attachments visible in this session,
   and workspace instructions. Look up other referenced context, search the vault including imported Sources,
   and inspect existing boxes, proposals and relevant repository history. When a matching local box already
   covers the work, check its onboarding status before choosing between finishing setup and continuing work.
2. **Create the local track.** Use the named parent or top-level placement. If neither is specified, choose the
   closest relevant parent from `vt tree list` or leave it top-level and state your assumption. Run
   `vt create "<X> Agent" --parent <id> --dir ~/<x>_agent`, omitting `--parent` for top-level placement. Save the
   request, provenance, constraints and findings according to the checklist so a fresh agent can work from the box.
   **Every track has a vault hub note**, `~/zach_brain/AGENT - <name>.md`: `vt create` finds or makes it and prints
   it (`agent_note` in `--json`); see [the AGENT note](references/new-track.md#the-agent-note) for filling and linking it.
   WHY (Zach, 2026-11-29): *"when I do /vibetrack it also makes sure that its create like an associated AGENT - ... .md
   file in my personal vault"*.
3. **Research and share the working choice.** Follow the local pass with a search of online primary sources.
   As soon as the evidence supports a choice, post three objective and gate proposals, the five sources that
   most influenced them, what each taught you and which proposal you are taking. Send this in chat while the
   work is active and before freezing the ruler. Set up the ruler and baseline and continue without waiting.
4. **Choose a sprint.** Seed Ideas with at least ten prioritized experiments and their rationale. Share three
   measurable sprint goals and pick one for a few hours to a couple of days (one week at most).
5. **Leave a review Zach can revisit.** Commit the media-rich **New Track Report** in Black box → Analysis, put
   the same evidence on the track page (saved-run replay, overview, a headline reading that can move), and commit
   the working track files. Share the full idea queue, its strategy, all three goals, your pick and the report in
   chat. Tell Zach where to review the ruler and give feedback. Start the first idea as soon as the chosen ruler
   and sprint are ready. Record concrete work or a run. Verify with `blackbox check`, `vt check --onboarding`,
   and the actual dashboard. Publish privately and link the vault hub note.
6. **Own the track in this session.** Onboarding is a checkpoint. Follow [Continue after kickoff](references/new-track.md#continue-after-kickoff)
   as soon as the ruler and sprint are set. Run the first experiment, then keep working through the sprint and
   subsequent milestones until the track's success criteria are verified, Zach's requested boundary is reached,
   or no authorized route can advance it. An explicit brief, setup-only, or review-first request controls scope.

Many tracks at once: make every folder and tree entry first (`vt create` is quick), so the sidebar shows them all at
once, then fill them in in parallel, one builder per related group, each owning only its own boxes.

When delegating research or sprint work, fill in the [worker brief](references/new-track.md#dispatch-a-worker) so
the worker can start from the named files in a fresh chat.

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

**Every report for a track lands in its Analysis tab.** A report you write for a track's work (an HTML report, a
study, a proposal round, a comparison) gets an entry in that track's box, wherever the code or the report file
lives: the Analysis tab reads only the box's committed files, so a report left in a code repo's `reports/` folder
never appears there. Follow the Blackbox skill's "Add an Analysis report" (Markdown under `analysis/`, the rich
page and its media under `site/analysis/`); a report that must also stay in the code repo is copied, with its
media, not linked. Before handing over, open Black box → Analysis and find the row for each report this work
produced. A report in another repo's `reports/` folder with no Analysis row is not handed over yet.
WHY (Zach, 2026-11-28, on the Like Keras Agent's Analysis tab showing only PROGRESS.md while its reports sat in
`~/like_keras/reports/`): "all reports related to the tracks should show up in analysis!"

When `/vibetrack <track-id>` names a registered box without a narrower task, run `vt check --onboarding --json .`
in its checkout before picking work, and `python3 -m vibetracks.core.agent_note .` (from `~/vibetracks`, the box's path
for `.`) so it has its AGENT note too. Do the same when Zach asks to finish setup or repeats a new-track request
for that box. If the report status is `pending`, `missing`, or `invalid`, complete the missing onboarding steps
in place using its current decisions, ruler, ideas and scores. A `ready` result or a box without an onboarding
record follows the existing-track workflow. A briefing or one-off request keeps its requested scope.
