---
type: decision
id: "0008"
title: "The sidebar is a Notion-style tree, and a project is its top-level row"
package: vibetracks
status: accepted
date: 2026-10-16
tags: [decision]
---

# 0008 — The sidebar is a Notion-style tree, and a project is its top-level row

- **Status:** accepted 2026-10-16. Zach: "yes let's start with v1 for now", merging with the feature tree (0007).
- **Superseded 2026-10-25** by [PEP 0011 §14](0011-file-contracts.md) (Zach: "lets just have one concept. that of a track.
  tracks can have children tracks"): a top-level track is a tree row like any other; there is no project row, page
  or memory. The Notion row below (one slot for the dot and the chevron) stands; a leaf has no chevron since Oct 25.
- **Builds on:** [0002](0002-claude-sidebar-codex-projects.md) (Claude Code's sidebar language) and [0005](0005-runs-in-kpis-out.md) (nesting with `vibe-parent`).

## Why

- Zach, Oct 16: "we are kinda unifying it now though, to basically just have a Track... perhaps we call the top-level tracks 'projects'."
- "It became hard to click to open vs click to fold/unfold. I think Notion has the solution: on hover the chevron shows as a button... instead of an icon we show the status thing."
- The same morning, the project header's inline rename broke: an unclosed `<div>` pulled the project's track tree into the 26 px header row.

## Decision

1. **Every row is the same row.** The status dot sits in the leading slot. On hover or focus a chevron button replaces it in the same slot, and only the chevron folds. The title opens.
   - `···` holds the actions that work today: Rename, Open in Clank, Copy note path.
   - Every row can unfold, as in Notion. One with nothing below it says "No sub-tracks".
   - Rows keep Claude Code's 26 px height and 13 px type.
2. **V1: a project renders as a top-level row with a track's anatomy.**
   - Its dot is the worst own state of its tracks, and its tooltip says "rolled up from N tracks". Attention rolls up; KPIs do not.
   - Its title opens the project page.
   - The "N folders" label is gone.
   - This is a view mapping only: projects are still `workspace/projects/*.vibetrack` descriptors. Making a project a top-level track note is a later, separate change.
3. **V2 (projects as quiet section headers) and V3 (V1 plus a "Needs you" shelf)** stay behind the temporary bottom-right switcher for comparison. V1 is the default.
4. **The tree stays the home's own vanilla component.**
   - react-arborist adds about 99 KB gzipped, needs a build step, and remounts on the 10 s refresh.
   - Web Awesome's tree hides its expand button in shadow DOM.
   - Drag-to-reparent waits for a fenced `vibe-parent` write.

## Retired checks

Zach, Oct 16: "you can retire those broken checks". These frozen `tests/browser/home_b2.py` checks asserted the old project header:

- "group headers 12 px text-muted"
- "each project header shows its folder count"
- "BAM Robotics has 3 folders"
- "clicking a project header collapses and restores it"

Each is replaced by a comment pointing here. The new behaviour is measured by `tests/browser/home_sidebar_notion.py`. In `tests/browser/home_nested.py`, a sub-track's `aria-level` moves down by one, because the project row is now level 1.
