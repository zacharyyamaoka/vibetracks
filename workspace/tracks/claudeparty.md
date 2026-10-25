---
vibe-track: activity
vibe-id: claudeparty
vibe-title: ClaudeParty
vibe-status: running
vibe-priority: 5
vibe-project: ClaudeParty
vibe-kpi: [/home/bam/claude-hub/docs/parity/linux, /home/bam/claude-hub/docs/parity/macos, /home/bam/claude-hub/docs/parity/windows, /home/bam/claude-hub/docs/kpi/palette-speed]
vibe-loop-files: [/home/bam/claude-hub/docs/parity/linux/kpi_series.jsonl, /home/bam/claude-hub/docs/parity/macos/kpi_series.jsonl, /home/bam/claude-hub/docs/parity/windows/kpi_series.jsonl, /home/bam/claude-hub/docs/kpi/palette-speed/kpi_series.jsonl]
vibe-sessions:
  branches: [claudeparty/*, polish/*]
  cwds: [/home/bam/claude-hub]
  titles: [claudeparty, claude party, claude hub]
---

# ClaudeParty

One sidebar for every Claude account's sessions (claude-hub). Its first KPI is how closely it looks like Claude's own
sidebar. Zach, Oct 23: "if we have a vibe track for Claude Party, that should definitely be one of our KPIs, which
is basically like pixel matching from that comparison test" - and, the same day, "we can like spec what good looks
like once and then the agents can build it on linux, windows and mac.. so we should have separate KPI tracks for
those!"

`native_parity_linux`, `native_parity_macos` and `native_parity_windows` (level 0, higher is better, 0-100) are one
measure on three platforms: the regions of claude-hub's `docs/native-parity.yaml` (one spec for every platform)
scored against that platform's native reference capture. They share `family: native_parity` and a `platform`
dimension, so one chart can draw the three as lines. A match region scores the share of its pixels within tolerance;
a structure region the F1 of where the ink is; ignore regions (per-account nav rows, the window's own chrome) are not
scored. A point's labels say the Desktop version of its reference and which regions failed their gate.

The producer is claude-hub's `npm run parity` (`test/sidebar/native_parity.js`). Each platform writes its own
`docs/parity/<platform>/` (vt-kpi/1, docs/peps/0005), committed from the machine that ran it; the paths here are
the main checkout's, so a lane's points show once they are merged. macOS and Windows have no point until their
agents run it.

`command_ms` (level 0, lower is better, ms) is how long a ⋯ command takes on a running Desktop. Zach, Oct 25: "Can
you make the ctrl K commands even faster? ideally they are like instant... Please set up a KPI for like time for
command to run". It is the p50 over every run of Archive, Unarchive, Archive 2, Unarchive 2 and Rename, with the chat on
screen and not on screen, measured from the click in the sidebar's menu to the command proven done (the store, or the
Desktop's own log line) and the card back. `command_ms_p90` is the same runs' p90. The level-1 `command_ms_<command>_<case>`
KPIs share `family: command_ms` and a `command` and `case` dimension, the closed-Desktop case (a store edit) included;
a point's labels carry its p90 and how many runs were proven done.

The producer is claude-hub's `npm run kpi:palette` (`test/sidebar/kpi_palette.js`, 10 runs per command and case), in
the sandbox with fake Desktops that save and switch with the real Desktop's measured lags. It writes
`docs/kpi/palette-speed/` (vt-kpi/1); as with parity, the path is the main checkout's.

A home-only note (`vibe-track: activity`): a work track needs an adapter, and these KPIs come straight from the
producer directories.
