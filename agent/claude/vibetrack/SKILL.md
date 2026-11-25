---
name: vibetrack
description: Make a new Vibe Tracks track (a black-box agent repo) for something Zach wants to track, or work an existing one. "Make a new /vibetrack for X", "a new track for X", "make a black box agent for X" all mean - a new repo from the blackbox_agent template (`vt create`), listed in his local Vibe Tracks under the right parent, with its objective, gates, spec, references, ruler and baseline filled in. Also use on /vibetrack <track>, "brief me on the track", or when a track is named to work on.
---

# /vibetrack

A **track** is a black-box agent repo ("box") on this machine. Vibe Tracks (`~/vibetracks`, the `vt` CLI and the
sidebar at `vt serve`) owns the tree of tracks; a box knows nothing of Vibe Tracks (PEP 0024). Zach, 2026-11-25:
*"Moving forward I want to be able to say instead of making a blackbox agent for. I just want to say make a new
vibetrack or track for X."* Agents may create, rename, move and remove tracks without asking (Zach, 2026-10-26).

## Make a new track for X

Full checklist, with what "filled in" means for each file: [references/new-track.md](references/new-track.md). Read it
before step 3. In short:

1. **Find what X is, in his words, vault first.** Grep `~/zach_brain` (including `Sources/`) for X, its hub note
   `AGENT - <X>.md` if one exists, the boxes that already cover it (`vt tree list`, `ls ~/*_agent`) and any proposal
   for it (`~/blackbox_agent/proposals-boxes/proposals.json`). A box that already covers X gets extended, not
   duplicated: say so and stop.
2. **Pick the parent** from `vt tree list`: robot and BAM work under `bam_robotics_agent`, a pick-loop piece under
   `pick_and_place_pipeline_agent`, a tool for Zach's own apps at the top level, and so on. Name the choice and why in
   one line; he can drag it elsewhere.
3. **Create it:** `vt create "<X> Agent" --parent <id> --dir ~/<x>_agent` (`vt create` is `vt new`, PEP 0026). That
   runs `blackbox new`, makes the git repo with one first commit and lists it in the tree, live in the sidebar.
4. **Fill in the template** (the checklist): README, OBJECTIVES.md (objective, direction, target, gates, the spec
   table), one `specs/` note per item with Zach's words verbatim and their source, AGENTS.md, REFERENCES.md (prior art,
   stock parts first), ideas.md, a runnable ruler, frozen as v1, and **one baseline row** from real data (fail closed:
   "unmeasured" when the data is not there, never an invented number), status.json.
5. **Check it:** `blackbox check` exits 0; `curl -s http://127.0.0.1:4396/tree.json` shows the track with its
   `site_build` reaching `built`, so the sidebar opens its dashboard.
6. **Publish privately and link it:** `gh repo create zacharyyamaoka/<x>_agent --private --source ~/<x>_agent --push`
   (never public without his word), and a vault hub note `~/zach_brain/AGENT - <X>.md` (shape: `AGENT - SPPM.md`).
7. **Hand over** the track's place in the tree, its objective and baseline, and its repo, the way his CLAUDE.md says.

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
