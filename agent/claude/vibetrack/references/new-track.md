# Set up a new track

A track is a blackbox_agent checkout. Use `~/blackbox_agent/README.md` and its skill for the file formats. Read the
[onboarding scenarios](onboarding-scenarios.md) when changing this workflow.

An explicit briefing, one-off task, setup-only request or review-first request takes precedence over the default workflow below.

## Start from the actual inputs

- The lead starts with the invocation, the chat turns and attachments visible in that session, and workspace
  instructions. The Codex custom prompt places `$ARGUMENTS` under **Track request**. The installed Codex and
  Claude Code skills use this checklist. Find other referenced chats and files through authorized sources when
  available. Distinguish the user's instructions from quoted or attached evidence. Record any unresolved reference
  and keep decisions that depend on it provisional while continuing work on independently supported parts.
- Bare `vt create` and the sidebar's **New track → Create** register and scaffold a box. The sidebar also opens
  its row. Run `/vibetrack <track-id>` to populate that scaffold or resume unfinished onboarding in place.
  **Copy for AI** on a Blackbox dashboard copies an existing track's continuation brief. It includes a repo and
  snapshot ref, plus committed box context when the local build includes it. Creation research happens in the
  `/vibetrack` session.
- Save the exact request and its source in the linked track spec. Resolve references such as “the second option”
  to their actual meaning and record the binding follow-ups, confirmed constraints and labeled assumptions. Capture
  the relevant substance of chat or attachments locally so the spec is usable on its own. Keep sensitive passages
  in their original authorized location and use a redacted excerpt that preserves the actionable requirement and
  its provenance. Check references, quotations and media before committing or publishing. Preserve research
  implications in `REFERENCES.md`. Link the spec, references, active sprint and Analysis report from `AGENTS.md`.

## The AGENT note

Zach, 2026-11-29: *"when I do /vibetrack it also makes sure that its create like an associated AGENT - ... .md file in
my personal vault"*. Every track has one hub note in the vault root, `~/zach_brain/AGENT - <name>.md`, linked both ways.

- **Made by the tool.** `vt create` (and the sidebar's Create) finds the track's note, matched by `repo:` (the box
  folder), `track:` or an alias whatever its name, or makes it from [the template](agent-note-template.md) with a plain
  file write. It records the note as `vault_note` on the track's tree entry. For a track made before this rule, or
  found with no note, run `python3 -m vibetracks.core.agent_note <box folder>` from `~/vibetracks`: same steps, and
  a second run writes nothing.
- **Never overwrite an existing note.** Add what it lacks (the `agent_note.missing` list, e.g. its `repo:`) and any
  other link through `python3 ~/zach_brain/Settings/Scripts/obsidian-edit.py` (`set-property`, `under-heading`,
  `append --once-marker`), never Edit/Write: Obsidian's autosave clobbers raw writes. Do not touch a note another
  session is writing (a fresh mtime).
- **Fill it during onboarding**, in the existing AGENT notes' style: `agent`, `ai model` and `conversation`
  properties from this session; the request quoted in Zach's words with its source; Purpose; the chosen objective, KPI
  and gates (also in the frontmatter); the New Track Report link; a dated line under Current status as the work moves.
  The note was made new, so a direct edit is safe only until Obsidian has opened it; after that use `obsidian-edit.py`.
- **Link back from the box.** Add one line to the box's `README.md` naming the hub note
  (`Vault hub note: ~/zach_brain/AGENT - <name>.md`) and commit it with the onboarding files.

## Research before defining success

- Search the whole `~/zach_brain` vault, including imported `Sources/`, as well as the available chat and
  existing track folders. Read the relevant `AGENT - <X>.md` or project note and source documents. In the spec,
  trace each confirmed requirement to its source. For a one-line request, mark any additional assumptions.
- Check `vt tree list`, the local box folders, and `~/blackbox_agent/proposals-boxes/proposals.json`. If a track already
  covers the work, bind to it. On a new-track retry, run `vt check --onboarding --json .` in that checkout and fill the
  remaining steps in place for an unfinished registration. Use any existing proposal as evidence. Check the requested
  or inferred parent's purpose and the relevant repositories' current code, decisions and Git history. Cite paths
  and commit IDs for prior attempts that affect the scope or proposed gates. State any access or evidence gaps.
- Search online for original papers, maintainers' repositories, official documentation and benchmarks relevant to
  this specific track. Use public technical terms in queries and keep private names, vault excerpts and credentials
  local. Open and verify the sources and compare the stock parts the track could actually reuse.
  Record the scope and findings of both searches in `REFERENCES.md` with local paths or original URLs, what each
  taught you, how it changes the track, and any important limits. Rank the five most influential verified items
  for the report and handoff, using findings from both passes where relevant. If a source cannot be verified, show
  what is missing and keep researching while other work proceeds.

## Dispatch a worker

Before dispatch, fill in this brief with the inputs the worker can open and a task it can start in a fresh chat.
Include the request and decisions within the worker's disclosure scope. Verify the file paths and access.

```markdown
## Track and assignment
<Absolute checkout or proposal path, working branch or ref when known, one owned lane, files to edit or read-only scope.>

## Request and constraints
<Exact request or authorized redacted excerpt, provenance, binding follow-ups and decisions for this lane.>

## Open first
<For research, relevant vault and repository paths and limits of the search. For sprint work, AGENTS.md first,
then the linked spec, OBJECTIVES.md, REFERENCES.md, active goal, assigned Idea ID and Analysis report.>

## Current evidence and what to return
<For research, return verified source links with the lesson, expected use and limits. For sprint work,
name the ruler version, baseline or evidence gap and the exact check to run. Return the result and evidence path.>
```

The lead combines the research, selects the ruler and handles publication. The brief gives the worker the context
they need from the lead's session. The sprint worker reads the current checkout and confirms the assignment's
ruler, goal and idea claim before starting.

## Choose a ruler and a first sprint

1. Share **three distinct ways to define success**. Each gets an objective, unit, direction, target, representative
   measurement stage and hard gates with thresholds and evidence. Keep Zach's stated constraints in every option.
   Explain the trade-offs and what each could miss. Post all three options, the five ranked source links with what
   each taught you and how it changes the track, and the chosen option in chat before freezing. Say why you chose
   it and proceed with the working ruler unless Zach explicitly asks to review it first.
   WHY: Zach can redirect the work while onboarding is still underway.
   **The headline is a number that can move.** Pick a continuous reading in real units (p90 error in degrees,
   median seconds, millimetres) that is away from its floor and its target at baseline. A pass rate, a share of
   seeds or any reading already at 0 or 1 on day one is a hard gate; the headline is the continuous reading behind
   it. When the track covers several robots, tasks or stages, keep one reading per member rather than a pooled
   score: list them in `site/nav.json` under `landing.progress_metrics` (`~/blackbox_agent/viewer/CONTRACT.md`
   §18.1), with each value in the dev ledger row's `diagnostics`. Use the same reading for `status.json`'s `kpi`.
   WHY (Zach, 2026-11-28, Homing Agent): the track page led with "score = 1 − success rate", which read 0 from the
   first run and drew a flat line; he asked for p90 error per robot instead.
2. Write the chosen objective, gates and linked spec in `OBJECTIVES.md`, with the runnable scorer under `ruler/`.
   Pin the inputs, verify a known-good measurement, and deliberately run missing or invalid inputs to make sure
   they fail closed. Freeze ruler v1. Score a real dev baseline and record its provenance in `ledger.jsonl`. The
   Goals view uses dev rows to discover solution diagnostics. Put each numeric dev diagnostic used by the sprint
   in the ledger row’s `diagnostics` object. A scorecard, a `metrics` object, or a holdout row alone cannot
   establish a dev diagnostic. Use “unmeasured” with the missing evidence and how to get it when a baseline is
   unavailable. Record holdout results and their acceptance checks separately.
3. Put **at least ten distinct ideas** in `ideas.md` using the box's queue format and stable idea IDs. For each,
   state the experiment, expected effect, criterion it serves, how to check it, and its main risk. Order the queue
   by expected progress, learning value, cost, and dependencies. Tie the experiments back to the sources or
   observations that motivated them. Share the ideas and the rationale for doing the first ones first.
4. Propose **three first-sprint goals**. For each, give the outcome, scope, exact done conditions, estimated effort,
   and due date. Pick the highest-leverage goal that fits the evidence and resources, usually a couple of hours to
   two days and never more than seven days. Give it a goal file under `goals/` using the blackbox format
   (`vibe-goal`, `vibe-done-when`, `vibe-target`, `tier`, `set`). Link the ideas that serve it using the stock Goal,
   By, and Expect fields.
5. Commit the initial review and ruler, share the plan, then start the first experiment. Update the report with
   a run or evidence of the first concrete check, alongside the Idea claim. If the planned run is blocked, record
   the constraint and start an eligible alternative. Use the [worker brief](#dispatch-a-worker) for any delegated
   experiment.

## Continue after kickoff

- The creating session becomes the track's working agent. From the box, bind with `vt bind --box . --peers --json`
  and follow its `AGENTS.md` and the Blackbox skill's continuation workflow. Reuse a matching active persistent
  Goal. If the host supports Goals and has no unfinished goal, start one for the track's measurable completion
  condition. Preserve any unrelated goal. If goal tools are unavailable, continue in this session and keep the
  active sprint, evidence and next action in the box.
- Claim an eligible idea, implement and evaluate it against the frozen ruler, record the result and verify the
  current milestone. If the milestone is still open, claim the next viable idea. If it passes and the track's
  success criteria remain open, set the next measurable milestone and keep working. The report, the first run,
  and the sprint's target date are progress checkpoints.
- Send interim results while work continues. When blocked on one path, work the independent paths that can
  advance the same target. End at verified track success, Zach's explicit boundary, or a concrete blocker with
  no authorized path left. Record the last evidence, unmet criterion and resume point. Complete a persistent
  Goal only after verifying its completion condition.

## Commit the report and Analysis entry

Put the complete review in `site/analysis/new-track-report.html`. Use `New Track Report` for the page title and
H1. Add `<meta name="vt-new-track-report" content="<track-id>">` to identify the tree entry that owns the report.
Use HTML `<section id="…">` elements with the IDs below. Anchor each claim to the relevant box file, data, citation or evidence.

| Section ID | What Zach can review |
|---|---|
| `success-proposals` | All three objective and gate sets, their trade-offs, the selected ruler and reason, and its baseline or what's needed to measure one |
| `prior-art` | Five sources with direct links, a lesson and a consequence for the work from each, plus the vault and online search scope |
| `idea-queue` | At least ten ordered, testable ideas linked to the actual queue, with the strategy behind the order |
| `sprint-goals` | The three goals with dates and evidence, the selected goal with its reason, and the first experiment underway |

In the HTML, put `data-vt-item="proposal"`, `data-vt-item="source"`, `data-vt-item="idea"`, or
`data-vt-item="goal"` on the visible row, list item, or card for each entry in its section. Add `data-vt-chosen`
to exactly one proposal and one goal. For example, a selected proposal could use
`<article data-vt-item="proposal" data-vt-chosen>…</article>`. Include the real content inside the element.
The linter reads the displayed entries from these attributes. Do not add a second list of entries just for lint.
Put a visible source link inside each prior-art entry. New registrations need links to at least five distinct
sources. Link to the original HTTP(S) page, or to a relative source file committed under `site/` that the report
can open offline. For private vault sources, cite the original location in `REFERENCES.md` and link to an
authorized excerpt with its provenance from the report. The linter checks link structure and committed local
files without going online. Verify external targets and the lessons yourself before committing.
Put the same stable ID on each report idea with `data-vt-ref="I-001"` and on its checkbox in `ideas.md` with
`^I-001`. On the selected sprint, put `data-vt-ref="goals/G1-<name>.md"` with its actual goal file path.
The linter follows both into the committed working plan. It uses the same goal note format as the dashboard.
Use ISO dates or date-times for `set` and `vibe-target`, with the due time after the set time and at most seven
days later. The lint for new registrations resolves the selected goal against the committed box. Verify the actual
Goals view and its roadmap as well.

Make the evidence visual. Lead with a short capture of the actual flow and a still fallback when there is an
interactive surface. Use a screenshot or plot from real measurements or first experiment evidence for other
runnable work. Label planning visuals as such. Serve or embed the media locally so the review works offline.
Cite external sources without loading their fonts, scripts or images. Keep large raw evidence out of Git.

## Put the same evidence on the track page

The track page is what Zach opens first; the report is one tab away. Whatever makes the report worth reading has
to be on the landing too.
WHY (Zach, 2026-11-28): "the track is not really looking as rich as I want ... your media rich report makes way
more sense than what I see when I see the homing agent." That box had three videos in its report, and a landing
with no replay, no overview and a headline of 0.

- **Saved runs.** Every run you render a video or plot from also gets a saved-run record (`bb-run/1`,
  `~/blackbox_agent/viewer/CONTRACT.md` §14) written by the box's own export and listed in the state's `playback`
  slice, with its video beside the record. Robotics boxes use the stock adapter
  (`~/blackbox_agent/adapters/robot_msgs/tools/render_run_video.py`). Save the winner, the baseline and at least
  one failed or refused run per failure kind, so the landing's replay shows how the losers fail.
- **Landing settings.** Give `site/nav.json` a `landing` block (CONTRACT §18.1): `overview` (three or four short
  items: what the track does, how a run is judged, what is winning and why), `progress_metrics` (the headline
  readings above), and `evidence.picker: true` once there are more than a handful of saved runs.
- **Look at it.** Build the site, open the landing and the dashboard's first tab, screenshot both and read them.
  The test: from that one screen, without clicking, can Zach tell what the track does and how it is doing? Put
  both screenshots at the top of the handoff next to the report link.
- **Prior context, first tab.** A track page must give the context on its own. Add a `Start here: context` dashboard,
  first in `order` (`analysis/context.md`, rendered into `site/analysis/`) with these sections:
  - the answer to Zach's open question in plain words;
  - where things stand, with file paths and shas;
  - the dated decisions that led here, each quoting his words with the daily-note line;
  - the open design forks.

  Add a `History` dashboard listing the chats that built the track and its ideas: date, account, what each decided.
  Each opens its condensed, redacted transcript in the stock reader (`~/ai_transcript_viewer_agent`). Lead the
  landing's `overview` with a `Start here` item that points to both.
  WHY (Zach, 2026-11-29, Hardware Interface track): "I go onto the track but its not clear to me the prior context",
  "I was hoping to see my old transcripts in the track", "generally I am just not seeing the context I want to see".
  It had a report and a grid, and none of the thinking that produced them.
- **The live-page link must open.** A private repo's README live-page line names its Cloudflare host
  (`<repo>.zacharyyamaoka.com`), never github.io. Before the handoff, check that the hosted URL answers. If it does
  not, say so plainly in the README line and the handoff, along with the blocker, and give the local
  `vt serve` link instead.
  WHY (Zach, 2026-11-29): "the landing page doesn't work". hardware_interface_agent was private, pointed at
  github.io, and its Pages runs never started because of Actions billing.

Put the same review in `analysis/new-track-report.md`, headed `# New Track Report`. Use the four H2 headings
**Success proposals**, **Prior art**, **Idea queue**, and **Sprint goals**. Include a repo-relative image, for example
`![First sprint and its checkpoints](../site/analysis/first-sprint.svg)`. This is the locally rendered report
under **Black box → Analysis**. Generate both forms together from the same content if that is easier to maintain.

Set `html: ../site/analysis/new-track-report.html` in the Markdown note's front matter. Open the row in
**Black box → Analysis** to see the HTML preview, switch to Markdown, or use **Open full page**. Register the
report in `sources/README.md` with links to both forms. The viewer also lists it under **References → Analysis reports**.
Keep `site/nav.json` for live workspaces. The onboarding check also accepts a valid legacy report workspace during
the transition. The direct HTML URL is `/box/<track-id>/analysis/new-track-report.html`.

After the early success and prior-art update, share the full idea queue and strategy, the three goals with your
pick, the current measurement or “unmeasured,” and the report link in chat. Start the first experiment immediately.
Add the run or concrete check to the report and mention it in your next update. Invite Zach to revisit the choices
in Analysis and send feedback while work continues. Record his feedback in `feedback/`, update the report with
the dated decision and apply the agreed change. Once a ruler is frozen, change it through the box's
new-version process even if its baseline remains unmeasured. Earlier scores keep their meaning.

## Tracked files and checks

| File | Contents |
|---|---|
| `README.md`, `AGENTS.md` | The track's purpose, dashboard, verification commands and the worker's operating agreement |
| `OBJECTIVES.md`, `specs/`, `ruler/`, `ledger.jsonl` | Selected spec and scorer plus the original measurement or known evidence gap |
| `REFERENCES.md`, `ideas.md`, `goals/` | The researched references, real idea queue and active goal that drive work |
| `status.json`, `feedback/` | Current status and later human decisions |
| `analysis/new-track-report.md`, `site/analysis/new-track-report.html` | The Analysis entry and rich review of how the initial choices were made |
| `site/nav.json` `landing`, the export's saved runs | What the track page shows first: overview, headline readings and the replay |

From the track folder, run `blackbox check` and `vt check --onboarding --json .`. The report check uses a
24-hour grace period from creation by default and checks for overdue reports when invoked. Require the track's
status to be `ready`. Verify the actual sources, idea queue and selected goal before calling onboarding complete.
Check the new row in `vt tree list` and that its `site_build`
reaches `built` in Preview's `tree.json`. Open Analysis and exercise the report from the actual track, including
local media. In Goals and Ideas, verify the selected sprint's due date and roadmap. Match its computed done
conditions to the report and clearly label any separate evidence check. Resolve problems for that goal and its
roadmap in `goals.problems` from `/box/<track-id>/data/state.json`. Commit the track, use the private GitHub
workflow and link it from the vault hub note. The local report
and first experiment can proceed while remote access is unavailable.

Use the standing permissions for this work. Robotics tracks assemble the stock `robot_*` packages using
`~/robot_sdk/skill/SKILL.md`. Keep work inside the new box, its hub note and the tree operations in `vt`.
