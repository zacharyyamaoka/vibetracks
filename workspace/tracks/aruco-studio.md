---
vibe-track: activity
vibe-id: aruco-studio
vibe-title: ArUco Studio
vibe-status: running
vibe-priority: 5
vibe-project: ArUco Studio
vibe-kpi: /home/bam/.local/share/aruco_studio_bench/kpi
vibe-loop-files: [~/.local/share/aruco_studio_bench/kpi/kpi_series.jsonl]
vibe-sessions:
  branches: [lane/os-*]
  cwds: [/home/bam/aruco-studio]
  titles: [aruco studio, arucostudio]
---

# ArUco Studio

The online ArUco Studio (arucostudio.com) and its Fusion add-in. Its first KPI is how long a CAD feature takes to
compute. Zach, Oct 20: "It's really frustrating when it takes a while... so performance matters. This is a KPI that
can apply to basically all the CAD features we eventually make."

`feature_compute_ms` (level 0, lower is better) is the slowest golden case's warm p95. The headline is
`web_api.plan` in the browser's worker, which is what the panel waits for. The median sits beside it at level 1
(`feature_compute_ms_p50`). The point is hollow when Pyodide in Node stood in for an unmeasured browser. Slices
carry `feature` (`aruco_extrude` today), `host` (cpython, pyodide-node, browser, fusion), `phase` (cold or warm; for
Fusion, the add-in's op), `marker_type`, `layout`, `profile_kind`, `method` (inkjet or print3d), `call` and, for
Fusion only, `part` (core or fusion), so the slow half shows. A host that was not measured is a null point, never 0.
The 100 ms line marks "feels instant". It is a suggestion, not a gate.

The producer is aruco-studio's `web/scripts/bench-feature.mjs`, with `tools/bench_feature.py` as its CPython host.
It writes `~/.local/share/aruco_studio_bench/kpi` (vt-kpi/1, docs/peps/0005). Fusion's own timings come in with
`--fusion perf.jsonl`, copied from `%USERPROFILE%\CADExporter\_aruco_perf\perf.jsonl` on the Windows box.

A home-only note (`vibe-track: activity`): a work track needs an adapter, and these KPIs come straight from the
producer directory.
