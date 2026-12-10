---
type: decision
id: "0014"
title: "The Overview is a landing page: a KPI layout in the note, one data-ui dashboard, a focused drill-in"
package: vibetracks
status: proposed
date: 2026-10-27
tags: [decision]
---

# 0014 — The Overview is a landing page: a KPI layout in the note, one data-ui dashboard, a focused drill-in

- **Status:** proposed 2026-10-27; built on lane `claude/vibetracks-overview-landing`, not merged. Three landing
  variants behind the temporary Prototype drop-down for Zach's pick (§6).
- **Amended 2026-10-29 (PEP 0011 §16):** no agent edit is a proposal any more, so wherever this text says an agent's
  layout is a proposal (§2.1, §2.2 `kpi_layout_proposals`, the Proposals banner and its Preview, Accept and Reject),
  read: an agent's `vt set <track> vibe-kpi-layout` is applied to the note like a person's and arrives as `kpi_layout`.
  vt state writes no `kpi_layout_proposals`. Removed from the page and the stories on 2026-10-29 (§9): an older vt
  state's proposal is never drawn or offered, its reason a title.
- **Amended 2026-10-29 (§9, still while read):** nothing is drawn between the KPIs header and the dashboard; a push
  feeds the dashboard's panels in place instead of loading it again; a KPI row's height never depends on what this pass
  says. Zach: "I don't like this proposed this appearing here and pushing down everything and it doesn't even work.."
  and "I don't like how the dashboard kinda like random shifts and moves.. its strange..." 
- **Amended 2026-11-25 (§9.1, the whole page, live; vibetracks.1 and vibetracks.2):** the page keeps the reader's place
  across its whole re-render, the head's state line and the hero's answers keep their height, the claims beside the
  dashboard scroll in their own column, and an older bundle's proposal reads "1 superseded proposal" in the KPIs
  header (no Accept). Measured on a live `vt serve`, 60 s: `tests/browser/still_while_read.mjs`.
- **Source:** Zach, 2026-10-27, on ClaudeParty's Overview (verbatim): "these README's are like really really dense text
  that I cannot read anything at a glance. They should instead be like media rich, using headers, etc. so I can at a
  glance quickly get a sense for what is going on... The overview page should really almost feel like a landing page.
  Ok the KPIs the issue is that there are way to many of them here for me to see. I feel like right now I kinda want to
  organize them into the row view, with a spark line. and then I want the option to like re order them. from like the
  important KPIs to the ones that are not as important. at a glance I kinda want to be able to see like the important
  KPIs at the top. For Claude Party for me like the #1 KPI is blocked agent minutes. [...] I don't like the drill in how
  it shows the charts for all of the other charts... like I feel the drill in should really focus on just that one and
  help me add more information there. Yes I also need to add like grouping and headers and sub headers to organize the
  KPIs. thats called adding hierakey!!!" And: "How do I do progressive disclosure here? I don't feel the need to make a
  child track... Should AI just make these dashboards for us? Well I feel this entire overview page is almost just like
  1 dataui dashboard...."
- **Builds on:** 0011 (P6: views only read bundles; every agent edit is a proposal), 0012 (the Tests group), 0013 (the
  seam to data-ui: datasets and .base files Vibe Tracks owns, the kit vendored whole and never patched).
- **Evidence:** `reports/media/vibetracks-overview-landing-2026-10-27/index.html` (main checkout; real data, not in git).

## 1. Decision

1. **A track arranges its own KPIs in its note, with no child tracks:** `vibe-kpi-layout` (vt-track/1, additive):
   ordered groups, each with a header, an optional note and optional sub-groups (one level), listing KPI ids in
   importance order. The first `hero` KPIs (default 1, at most 2) are drawn large. A KPI no group lists is shown in a
   folded **Other**, so nothing hides silently. An id no producer of the track writes yet is a row that says **"not
   measured yet"**, never 0.
2. **vt state resolves it; the page only draws it (P6).** The track file carries `kpi_layout` (the layout resolved
   against the track's `kpis[]`: groups with keys, entries marked `missing`, Other by vt state's group then by producer,
   problems such as a KPI listed twice) only when the note declares one, so every other track file stays byte for byte
   what it was. A note without one is arranged as the classic head is (`dataui.js defaultLayout`: the headline large,
   its own L0 and L1 KPIs in one group, each vt state group its own, level 2 in Other): a reshaping the page already did
   (PEP 0013 §2.2), never a ranking.
3. **The Overview is a landing page, top to bottom:** the hero (the README's lead paragraph, vt state's word and its
   three answers: moving, improving, waiting), the KPIs (§3), then the README, then Define, destination, gates, memory
   and sub-tracks in docs/VIEWS.md's order. It replaces Oct 14's order (README first).
4. **The KPI part is one stock `<data-dashboard>`** (data-ui CONTRACT §17) over two datasets the page builds from the
   bundle, placed by a `.base` Vibe Tracks owns (`static/track-overview.base`). Two views are Vibe Tracks' own,
   registered through data-ui's public `registerView` (CONTRACT §1), because no data-ui view folds a hierarchy of KPIs
   or drags rows between groups: `vt-kpi-hero` (data-ui's own kpi view for the number and chart view for the history)
   and `vt-kpi-groups` (rows, or V2's cards, drawn with data-ui's `valueHtml`, `fmtNum`, `<data-sparkline>` and
   `<data-kpi>`). The README and the parts with verbs stay Vibe Tracks' own (PEP 0013 §1.4), after the dashboard: a
   dashboard text panel has no images, media or sanitised HTML, and a panel cannot host a verb (gaps G-19, §8).
5. **A person rearranges by dragging; an agent proposes.** A drop (or a row's ⋯ menu, or Alt+↑/↓) writes the note's
   `vibe-kpi-layout` through vt serve's existing `act/set`, a person's edit the writer host applies. Where the bundle
   grants no `edit` (online, an export, a share) the controls are absent. An agent's `vt set <track> vibe-kpi-layout
   @layout.yaml` is a proposal (as every agent edit is): vt state resolves it into `kpi_layout_proposals`, and the page
   shows it above the dashboard with **Preview**, **Accept** and **Reject**.
6. **The drill-in focuses on one KPI:** its chart alone (its windows, run order or time, slice-by), "Compare with…" adds
   exactly one other KPI on demand, then what helps read that one: its latest distribution (a point's `hist`), the KPIs
   its producer reports under it (`parent`) beside it, agent hours per day against it for a per-day KPI (vt state's
   `worked_daily`), the runs behind its latest reading, and its own children to open. The stack of every other L0/L1
   chart is gone.
7. **The README is a landing section:** flat sections at each heading, each showing its heading and first block and
   folding the rest behind its own "Show more"; a video file named as an image plays inline (built from the sanitised
   ref, never from the README's markup); its lead paragraph moves up into the hero (a first heading that only repeats
   the track's title goes with it).

## 2. The contract

### 2.1 `vibe-kpi-layout` (vt-track/1, `schemas/vt-track-1.schema.json`)

```yaml
vibe-kpi-layout:
  hero: 1                          # 0-2: how many of the first KPIs are drawn large (default 1)
  groups:                          # 1-12, in order
    - title: Blocked agents        # 1-60 characters
      note: minutes agents sat stopped while another account had room     # optional, a line under the header
      kpis:                        # KPI ids, the most important first; an entry may name a KPI not measured yet
        - blocked_agent_minutes
        - {id: session_rate_limits, title: Session rate limits per day, note: ideally low}
      groups:                      # optional sub-groups, one level: {title, note, kpis}
        - {title: Live actions, kpis: [open_chat_ms, resume_chat_ms]}
```

An entry's `title` is the name shown while no producer writes the KPI; once one does, the producer's own title shows.
Strict mode (vt check) refuses an unknown key, a group without a title, a third level, `hero` outside 0-2; vt check
warns on a KPI listed twice. `vibe-kpi-layout` is an edit key (vt-record/1 `key`): it names KPI ids and titles, never a
file, so an `act/set` or a `vt set` may write it, an agent's as a proposal. `vt set` reads it as YAML, flow or block, or
from a file: `vt set <track> vibe-kpi-layout @layout.yaml`.

### 2.2 `kpi_layout` and `kpi_layout_proposals` (vt-state-track/1)

`core/kpi_layout.resolve(declared, kpis, folders, source)` → `{source: note | proposal, hero: [id], groups: [{key, title,
note, kpis: [{id, title, note, missing?, why?}], groups: [{key, title, note, kpis}]}], other: {key: other, title, count,
groups: [{key, title, folder, kpis}]}, problems: [text]}`. Keys are title slugs, unique (`speed-2`), stable while the
title is. The hero is the first `hero` ids in the groups' order. Other lists every KPI of the track no group lists: vt
state's group first (Tests), then each producer folder in the note's order, titled by its catalog. A malformed value is
read as far as it goes and its problems said, never raised. `kpi_layout_proposals: [{record, by, ts, layout}]` resolves
each open agent proposal of the key the same way. Both are absent when there is nothing to say.

### 2.3 The datasets and the .base (static/dataui.js, static/track-overview.base; PEP 0013's seam)

- **kpis** — `vt-dataui-kpis/1` with `kpiDataset(doc, track, {only})`: exactly the KPIs the layout places (not Other's),
  in its order, each card's rows carrying `group`, `subgroup` and `hero`. Without `only` the dataset is unchanged.
- **rows** — `vt-dataui-kpi-rows/1` (`kpiRowsDataset`): one row per header (`kind: group | subgroup`, its title and note)
  and per KPI (`kind: kpi`), in reading order (`rank`): vt state's latest as a rich cell, its 7-day change, `better`, the
  unit (a percent in percent), the counted whole points as the spark, the target, a lines KPI's lines; a `missing` entry
  is `{value: null, why: "not measured yet"}`. The rows are the hierarchy: the view folds them, a drag reorders them.
- **track-overview.base** — four view templates (`Most important`, `KPIs by area`, `Cards`, `Not in a group`) over
  `datasets: {kpis, rows}`; `overviewBase(template, layout, variant, {split})` places them on data-ui's 12-column grid
  per variant (§6). `status: false` / `controls: false` (CONTRACT §18) on each.

## 3. The page

- **The hero view** draws, per hero KPI, data-ui's kpi view (one card: vt state's latest, its 7-day change coloured by
  the KPI's own direction, 3 significant figures, "computed from N runs") beside data-ui's chart view (PEP 0013 §2.3's
  history: every reading in order, hollow by the producer's mark). A click opens the KPI's drill-down, a point its point.
- **The rows view**: a header per group (a chevron, the title, the note, "N KPIs · M not measured yet", ⋯) that folds,
  each viewer's folds remembered (Other folded by default); sub-headers; each KPI row: handle · name (its hero tag, the
  note's line) · now · change over 7 d · sparkline · target · ⋯. The columns line up down a group; below 760 px of the
  view's own width (V3's column, a phone) a row is two lines.
- **Rearranging** (`edit` only): `moveRows` (pure, tested) computes the new rows; the page draws them at once, marked
  "Saving…", and sends `act/set {track, key: vibe-kpi-layout, value, base}`, `base` the sha256 of the note's bytes as
  served. One save is in flight per track: a second change waits until the bundle carries the first (its order's
  signature), then goes with a fresh base, so no edit goes stale behind another. A minute without the bundle carrying it,
  the page says so and shows the note's order. A row's ⋯: Move up, Move down, Move to <group>, Make it the first (the
  hero), Leave the layout (to Other; a not-measured-yet entry just goes). A header's ⋯: Rename (also a double-click),
  New sub-group, Move the group up or down, Delete (only when empty). "+ New group" adds one, its title open for typing.
- **Proposals**: the banner names the agent, model and age, the groups and KPIs it holds and its first KPI; Preview
  draws it (nothing is arrangeable while previewing); Accept and Reject are the existing `act/accept` / `act/reject`.
  A layout proposal is left out of the Destination section, which is about where the track is headed.

## 4. Why these options (criteria first)

| # | Criterion | Weight |
|---|---|---|
| C1 | At a glance: the important KPIs on top, a few rows per area, the rest one click away | 30 |
| C2 | Truthful (P6): vt state's numbers and order; "not measured yet" never 0; nothing hidden silently | 20 |
| C3 | One stock dashboard (PEP 0013's seam: datasets + .base, the kit never patched) | 20 |
| C4 | A person can reorder and regroup in place; an agent can propose a first arrangement | 20 |
| C5 | Additive: every track without the key, every older bundle and export, unchanged | 10 |

| Option | C1 | C2 | C3 | C4 | C5 | Total |
|---|---|---|---|---|---|---|
| **A. a note key resolved by vt state; stock dashboard + two registered views** | 5 | 5 | 4 | 5 | 5 | **96** |
| B. child tracks per area (the tree as the hierarchy) | 3 | 5 | 3 | 2 | 3 | 66 |
| C. data-ui's table view with groupBy / subGroupBy, drag by reaching into its rows | 4 | 5 | 2 | 3 | 5 | 74 |
| D. a hand-rolled page (no dashboard) | 5 | 4 | 0 | 5 | 5 | 74 |

B is what Zach ruled out ("I don't feel the need to make a child track"). C folds and groups for free but has no row
drag (data-ui's kanban drags between columns only and never orders inside one), so the page would hook the kit's class
names, which PEP 0013 forbids. A loses one point on C3 for the two views of its own; they use only data-ui's public
plugin contract and elements, so a re-vendor reaches them like any view.

## 5. ClaudeParty

- **The seed layout** (an agent's proposal, Zach's four areas): Blocked agents (blocked agent minutes, the hero; unknown
  minutes; session rate limits per day), Output (accounts managed; usage left at the end of the week; account
  similarity), Performance (live actions as Zach uses them; the command palette's sandbox benchmark), Cross platform
  (native parity per platform; main green; checks passing). 18 entries, 128 KPIs in Other.
- **Not measured yet**, for claude-hub's producer (another session's work): `session_rate_limits` (per day, lower is
  better), `accounts_managed`, `usage_left_end_of_week` (per account and overall, target 0). `unknown_minutes` already is
  (blocked-agents' level-1 KPI).
- **Filed after merge, not before:** the live vt serve (Stable and Preview, main's code) moves a spool line whose key
  it does not know to `spool/bad/`, so a proposal filed today would be lost. The command is in the report.

## 6. Variants (Zach picks; V1 is the default)

- **V1 · Hero, then grouped rows** — the hero across, one rows panel with every group (Notion's database page, Linear).
- **V2 · Cards by group** — the hero across, a panel per group (its title the group's) of data-ui `<data-kpi>` cards,
  two groups to a row; Other last (Grafana rows, Evidence's BigValue grids).
- **V3 · Headline left, rows right** — the hero in 3-8 of 12 columns, the rows beside it; the boundary is a separator
  dragged (or ←/→) and remembered (Zach's resizable-panels rule), snapping to the grid's columns.
The drop-down is temporary (P8: one view per pick); it goes with the variants Zach does not pick.

## 7. Checks

- `tests/test_kpi_layout.py` — the resolver (order, sub-groups, hero, not measured yet, Other, duplicates, malformed
  values), the schemas, vt state end to end on a scratch copy of the fixtures (a layout and an agent's proposal), `vt
  set` (YAML, `@file`), `vt apply`'s write back, `act/set`, vt check. Mutation-tested: dropping `missing` or Other turns
  it red.
- `tests/test_overview_datasets.py` — the datasets, `moveRows`, `layoutValue` (valid in strict mode and resolving to the
  rows' order: what a drag saves is what the page draws), the .base per variant read by data-ui's own Python reader.
- `storybook/stories/pages/TrackOverview.stories.js` — nine measured stories on the synthetic bundle: the note's order,
  the rows, a drag (the act/set body, one save in flight, a fold that survives a render), the menu, the default
  arrangement, V2, V3 and its separator, read-only, a proposal. `ReadmeLanding.stories.js` and the drill-down stories
  (`KpiDrilldown`, `TrackKpis`, `TrackKpiLines`) measure §1.6 and §1.7.
- `tests/browser/overview_landing.mjs` — a NATIVE drag through vt serve: the row moves, vt serve spools exactly one
  person's `vibe-kpi-layout` edit with the new order and the note's sha as its base; the menu; 390 px.

## 8. Gaps (data-ui requests, filed, not patched; PEP 0013 §7's list continues)

| id | gap | here |
|---|---|---|
| G-18 | A panel that sizes to its content (`h: auto`) | the page sets the public `--data-height: auto` on its panels' `<data-views>` |
| G-19 | A text panel with images, media and host-sanitised HTML, or a panel a host fills (the README, verbs) | the README and the parts with verbs follow the dashboard |
| G-20 | Ordering rows by drag inside and across groups in a stock view (kanban orders by `sort` only) | `vt-kpi-groups`, registered |
| G-5 | A duration display (minutes as hours) | the drill-in (kpi-chart.js) writes "18.3 h" where the card writes "1,100 min" |

## 9. Still while read (amended 2026-10-29)

**Measured** on ClaudeParty's real bundle, 1400x900, 60 s, the owner bundle swapped five times between Stable's pass
and Preview's (both tick it: CLAUDE.md, "Open"), each page in headless Chromium: the browser's layout-shift entries
(CLS) and, per frame, how far each heading, section and KPI row moved. The same five swaps, then each fix added alone:

| reader at | before | + no reload on a push | + no banner | + fixed row height (after) |
|---|---|---|---|---|
| the top | CLS 2.41 | 0.10 | 0 | 0, nothing moved |
| the KPI rows (y 1500) | 0.17 | 0.17 | 0 (rows moved 3-24 px) | 0, nothing moved |
| the README (y 3900) | 4.99, thrown ~600 px 10 times | 0.14 | 0.09 | 0, nothing moved |
| Home, Issues, a track's Agents | 0 | 0 | 0 | 0 |

Preview itself, live, before: the top 1.74 over 90 s, the README 5.03 over 80 s, the KPI rows 0.13.

1. **The dashboard loaded again on every push** (CLS 2.31 at the top, 4.85 and every scroll jump in the README). A new
   track file or KPI document made `O.after` call `<data-dashboard>.load()`, which empties every panel and draws them a
   frame or more later; `VT.keep` copied the short host into the slot, so for those frames the dashboard was 190 px
   instead of 3,745 and everything under it jumped up and back, twice per push. Now `draw()` touches nothing when
   neither the arrangement, the datasets nor what the views read besides (the edit capability, a pending save, the KPI
   document) changed; feeds each panel's `<data-views>` its dataset (`data`, data-ui CONTRACT §6, as the classic head is
   fed) when only data changed; and loads only for a new arrangement (a variant, a hero added or dropped, V2's groups),
   with the slot held at its height (`VT.keep.hold`) until every panel has said `data-views-render`.
2. **The proposal banner** (0.10 at the top, 0.17 in the rows): 57 px above the dashboard, there when Stable's older vt
   state wrote the bundle (it still lists an agent's layout edit as a proposal) and gone when Preview's did. Its Accept
   and Reject could never work: this page's own vt serve refuses both for any record but a track's `added_by` (404 "no
   record … to decide", §16), and ClaudeParty's proposal was made against bytes the note no longer has (its base
   68c026d5…, the note f3ffce73…; main's `vt apply`: stale). It is gone; the foot's "Arranged by…" carries the reason in
   its title. "Saving the new order…" moved from a line above the dashboard to the header's right end (the header
   stays one line), and the layout's problems to the foot.
3. **Rows that changed height** (0.09 in the README; rows moved 3-24 px): a row's age wrapped under its name when its
   text grew or when vt state started writing `fresh`, and "today so far" added a line under the value; Stable's bundle
   has neither, so eight lines rows and fifteen partial rows flipped on every swap. Now the age sits on the name's line
   (the name gives way, its whole text in its title) and the value always has its second line, blank when it is not
   today's running value: rows are 39 px (36 before), the page 2.5 % longer.

**Checks:** `storybook/stories/pages/TrackOverview.stories.js`: `OlderProposal`, `SavingInHeader`, `LiveRedrawStill`,
`ReloadHeld` measure layout shift and per-frame positions while pushes land. Mutation-tested red, one story each: the
dashboard loaded on every push, the banner back, "Saving…" back above the dashboard, no caption line, the slot not
held; the base's behaviour whole turns four red on their measurements alone.

### 9.1 The whole page, live (amended 2026-11-25)

Zach's two notes became `vibetracks.1` ("A track page shall keep the content on screen in place while live data
updates") and `vibetracks.2` ("… never insert a pending proposal above content the reader is viewing"), proved by the
stories `LiveRedrawStill` and `OlderProposal`. Both pass, yet the page still moved: those stories push a new track
file into the dashboard alone, and the rest of the page moved around it.

**Measured** with `tests/browser/still_while_read.mjs`: a ticking `vt serve` over copies of the fixture spaces, t-claim's
Overview in three readers at 1400x900 (the top, the KPI rows, the README), and for 60 s a KPI point every 2 s, an
agent session beating every 5 s, a claim every 10 s and a rule of the road every 20 s. Per animation frame, how far
each heading, section and KPI row on screen moved, besides the browser's layout-shift entries. WHY both: the page is
re-rendered whole, and the browser reports a shift only for a node that was there the frame before, so a re-render
that moves everything can read CLS 0.

| reader at | main @ 563563b | after |
|---|---|---|
| the top | 24.7 px, CLS 0.0054 | 0 px, CLS 0 |
| the KPI rows | 24.7 px, CLS 0.0063 (84 px per claim before the reader's place was kept) | 0 px, CLS 0 |
| the README | 24.7 px, 84 px per claim, CLS 0.0015 | 0 px, CLS 0 (a new rule on screen pushes the rows under it, 44 px: it lands where the reader sees it) |

1. **The head's state line wrapped.** vt state's why is new on every pass ("Stale · no activity since…", then "Working ·
   last activity at… inside the 15-min gap… live unknown…"), and a longer one took a second line: the hero, the KPIs
   header and the whole dashboard moved 25 px. Now the line keeps two lines' height whatever it says (the rest after an
   ellipsis, its whole text in its title), the freshness line under it is one line, and the hero's three answers stay on
   one line, each giving way after an ellipsis (its why in its title).
2. **The re-render lost the reader's place.** `VT.render` replaces the page's markup, which drops the node the browser's
   own scroll anchoring holds, so a part above the reader that grew moved what they read. Now the render keeps it
   (core.js `VT.readerPlace` / `VT.keepPlace`, called by app.js and the stories' copy of it): the parts that start on
   screen and name themselves uniquely, before; the window scrolled by the smallest move among them, after (a part
   above that grew moves them all alike; a row added on screen moves only the ones under it, and the window stays).
   At the very top nothing is done: nothing is above the reader there.
3. **The claims beside the dashboard made the row taller.** Agents claim often, newest first; a column longer than the
   dashboard pushed its foot, the README and everything under them 84 px per claim. Now the column is as tall as the
   dashboard (at least 240 px) and scrolls inside, its scroll kept across the re-render (`data-keep-scroll`).
4. **The proposal (vibetracks.2).** An older vt state still lists an agent's layout as a proposal. Since §16 nothing is
   left to accept, so none is ever offered; the KPIs header now says so in one quiet word at its right end, "1
   superseded proposal" (or "…, already the note's layout"), the reason in its title. The header stays one line, so
   nothing moves when Stable's and Preview's passes take turns.

**Checks:** the stories `LiveStateStill`, `LiveAboveReaderStill` and `SupersededProposal`
(`storybook/stories/pages/TrackOverview.stories.js`), each red on main @ 563563b first; the harness above, red on main
(6 checks) and green after.

**Not done here:** Stable and Preview still alternate the bundle's content (an older vt has no `issues`, no `fresh`,
no partial values), so the Issues page empties and refills with each swap without a layout shift; that is the open
contract change in CLAUDE.md (one bundle per channel), or Stable promoted to the same code.
