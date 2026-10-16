---
vibe-track: activity
vibe-id: ruckig
vibe-title: Trajectory Generation (bam_ruckig)
vibe-status: running
vibe-priority: 7
vibe-parent: rig
vibe-project: BAM Robotics
vibe-kpi: ruckig-history:/home/bam/.local/share/bam_ruckig_bench/history.jsonl
vibe-stall-hours: 72
vibe-loop-files: [~/.local/share/bam_ruckig_bench/history.jsonl]
vibe-sessions:
  branches: [claude/trajectory-planner-ruckig-*, claude/bam-ruckig-*]
  cwds: [/home/bam/bam_ruckig]
  titles: [ruckig, trajectory generation]
---

# Trajectory Generation (bam_ruckig)

Our own Ruckig-compatible trajectory generator, measured against Ruckig Pro by its ruler: every run of `~/.local/share/bam_ruckig_bench/history.jsonl` is a point, the quick tier hollow and the full tier filled. The headline is the typical waypoint trajectory length against Pro, driven by waypoint and point-to-point planning time against Pro; each KPI's gate is the bench's own (Pro = 1.0). A home-only note (`vibe-track: activity`: a work track needs an adapter): the KPIs come straight from the history file through the `ruckig-history` importer (docs/peps/0005).
