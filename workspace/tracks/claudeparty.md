---
vibe-track: activity
vibe-id: claudeparty
vibe-title: ClaudeParty
vibe-status: running
vibe-priority: 5
vibe-project: ClaudeParty
vibe-kpi: [/home/bam/claude-hub/docs/parity/linux, /home/bam/claude-hub/docs/parity/macos, /home/bam/claude-hub/docs/parity/windows, /home/bam/claude-hub/docs/kpi/palette-speed, /home/bam/.local/share/claudeparty/timings/kpi]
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

The live timings (`Live timings`, their own group on the track page) are how long ClaudeParty's real actions take on
this machine, as Zach uses it. Zach, Oct 27: "it would be great if have a thing that is kinda in the background
measuring how long the real actions are taking putting them in a dataset and the vibetracks can see it and I can see
like a distribution histogram for how long things actually are taking! And then maybe like a line chart of the median
... or the p95 value". Per action (`open_chat`, `new_chat`, `palette_archive`, each move step such as
`move_opened_carried`, ...), `<action>_ms` is one chart with a p50 and a p95 line over a rolling 7-day window, one
point a day, and on its page the window's histogram (`hist`); `<action>_ms_p50` and `<action>_ms_p95` are the same
two numbers as KPIs of their own, for a gate or a done-when. Lower is better.

The producer is claude-hub's hub itself (`lib/200x/liveTimings.js`): every timed line it logs is one sample in
`~/.local/share/claudeparty/timings/samples.jsonl` (outside git), the move journal's steps are read into it, and
the hub rebuilds `~/.local/share/claudeparty/timings/kpi/` (vt-kpi/1, `bin/claudeparty-timings.js build`) in the
background. The samples from before it existed were backfilled from server.log, each timed by the Desktop's own log
line for that session (`bin/claudeparty-timings.js backfill`). The folder says `"activity": false`: a point there
means ClaudeParty was used, not that anyone worked on it, so it never keeps this track working. This machine only.

A home-only note (`vibe-track: activity`): a work track needs an adapter, and these KPIs come straight from the
producer directories.
