---
type: decision
id: "0013"
title: "Vibe Tracks on data-ui: the dataset and the .base are the contract, the kit is vendored"
package: vibetracks
status: proposed
date: 2026-10-26
tags: [decision]
---

# 0013 — Vibe Tracks on data-ui: the dataset and the .base are the contract, the kit is vendored

- **Status:** proposed 2026-10-26; stage 1 built on lane `claude/vibetracks-dataui`, merge approved by Zach 2026-10-27 ("yes merge this looks great"). Stages 2-4 are plans.
- **Source:** Zach, 2026-10-26: "Yes, you can start migrating Vibe Tracks onto data-ui, although note that data-ui will
  continue to update… but at least the back end of data-ui, the dataset and .base, should be fairly fixed. What we are
  adding is all just add-on on top!"
- **Builds on:** 0006 (tabs, the side peek), 0011 (views only read bundles; P6: nothing computed in a view), 0012 (the
  Tests group, the history grid). data-ui's own contract: `/home/bam/data-ui/docs/CONTRACT.md` and SPEC.md; its
  dashboards (PEP 0004 there) and the gallery's four Vibe Tracks cases (`vibetracks-kpis`, `-dashboard`, `-runs`,
  `-track`), which rebuilt these screens on real data first.
- **Evidence:** `reports/media/vibetracks-on-data-ui-2026-10-26.html` (main checkout; real data, not in git).

## 1. Decision

1. **Vibe Tracks' data screens become data-ui views.** KPIs, runs, tests and the track overview are drawn by data-ui
   (`<data-views>`, `<data-kpi>`, later `<data-dashboard>`), not by hand-rolled renderers.
2. **The seam is two files per screen, both owned by Vibe Tracks:** the **dataset** (rows in data-ui's runtime shape,
   CONTRACT §3, built from the bundle) and the **.base** file (the views over it). They are the stable contract and
   change by a PEP; everything data-ui adds underneath is welcome without rework.
3. **data-ui is vendored whole, pinned, and never patched.** `tools/vendor_data_ui.py` copies a commit's build into
   `vibetracks/home/static/vendor/data-ui/` with `VENDOR.json` (repo, ref, commit, `on_main`, manifest sha256).
   Re-vendoring is that one command plus the gate. A gap is filed as a data-ui request (§7), never fixed in the copy.
4. **Vibe Tracks keeps its own:** the shell (sidebar, header, tabs, Home), navigation and the URL, the tracks /
   sub-tracks model, the person and agent verbs (rename, answer, accept, re-run, stop), sync and accounts, the side
   peek's drill-down until stage 2 moves it, gates' ladder, memory and the Agents tab.
5. **Each stage ships to Preview first.** A stage is done on a lane, lands on main (Preview: `vt serve` from the main
   checkout), and reaches Stable only when Zach says "Make Preview Stable".

## 2. The seam

### 2.1 Where a dataset is built: in the page, from the bundle

A dataset is a pure function of what the page already reads (the track file, its producers' catalog and series files),
in `static/dataui.js`. WHY here and not in `vt state`:

- **P6 holds.** The dataset reshapes; it computes nothing vt state did not (the number, the 7-day change, the run
  count, the headline are vt state's; the history points are the producer's rows).
- **No bundle contract change, no Stable/Preview fight.** Both channels tick one owner bundle (CLAUDE.md, "Open"); a
  new bundle file written by Preview's vt state alone would come and go as the two channels alternate.
- **An export carries it for free.** A share's page builds the same dataset from the same bundle files.

If a second reader appears (a Python report, an agent's brief), the same function moves into `vt state` and the
dataset
becomes a bundle file the `.base` names with `data:`; the shape does not change.

### 2.2 `vt-dataui-kpis/1` (stage 1, built)

One row per reading of one card. Columns (types as data-ui reads them):

| column | type | meaning |
|---|---|---|
| `id` | text | `<track>:<kpi>[@<line>]:<n>`, unique |
| `track`, `section` | text | the track; `own`, or vt state's group (`Tests`, PEP 0012 §2.2) |
| `card` | number | 1, 2, … the head's order: vt state's headline first, then the other L0 and L1 KPIs in catalog order; `properties.card.labels` maps it to the KPI's title |
| `kpi`, `label`, `level`, `line` | text / number | the KPI, its title (`Title · <line>` for a VT-076 line), its level, the line's value |
| `role` | text | `lead` for the headline's readings, else `driver` |
| `t` | date | the reading's time |
| `value` | rich cell | `{value, unit, basis, n, asOf, source, note, why}`: vt state's latest on the newest row; `n` is `latest.runs` (never `latest.n`, which is in `note`); `why` when not measured |
| `v` | number | the same number, plain (the history chart's y) |
| `better` | text | `higher` / `lower`, each card's own direction |
| `base_7d` | number | on the newest row only: `latest − change`, so the card's delta is vt state's 7-day change |
| `mark` | text | `filled` / `hollow`: the producer catalog's rule (statuses estimate and stand-in, and `marks.hollow_by`, e.g. data-ui's `trust: noisy`) |
| `trust`, `lane`, `sha`, `event` | text | the reading's labels, for the hover |
| `target` | number | the KPI's target (not drawn yet: G-12) |

Rules the builder keeps (each is a classic-head rule, so the numbers mean what they meant):

- **The card says vt state's latest** (contract D 3). Readings newer than it (a candidate, a lane run) are left out;
  the newest row carries vt state's value, status and runs even if the series row differed.
- **The delta is the 7-day change** (V-07), not "since the previous reading".
- **Not measured is "—" with its reason**, never 0; a null is a gap in a sparkline.
- **A percent KPI** (catalog `format: percent`, a share) is written ×100 with unit `%`, the share on hover, so a
  change reads in points as before (data-ui has no percent display: G-3).
- **Float noise is not a stored digit:** each number is `Number(x.toPrecision(12))`.
- **A lines KPI (VT-076) without a whole number is one card per line**, each with its own latest and change (G-15).
- **Level 2 is not a card:** it stays the folded list, one click from its drill-down.

### 2.3 `static/track-kpis.base` (stage 1, built)

Three views over `vt-dataui-kpis/1`: `KPIs` (`type: kpi`, `section == "own"`), `Tests` (the same, `section ==
"Tests"`), and `History` (`type: chart`, `role == "lead"`: a line with a point layer whose `fillOpacity` follows
`mark`). The kpi views: `groupBy: card`, `value: {property: value}` (no summary: the producer's number as written),
`compare: {against: base_7d, better: better}`, `spark: {x: t, y: value}`, `format: {digits: 3}` (3 significant
figures, an integer part never cut, the stored value on hover). No `groupOrder`: it would make card 1 a headline whose
built-in history cannot draw hollow by `hollow_by` (G-1, G-2).

### 2.4 The datasets of stages 2-4 (planned; shapes from the gallery's `vibetracks-dashboard/source/build.py`)

- **`vt-dataui-runs/1`:** one row per producer run (`runs_table.jsonl`), normalised: `run, track, producer, kind
  (tests | checks | goldens | gates), t, suite, channel, branch, sha, passed, failed, skipped, checks, pass_rate
  {value, unit: share, basis: derived, n}, seconds`, plus each run's own metrics and facets as columns.
- **`vt-dataui-tests/1`:** one row per test × commit from PEP 0012's `history_grid.json`: `test, suite, sha, order (first-parent
  index), cell (pass | fail | flaky | skip | infra), runs`, and one row per commit for the ledger.
- **`vt-dataui-tracks/1`:** one row per track from `state.json`: `id, title, parent, health, state, priority,
  headline (rich cell), headline_kpi, waiting, moving`, the tree by `parent`.

## 3. Vendoring

- `python3 tools/vendor_data_ui.py [--ref <commit|branch>]` builds the commit's `dist/` from a `git archive` (never a
  checkout's edits), checks every file against data-ui's manifest sha256, copies all but source maps and the map view
  (`--with-map` adds it), and writes `VENDOR.json`. Served by vt serve's `/vendor` mount, which keeps the folder layout
  (`data-ui.js` loads `views/<type>.js` beside itself).
- **Pinned now:** `1e73a7a` on data-ui **main** (`on_main: true`): the dashboards landing (640157f, CONTRACT §17, with
  `format.digits` and the kpi delta's significant figures) and the embedded chrome options (CONTRACT §18, `status` and
  `controls`, which `track-kpis.base` sets). Stage 1 was first built on `a954c87` from `lane/dashboards-land`; the re-pin
  changed no Vibe Tracks code beyond the .base's §18 keys and the deleted CSS override.
- **The gate after a re-vendor:** `tests/test_dataui_contract.py` (in pytest: the copy is the manifest's; the .base,
  read with data-ui's own reader, still names what the page relies on; the kit still carries each key and hook used;
  the dataset rules) and `node tests/browser/track_kpis_dataui.mjs` (the drawn page against an independent Python
  oracle, §5). Red means data-ui changed a meaning Vibe Tracks relies on: file it, do not patch.

## 4. Stages

| | screen | today | data-ui part | must survive | needs from data-ui |
|---|---|---|---|---|---|
| **1 (built)** | a track's KPI head and its history (Overview) | `kpi-chart.js` headOf: L0 tile with SVG chart, L1 tiles | `type: kpi` cards + `type: chart` history, `<data-views>` in kept hosts | Notion spacing; vt state's numbers and 7-day change; colour by direction; hollow estimates and noisy readings; "—" with a reason; runs not n; 3 significant figures | G-1…G-9, G-12, G-15 (worked around, §7) |
| 2 | the runs explorer (Results tab) | Perspective pivot (`pivot.js`, `results.js`) | `vt-dataui-runs/1`; table / pivot / chart tabs, `<data-facets>` rail | rung order rows × tiers, a cell from its runs, "from rows", the run's items in the peek | pivot Ratio (G-11); the drill stack Track › KPI › point › run › item (G-10) |
| 3 | test results and history (Spec tab, Commits tab) | `spec.js`, `spec-history.js`, `commit-ledger.js` | `vt-dataui-tests/1`; a pivot test × commit, a ledger table | first-parent x, flaky ≠ red, infra not red, "not run" ≠ pass | a categorical cell colour per value in a pivot; commit-order columns |
| 4 | the track overview | the Overview's sections, Sub-tracks | `<data-dashboard>` over tracks + kpis + runs, `links:`, roll-ups through `tree:` | a parent with sub-tracks laid out as a leaf plus Sub-tracks (0011 §14); vt state's roll-up words | dashboards on data-ui main; parent tracks without runs in a roll-up (G-13) |

Stage 1's classic head stays in `kpi-chart.js` as the fallback when the kit cannot load (the foot says so) until
stage 1 is promoted to Stable; it is removed then, and the drill-down (`<vt-kpi-drilldown>`) moves in stage 2.

## 5. Checks (stage 1)

- **Independent oracle:** `tests/dataui_oracle.py` reads the bundle's track file and the producers' own
  `kpi_series.jsonl` in Python (never `dataui.js`): each card's section, order, label, number at 3 significant figures,
  unit, change and tone, runs, and the headline's history counts (readings, hollow). It refuses a bundle whose latest
  is not a producer row.
- **The drawn page:** `tests/browser/track_kpis_dataui.mjs` serves this checkout with `--no-tick` on the synthetic
  fixture (committed) and on a real snapshot of `data-ui` and `objectdb` (`tools/snapshot_dataui_fixture.py`, in
  `~/.cache`, never in this public repo), and measures every card, delta colour (the theme's own inks), the history's
  marks from Vega's scenegraph, light / dark / 390 px, and that a card opens Vibe Tracks' drill-down. Mutation-tested:
  comparing against `previous` and dropping the hollow rule each turn it red.

## 6. Kept, explicitly (stock seam)

The shell, navigation, the tracks / sub-tracks model, the verbs, sync, accounts, the Agents tab, gates' ladder, memory,
custom tabs (sandboxed iframes), Home's rows, and the side peek's drill-down (until stage 2). data-ui draws data, not app
chrome.

## 7. Gaps: data-ui requests (filed, not patched)

| id | gap | workaround in stage 1 |
|---|---|---|
| G-1 | Hollow by a label (`marks.hollow_by`, e.g. `trust: noisy`): data-ui draws hollow by basis only | a `mark` column and a `fillOpacity` layer in the History chart; L1 sparklines show noisy readings filled (as the classic L1 sparks did) |
| G-2 | The kpi headline's history (chart view) draws no hollow marks at all | no `groupOrder`, so no headline card; History is its own view |
| G-3 | A percent display for a share column (`format: percent`) | the dataset writes ×100 and unit `%` |
| G-4 | A share strictly inside (0, 1) never printed as 0 % or 100 % under `digits` (99.99 → "100") | none (no such value in today's data; the oracle would catch it) |
| G-5 | A duration display (minutes → h / d) | none: ruckig's time to signal reads "6,508 min", the classic tile "4.5 d" |
| G-6 | A card tag without `groupOrder` ("headline", "L0") | the history's title names the headline |
| G-7 | An embedded view with no chrome: no status line, no chart Encode bar | **done in data-ui** (CONTRACT §18, `lane/embed-chrome`): `status: false` and `controls: false` in `track-kpis.base`; the CSS override is deleted |
| G-8 | Exact zero change written "no change" rather than "±0 ms vs 7 d ago" | none |
| G-9 | A host-routed open: a cancelable `data-views-open` (or `open: host`), so a card can open the host's own drill-down | a capture-phase click and Enter listener on the element |
| G-10 | The peek's drill stack (breadcrumbs, expand to page) for Track › KPI › point › run › item | stage 2 |
| G-11 | Pivot Ratio (`value.per`) in the pivot view | stage 2 |
| G-12 | Data-driven guides that never stretch the domain (target, gates, oracle line, `bench_version` separators; an off-scale line as an edge label) | no target line on the history yet |
| G-13 | Parent tracks without runs in a roll-up | stage 4 |
| G-14 | Live update: a pushed or watched reload | the page feeds `el.data` when its document changes (works) |
| G-15 | One card with several lines (VT-076's legend in one tile) | one card per line |
| G-16 | A card sub-line from a property (the classic L0 tile's "best" and formula line) | dropped from the card; both are in the drill-down |
| G-17 | A missing value's foot says "the producer's number · <date>" under its "—" | none |
