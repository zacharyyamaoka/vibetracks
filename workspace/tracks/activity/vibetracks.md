---
vibe-track: activity
vibe-id: vibetracks
vibe-title: Vibe Tracks
vibe-status: running
vibe-priority: 10
vibe-project: vibetracks
vibe-sessions:
  branches: [claude/vibetracks-*, claude/vibe-tracks-*, claude/kincal-track]
  cwds: ["/home/bam/vibetracks*"]
  titles: [vibe tracks, vibetracks, vibe-tracks]
# Codex audit rounds of this track (the track page's Auditor tab; vibetracks/home/detail.py).
vibe-audits: ["/home/bam/vibetracks/reports/media/audits/*.md"]
# The repo's own plan (Project.vibetrack + features/VT-*.md) as this track's roadmap: the `features` projector
# (vibetracks/roadmap/projector/features.py) reads the checkout the sources key names (default the main clone).
vibe-roadmap:
  projector: features
  sources: {features_project_dir: vibetracks_project_dir}
# The feature tree (docs/peps/0007; the track page's Spec tab): these suites' checks, linked to features/VT-*.md by
# @proves / proves:VT-0xx / PROVES markers, run by `python3 -m vibetracks spec run`. The suites listed here are the
# only ones the page's Re-run can start (vt serve's act/rerun); a suite names a runner, never a command.
vibe-spec:
  features: Project.vibetrack
  suites:
    python: {runner: unittest, start: tests, title: Python tests}
    storybook: {runner: vitest, dir: storybook, project: storybook, env: {VITE_VT_SB_DATA: synthetic}, title: Storybook play tests}
    browser: {runner: harness, files: [tests/browser/views_capabilities.mjs, tests/browser/one_view_per_pick.mjs, tests/browser/installed_page_charts.mjs, tests/browser/export_as_share.mjs], title: Browser harnesses, timeout_s: 2400}
# The spec runs as a vt-kpi/1 producer (docs/peps/0005): checks_passing and its drill-down to the failing checks.
vibe-kpi: /home/bam/.local/share/vibetracks/spec/vibetracks
---

# Vibe Tracks (home row)

A home-only note (`vibe-track: activity`): this repo's own work (the dashboard, roadmap, remote and home lanes). No
loop and no KPI adapter, so its row says what its sessions do and nothing else. Its roadmap is the repo's own feature
notes (`features/`), grouped under the five areas plus Data / Backend and Multi-machine (`Project.vibetrack`).
