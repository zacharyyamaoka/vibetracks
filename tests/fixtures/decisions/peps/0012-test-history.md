# 0012 — Test history: a History view on the Spec tab, a Commits tab on parent tracks, main-green as the headline

- **Status:** proposed 2026-10-25, built on lanes `vt/vibetracks-test-history-producer` and `-views`; final at merge.
- **Source:** Zach, 2026-10-25, picking V1 + V4 + V2 from the ten-proposal gallery `reports/media/vibetracks-test-tracking-proposals-2026-10-25/` (not in git); research note "How Big Projects Track Passing Tests — CI Pipelines, Dashboards and Practice (2026-10-25)".
- **Contract owner:** the Vibe Tracks dispatcher accepted the seven contract items with the conditions in §6.

Zach's pick, 2026-10-25 (from the 10-proposal gallery `reports/media/vibetracks-test-tracking-proposals-2026-10-25/`):
> "Lets add v1 … can be there on The Spec. We can also have the v4 commit ledger. If we already tracking the commits then that is just a view over that data. And we can also have v2 as a KPI. 100% we likely want to be working towards like 100% green at all times."

Earlier the same day: "Commits is an interesting thing to keep on the x axis … making it the atomic commit, easy to identify if there was an exact point where things started to go badly." Merge gate: **held** (no proposal blocks a landing).

Architecture: `claude/vibetracks-contracts` (PEPs 0010/0011). Producers and `vt state` compute; views only display the bundle.

## 1. (body cut for the fixture)
