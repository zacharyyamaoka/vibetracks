---
vibe-track: 1
vibe-id: t-claim
vibe-title: Claim fixture
vibe-parent: fixture-robotics
vibe-priority: 7
vibe-stall-hours: 24
vibe-goal: Hold the success floor
vibe-done-when:
- gate:gate.success_floor
vibe-kpi:
- producers/syn
vibe-readme: tracks/t-claim/README.md
vibe-tabs:
- title: Wave notes
  path: tracks/t-claim/wave-notes.html
vibe-reports:
- tracks/t-claim/reports/*.html
vibe-sessions:
  branches:
  - claude/t-claim-*
  - vt/t-claim-*
---

# Claim fixture

The claim fixture: a frozen bench folder, claims that are checked, and audit rounds as claims.
