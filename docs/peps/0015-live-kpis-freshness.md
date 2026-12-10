---
type: decision
id: "0015"
title: "Live KPIs: today's running value, producer freshness, charts read like a system monitor"
package: vibetracks
status: proposed
date: 2026-10-28
tags: [decision]
---

# 0015 — Live KPIs: today's running value, producer freshness, charts read like a system monitor

- **Status:** proposed 2026-10-28; built on a lane from `claude/vibetracks-contracts` @ 2b4b600, not merged. §2.2's stale
  need is replaced by PEP 0016's stale issue (the same rule, an issue's lifecycle; PEP 0016 §4).
- **Source:** Zach, 2026-10-28, on ClaudeParty's track page (verbatim): "I don't like these chart designs at all the X
  axis etc are not clear I already gave that feedback, but also the data is now stale!!!!. These graphs should feel like
  system monitor in that sense that they are like real time" and "why are the KPIs here not automatically updating?"
- **Builds on:** 0005 (vt-kpi/1), 0011 (P6: views only read bundles; §2.2 which points count), 0013 (the seam to
  data-ui), 0014 (the Overview landing and the focused drill-in).
- **Evidence:** `reports/media/vibetracks-live-kpis-2026-10-28/index.html` (main checkout; real data, not in git).

## 1. Diagnosis

The pipeline was already live (vt serve ticks, the page polls every 10 s). Two things made it look dead:

1. **Today never reached the bundle.** ClaudeParty's producers write every 15 min, but `kpi_series.jsonl` held only
   finished UTC days, so the newest point was always yesterday's.
2. **A dead producer looked like a quiet one.** Native parity was last written by a hand-run converter on Oct 25 and
   nothing said so.

And the hero chart's x was the reading's order (1, 2, 3), with no time on it.

## 2. The contract (additive; no breaking change)

### 2.1 The running value (vt-kpi-point/1)

- A point with `labels.partial: true` (status `estimate`) and `labels.as_of: <RFC 3339>` is today's running value. The
  producer appends a new line each update.
- **The last line for a kpi+t wins** where a partial line is involved: for a key (kpi, instant, slice, role) with any
  partial line, only the last line of the key stays (`rules.settle`, applied when vt state reads a folder; the page's
  `VT.live.settle` is the same rule). A finished measured line for the day replaces its partial. Keys without a partial
  line are untouched, duplicates and all, so no existing track changes.
- `latest` (kpis[], lines[], summary.headline) is still the newest counted point; when it is the running value it
  carries `partial: true` and `as_of`. **Change, best, trend, delta_7d and improving are computed over finished points
  only:** a running day is not comparable with finished days.

### 2.2 Freshness (vt-kpi-catalog/1, vt-state-track/1)

- `cadence_s` (optional, > 0) on the catalog or on a KPI: how often the producer is expected to write.
- File modification times are never read (the schemas' rule). A folder's **last write** is the newest of its points'
  `t` and `labels.as_of`, its runs' and needs' `t`; under `unit_of_iteration: day` a point stamped at midnight counts as
  written when its day ended (capped at now), since a finished day is written after it ends.
- **Freshness:** with a cadence c, `late` past min(2c, c + 2 h) and `stale` past min(6c, c + 12 h) since the last
  write; without a cadence but under `unit_of_iteration: day`, `stale` past 36 h; otherwise `unknown` (a run-driven
  bench has no pace to break, and calling it stale would be a guess). WHY the caps: with 6c alone a producer that
  declares "daily" would read fresh for six days while one that declares nothing is stale at 36 h.
- The track file gains `producers: [{folder, title, last_write, cadence_s, expect, freshness}]` and each kpis[] row
  `fresh: {last_write, cadence_s, state}` (the KPI's own when it declares cadence_s, else its folder's).
- **Superseded by PEP 0016 §4** (a stale producer is a built-in issue of kind `stale`, id `stale-<folder slug>`). Was:
  **a stale producer is a core need on the track**, so it is visible and queueable like any need: id
  `stale-<folder slug>[-<kpi>]-<date of last write>` (a new staleness after an ack is a new need), ask in plain words,
  e.g. "ClaudeParty native parity hasn't updated since Oct 23 (expected daily)", no default, counted in waiting.
- The export allowlist carries `partial`, `as_of`, `fresh` and `producers` (host-local folders stay out, as their KPI
  rows' folders do).

## 3. The page: a KPI read like a system monitor (`static/kpi-live.js`, `<vt-kpi-live>`)

- **Where:** the Overview's hero (in place of data-ui's chart view, whose x was the reading's order) and the top of the
  drill-in (the run-order chart with gates and lanes follows under "Every reading").
- **The x axis is real time ending at now:** hours under two days (a midnight names its day), day names under two
  weeks, dates beyond; a "now" line at the right. A per-day KPI is drawn in UTC days, as its producer counts them, and
  the caption says so (a day stamped 00:00Z is never shown as the previous evening in Vancouver).
- **Ranges** 1 h · 24 h · 7 d · 30 d · All, relative to now; default 7 d, or 24 h for a sub-daily series (three or more
  finished readings in the last 24 h; never inferred from the write cadence, since a per-day KPI written every 15 min is
  still one reading a day). A sub-daily series is a filled live strip.
- **The running value** is hollow at the end of a dashed segment from the last finished reading, labelled "today so far
  · as of HH:MM"; a row says "today so far" under its number; the drill-in says its 7-day change is over finished days.
- **"updated N ago"** on every KPI (the hero, the drill-in, each row), from vt state's freshness, ticking every second
  client-side without a redraw. Amber words and a faint amber shade from the last write to now only when vt state says
  late or stale; nothing is coloured otherwise (the calm-UI rule).
- **The y axis** names its unit and starts at zero for counts and durations; a share stays within 0-100 %.
- **Hover:** a crosshair with the exact value, its unit and its time (or its UTC day).
- **Redraws in place** on the 10 s poll: one ECharts instance, no animation, the range kept per KPI, the now line moved
  every 30 s.

## 4. Why these options (criteria first)

| # | Criterion | Weight |
|---|---|---|
| C1 | Reads as live: today's value and the time since the last write on screen, the x axis in time to now | 35 |
| C2 | Truthful (P6): vt state decides partial and freshness; a running day never passes for a finished one | 25 |
| C3 | Additive: every existing producer, track file and export unchanged unless it opts in | 20 |
| C4 | The existing chart stack, no new library | 20 |

| Option | C1 | C2 | C3 | C4 | Total |
|---|---|---|---|---|---|
| **A. partial point + vt state freshness + an ECharts live chart** | 5 | 5 | 5 | 4 | **96** |
| B. data-ui's chart view with a temporal x (Vega-Lite) | 3 | 5 | 5 | 5 | 80 |
| C. file mtimes for freshness | 4 | 2 | 4 | 5 | 70 |

B lacks a host-controlled range, a moving now line, and an in-place redraw of one embedded view (gap G-21, filed); the
live chart uses ECharts, already vendored for the drill-in (PEP 0005). C contradicts the schemas ("file modification
times are never read") and calls a copied or synced file fresh.

## 5. Checks

- `tests/test_kpi_live.py`: settle, the running latest end to end, change over finished points, freshness (cadence,
  daily caps, the day-bucket rule, unknown), the stale need (words, ack, waiting), schemas, export. Mutation-tested.
- `storybook/stories/patterns/KpiLive.stories.js`: partial point, late (and the age ticking without a redraw), stale,
  the sub-daily strip, the axis at each range (the labels ECharts laid out), a range click and a poll that keeps the
  instance.

## 6. Gaps

| id | gap | here |
|---|---|---|
| G-21 | A live time chart: a host-set x range relative to now, a moving now rule, in-place data updates | `<vt-kpi-live>` (ECharts) |
| Q-1 | A producer that is meant to be periodic must declare it (`cadence_s`, or `unit_of_iteration: day`) to be judged | native parity's converter declares none today, so it reads "unknown", not stale |
