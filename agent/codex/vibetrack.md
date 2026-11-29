---
description: Make a new Vibe Tracks track (a black-box agent repo) for X, or work an existing track
argument-hint: [new track for X | track id]
---

## Track request

$ARGUMENTS

Start with the request above, the chat turns and attachments visible in this session, and workspace instructions.
Read the canonical Vibe Tracks skill and checklist before you create or work a track. Look up other referenced
context through authorized sources and record any gaps.

    ~/vibetracks/agent/claude/vibetrack/SKILL.md
    ~/vibetracks/agent/claude/vibetrack/references/new-track.md

If the request is just a registered track ID, follow the skill’s onboarding check before choosing the work path.
Resume unfinished setup in the existing checkout and keep the scope of any requested briefing or one-off task.

An explicit briefing, one-off task, setup-only request or review-first request takes precedence over the default workflow below.

For a new track, check the vault (including Sources), existing tracks and online primary sources. If this repeats
an earlier new-track request for an unfinished registration, complete that track's setup in place. Use `vt create`
to scaffold a track that needs a new registration; it also finds or makes the track's vault hub note,
`~/zach_brain/AGENT - <name>.md` (for an existing track: `python3 -m vibetracks.core.agent_note <box>` from
`~/vibetracks`). Fill and link it as the checklist's **The AGENT note** says, never overwriting an existing note. Before freezing the ruler, post three measurable success
proposals with hard gates, five sources with specific lessons, and your choice in chat. Keep working unless Zach
asked to review first. Seed and share at least ten experiments with the reason for their order. Offer three
first-sprint goals, choose one of at most a week, and start the work. Commit the media-rich New Track Report and
its Analysis note, and put the same evidence on the track page (saved-run replay, overview, a headline reading
that can move). Save the original request, its source and binding follow-ups in the track spec. Link the
evidence and decisions from the track's `AGENTS.md`. Use the checklist's worker brief when delegating so a
worker can start in a fresh chat.

Follow the checklist's **Continue after kickoff** section in this same session. Own the first sprint and
subsequent milestones through verified track success. A completed report or first run is a progress update.
Honor any explicit request to stop at setup or review.

For an existing track, follow the skill's `vt bind` flow and read its `AGENTS.md` and `OBJECTIVES.md` first. For a
legacy note-form track use `vt brief <track>`. Every report you write for a track's work also gets an entry in that box's Analysis
(the Blackbox skill's "Add an Analysis report"), wherever the code or the report file lives; check the row in
Black box → Analysis before handing over.
