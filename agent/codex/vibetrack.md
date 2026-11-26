---
description: Make a new Vibe Tracks track (a black-box agent repo) for X, or work an existing track
argument-hint: [new track for X | track id]
---

## Track request

$ARGUMENTS

Start with the request above and any relevant chat history available in this session. Read the canonical Vibe
Tracks skill and checklist before you create or work a track.

    ~/vibetracks/agent/claude/vibetrack/SKILL.md
    ~/vibetracks/agent/claude/vibetrack/references/new-track.md

For a new track, get the request and relevant history, check the vault (including Sources), existing tracks and
online primary sources. Use `vt create` to scaffold it. Before freezing the ruler, post three measurable success
proposals with hard gates, five sources with specific lessons, and your choice in chat. Keep working unless Zach
asked to review first. Seed and share at least ten experiments with the reason for their order. Offer three
first-sprint goals, choose one of at most a week, and start the work. Commit the media-rich New Track Report and
its Analysis note. Save the original request and its source in the track, and make the evidence and decisions
findable from its `AGENTS.md` so another worker can continue with only the track and a scoped brief.

For an existing track, follow the skill's `vt bind` flow and read its `AGENTS.md` and `OBJECTIVES.md` first. For a
legacy note-form track use `vt brief <track>`.
