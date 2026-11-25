# A new track, filled in: the checklist

What every new track (black-box agent repo) holds before it is handed over. The format itself is blackbox_agent's
(`~/blackbox_agent/README.md`; `blackbox new / check / build / serve`). Good boxes to copy the shape from:
`~/sppm_agent`, `~/trajectory_tracking_agent`, `~/vibetracks_agent`.

## Before creating it

- **His words first.** Grep the vault (`~/zach_brain`, including `Sources/Apple Notes`, `Sources/Notion Import`,
  `Sources/Voice Notes`, `Sources/Daily Notes`, `Sources/Chats`) for X. Every spec item quotes him exactly, with the
  note and line it came from. If he gave a one-line brief only ("waypoint trajectory gen Agent - Bam ruckig is part of
  our leading solution"), the brief is the spec's first item, and his earlier notes fill in the rest.
- **No duplicates.** `vt tree list` and `ls ~/*_agent`; a proposal in `~/blackbox_agent/proposals-boxes/proposals.json`
  (with its page under `~/blackbox_agent/reports/box-proposals/`) is the starting point when one exists.
- **Names.** Title "<X> Agent", folder and id `<x>_agent` (snake case), repo `zacharyyamaoka/<x>_agent`.

## The files

| File | Holds |
|---|---|
| `README.md` | What the box is in one screen: the number it moves, where it is measured, how to run it, its files |
| `OBJECTIVES.md` | The outside view, frozen as ruler v1: the black box (in, out, a solution), the stage, **the objective** (one number, direction, target), tie-breaks, **gates** (missing, null or NaN fails), diagnostics, the **spec table** (shall / should items, each linking its note), out of scope, open tensions with the default taken, ruler versions |
| `specs/<id>-<slug>.md` | One per spec item: his words verbatim and their source, what it means, why, how it is checked (the test names) |
| `AGENTS.md` | How an agent works the box: start order, the never-edit-the-ruler rule, one change per solution, keep the losers |
| `REFERENCES.md` | Prior art and stock parts (libraries, papers, his earlier projects) the box builds on, each with a link |
| `ideas.md` | The queue: each idea with the spec items it should move and what it might break |
| `ruler/` | The scorer: runs a solution on the stage and appends one row to `ledger.jsonl`; pin every source it reads by sha or tag |
| `ledger.jsonl` | Every scored solution, including the **baseline row** from today's real state |
| `status.json` | The AI Team status card (objective, counter number, state, todo), as the starter writes it |
| `feedback/` | His feedback notes for this box, words exact |

## Rules that hold for every box

- **Never invent a number.** Missing data reads "unmeasured" and the gate fails closed. Say what would measure it.
- **Defaults he already set** (accepted 2026-11-25 for the proposal wave, and the standing rules behind them):
  private repo and no public page unless he says so; nothing that spends money, touches hardware, downloads more
  than about 1 GB, releases a package or sends a message to anyone; customer drafts stay drafts.
- **Robotics boxes** assemble the robot_* packages (`~/robot_sdk/skill/SKILL.md`) and never rewrite them.
- **Heavy compute** goes to the cloud (`~/bam_ws/tools/cloud/dispatch.sh`) or runs small locally, within the agent
  memory cap.
- Write only inside the new box, its hub note (new vault note: write it directly; an existing one only through
  `~/zach_brain/Settings/Scripts/obsidian-edit.py`) and the tree via `vt`. Never edit another box or Vibe Tracks' code
  from this flow.

## Done when

- `blackbox check` exits 0 in the box.
- The track is in `vt tree list` under the parent you chose, and `http://127.0.0.1:4396/tree.json` shows its
  `site_build` as `built` (the sidebar opens its dashboard).
- The private GitHub repo has the commits; the hub note links the repo, the objective and the baseline.
- The handoff names: where it sits in the tree (and why), the objective and its baseline value or "unmeasured", what
  is blocked and on what.
