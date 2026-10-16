---
vibe-track: feature
vibe-id: VT-024
vibe-status: review
vibe-description: 'Nested tracks: vibe-parent at any depth, a Storybook-style tree in the sidebar and Rows, parents roll up their subtree''s worst state.'
vibe-areas:
- home
vibe-depends-on:
- '[[VT-018 - Display button with Rows, Table, Board and Cards]]'
vibe-priority: low
vibe-evidence:
- 'tests/test_home_nested_tracks.py (15 tests: parse, depth-3 tree, unknown parent, cycles, roll-up, groups, deployments, the track page)'
- 'tests/browser/home_nested.py (58 checks at 1440 and 390 px on the synthetic nested workspace)'
- 'storybook/stories/patterns/SidebarTree.stories.js (Patterns/Sidebar tree: 6 states with play tests)'
- '/home/bam/vibetracks/reports/media/vibetracks-linear-proposals-2026-10-06/index.html'
vibe-origin:
- '/home/bam/vibetracks/reports/media/vibetracks-linear-proposals-2026-10-06/index.html (#5 project -> track -> sub-track)'
- 'vault: PROJECT - Vibe Tracks > 2 Home page > Open'
- 'Zach, Oct 14: "tracks should be able to have tracks nested within them!!! ... (I guess you can see how like storybook did it...)"'
- 'docs/peps/0005-runs-in-kpis-out.md, "Nested tracks"'
---

# Sub-track roll-up rows

Linear's initiatives roll up project -> track -> sub-track. Decided in docs/peps/0005 ("Nested tracks"): a sub-track
is a track. Its note says `vibe-parent: <track id>`, at any depth, and there is no separate folder concept.

## What was built

- **Data** (`vibetracks/home/compose.py`):
  - `resolve_tree` checks every parent. A parent id that no track has is refused, and so is every track on a cycle.
    The problem names the note, and the track falls back to top level.
  - `nest` adds `tree` (parent, children, ancestors, depth, group) and `rollup` to every track document. The roll-up
    is the worst state of the subtree, which track it comes from, and the summed counts.
  - A group is a parent with nothing of its own: no adapter, no `vibe-kpi`, no session rule and no loop file. A
    group's own state is left out of its roll-up, and groups are left out of the project's health counts.
  - A child with no project takes its parent's. A child in a different project is refused.
  - `vibe-children` deployments are unchanged.
- **Sidebar**: an ARIA tree that steps 14 px in per level.
  - A parent's caret sits beside its name: it shows on hover and while folded, like a project header.
  - ← and → fold and unfold the focused row; ↑ and ↓ move between rows.
  - A group shows a folder glyph, with its subtree's dot as a badge.
  - The fold is remembered per viewer (`VT.S.tree`), so it survives the poll and a reload.
- **Rows and Table** draw sub-tracks nested under their parent and foldable. **Board and Cards** show only
  top-level tracks: each sits in its subtree's state and carries a "N sub-tracks" chip.
- **Track page**:
  - The breadcrumb walks the ancestry: Home / project / … / track.
  - A refused `vibe-parent` shows a banner that names the note.
  - Overview ends with a "Sub-tracks" table: the direct children, each with its L0 KPI and its subtree's state.

## Open

- The first real nested track arrives with lane K's `workspace/tracks/ruckig.md` (`vibe-parent: rig`).
- `tests/browser/home_b2.py` checks that each sidebar dot matches the track's own state. Once a real parent rolls up
  a worse child, that frozen check will disagree with the rolled-up dot the PEP asks for.

## Where it came from

- /home/bam/vibetracks/reports/media/vibetracks-linear-proposals-2026-10-06/index.html (#5 project -> track -> sub-track)
- vault: PROJECT - Vibe Tracks > 2 Home page > Open
