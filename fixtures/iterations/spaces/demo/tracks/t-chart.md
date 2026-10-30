---
vibe-track: 1
vibe-id: t-chart
vibe-title: Score chart
vibe-priority: 1
vibe-goal: Every iteration on one chart, drawn in under 250 ms
vibe-kpi:
- producers/app
- producers/rig
vibe-objective:
  kpis:
  - {id: chart_ms, weight: 1, direction: minimize}
vibe-spec:
  repo: github.com/example/chart
  branch: main
  suites:
    unit: {runner: unittest, start: tests, title: Unit tests}
---

# Score chart

A synthetic track for black-box design (PEP 0019): its spec items are verified by tests and KPIs, feedback became some
of them, and its iterations come from commits on main, a bench rig and a declared lane candidate.
