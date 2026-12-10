---
type: decision
id: "0005"
title: "Runs in, KPIs out: computed KPIs, a progress chart that drills down to the evidence, nested tracks"
package: vibetracks
status: accepted
date: 2026-10-14
tags: [decision]
---

# 0005 — Runs in, KPIs out: computed KPIs, a progress chart that drills down to the evidence, nested tracks

- **Status:** accepted for the Oct 14 build, on branch `claude/vibetracks-stable-preview-merge-c152e8`, not merged.
- **Date:** 2026-10-14.
- **Source:** Zach's Daily Note, Oct 14 2026, sections "Vibe tracks feedback", "Computed, measured, calculated vs entered" and "Important top level KPIs".
- **Agreed with:** the grasping orchestrator, session "Grasping agent evidence rebuild" in bam_ws, which writes the first producer (grasp_bench `OUT/kpi/`).

This is the contract every Oct 14 lane builds against. It fixes the meaning of things (early binding of semantics) and leaves the technology to each lane (late binding of technology).

## Why

Zach, Oct 14:

- "I kinda like the idea of a lot of the KPIs and summaries being calculated vs entered manually... there could be a raw table of data... for grasping that could be runs."
- "The gates set the bounds of the design space, and the KPIs are the things to optimize for." (Blackbox design.)
- "The top level KPIs, it's like Weights and Biases, it's just graphs; this can be standard across everything."
- "I would like the option to drill down if I click the KPI chart... become larger... change the time window... see what runs, items etc. are associated with the different points."
- "As time goes on we want the environments to keep getting more challenging and the SPPM to keep going up or stay the same."
- The pattern to copy is the ruckig report's "How we got here": every run a marker, one panel per KPI, the latest build highlighted.

Today each adapter hand-assembles its KPI tiles. That means a number on the page can't be traced to the rows it came from, and every track's chart is bespoke.

## The semantics, bound now

1. **The unit of iteration is a run.** A run is one evaluation of one candidate on one population: one row of the raw table.
   - An **item** is a unit inside a run: an episode, an image, a pick attempt.
   - Items carry **facets**, which are metadata to slice by: environment, dataset, object class, and later facility, material stream, captured date and time of day. They also carry measurements and media.
2. **KPIs are computed, never entered.**
   - Each KPI is declared once, with its formula, in a catalog.
   - A **KPI point** is the KPI evaluated at one moment: one scoreboard build, champion change or ruler run.
   - The page shows the formula, plus "computed from N runs" for each point.
3. **Blackbox frame.**
   - **Gates** are the bounds of the design space. They are pass/fail, never averaged, and drawn as reference lines.
   - **KPIs** are what gets optimized, each with a direction.
   - **Levels:**
     - L0 is one headline per track (grasping: SPPM, successful picks per minute);
     - L1 are its drivers (grasp success rate, computation time);
     - L2 are breakdowns of a KPI by facet.
4. **Harder benches stay visible.** A change of `bench_version` draws a separator on the chart. That way, "the environments got harder and the KPI held" can be seen.
5. **Missing is null, never 0** (unchanged from the project note).

## The producer contract (`vt-kpi/1`)

A producer writes one directory. A track binds it with one frontmatter line in its note:

```yaml
vibe-kpi: /home/bam/.local/share/grasp_bench/out/kpi
```

The value is a path or a list of paths. A registered importer may take the place of the directory, written as `<importer>:<path>`. The first importer is `ruckig-history:/home/bam/.local/share/bam_ruckig_bench/history.jsonl`, which maps ruckig's `history.jsonl` onto the same in-memory model. The two producers are the proof that the renderer is generic.

### `kpi_catalog.json`

```json
{"schema": "vt-kpi-catalog/1", "unit_of_iteration": "run",
 "kpis": [{"id": "sppm", "title": "Successful picks per minute", "unit": "picks/min",
           "direction": "higher", "level": 0, "parent": null, "target": null,
           "computed_from": "runs", "description": "...",
           "formula": "60 × success_rate / compute_mean_s",
           "facets": ["env", "tier", "object_class"], "scale": "linear",
           "aggregate": {"op": "quotient", "num": "success_rate", "den": "compute_mean_s", "times": 60}}],
 "gates": [{"id": "...", "title": "...", "bound": {"op": ">=", "value": 0.8}, "applies_to": "success_rate",
            "description": "..."}],
 "links": {"run": "http://127.0.0.1:8775/#/runs/{run_id}", "item": "..."}}
```

- `aggregate` is optional, and it is what lets the page recompute a KPI on any slice the user picks. It has two ops:
  - `{"op": "ratio", "num": <run metric>, "den": <run metric>, "times": k, "stratify_by": <facet>|null}` is Σnum / Σden × k over the selected runs. With `stratify_by`, it is the equal-weighted mean of the per-stratum ratios.
  - `{"op": "quotient", "num": <kpi id>, "den": <kpi id>, "times": k}` combines two KPIs evaluated on the same slice.
- A KPI with no `aggregate` (a p95, or a bootstrap) is shown only on the slices its producer emitted as series points.

### `kpi_series.jsonl` (append-only)

```json
{"schema": "vt-kpi-point/1", "kpi": "sppm", "t": "2026-10-14T17:20:00-07:00", "value": 24.0, "ci": [21.9, 26.1],
 "n": 1000, "status": "measured", "slice": {"env": "graspnet1b/seen"},
 "labels": {"model": "M2.hill", "role": "champion", "lane": "models", "event": "champion → M3.dense"},
 "source": {"code_sha": "608de7a8", "bench_version": "v5.2", "run_ids": ["..."]}}
```

- If `slice` is absent, the point covers the whole bench.
- `labels.event` appears only on milestone points; it fills the top label row.
- `status` decides how a marker is drawn:
  - `measured` and `sealed` are filled;
  - `estimate` and `stand-in` are hollow.
- A gate evaluation is a line whose `kpi` is the gate id, with `"pass": true|false`.

### `runs_table.jsonl` (the raw table)

```json
{"schema": "vt-run/1", "run_id": "...", "t": "...", "facets": {"env": "...", "tier": "...", "model": "..."},
 "metrics": {"attempts": 1000, "successes": 600, "compute_s_sum": 1500.0},
 "items": {"path": "/abs/episodes/<run_id>.jsonl", "schema": "<producer's>", "n": 1000},
 "media": [{"kind": "image", "path": "/abs/under/out.png", "caption": "..."}]}
```

- Run metrics are additive sufficient statistics: counts and sums, never means. This is what makes "slice this data however we want" computable from the raw table.
- Item files keep the producer's own schema; the page renders unknown fields generically. These field names are recognised when present:
  - `success`
  - `latency_ms` or `compute_s`
  - `facets`, `detail.target_object.class`
  - `media[]`
  - `failure_mode`

## The read API (GET only, new mounts in `clank/backend/mounts.py`)

The home fetches all of these relative to itself as `../kpi/...` and `../media`, the same way `../roadmap/doc` works today:

| Route | Answers |
|---|---|
| `GET /kpi/doc?track=<id>` | `{track, catalog, series, summary}`. `summary` gives, per KPI, the latest whole-bench point, the best so far and the change since the previous point. Answers 404 when the track has no `vibe-kpi`. |
| `GET /kpi/runs?track=&ids=a,b` or `&from=&to=&f.<facet>=<value>` | Run rows, with each media entry given a `url`. |
| `GET /kpi/items?track=&run=&offset=&limit=` | Item rows for one run, normalised as `{item_id, success, compute_s, facets, media[{kind,url,caption}], raw}`. |
| `GET /kpi/slice?track=&kpi=&by=<facet>&from=&to=` | The KPI recomputed per facet value through `aggregate`: `[{value, kpi_value, n_runs}]`. Answers 422 when the KPI has no `aggregate`. |
| `GET /media?track=&path=<abs>` | Streams the file, with Range support for video. It serves only files under the roots that track declares (each `vibe-kpi` directory's parent, plus the catalog's `media_roots`). Anything else gets 403. Path traversal and symlinks out of the roots are refused. |

## The page

- **Track Overview** keeps Zach's order: KPIs, then gates, then roadmap.
  - When a track has `vibe-kpi`, the KPI section leads with the L0 tile, drawn larger with a small progress chart in the ruckig pattern, and the L1 tiles beside it.
  - Clicking any KPI chart opens the drill-down.
- **Drill-down (`#/track/<id>/kpi/<kpi>`)** is addressable by URL, so back and refresh work.
  - **Panels.** One panel per L0 and L1 KPI, sharing an x axis and stacked like "How we got here". The panel he clicked is focused.
  - **Marks.**
    - Marker shape shows the lane; hollow means estimate or stand-in.
    - The latest point is highlighted and labelled with its value.
    - Targets and gates are dashed reference lines.
    - A `bench_version` change draws a separator, and event labels run along the top.
  - **Controls.** Time-window presets (7 d, 30 d, all) plus drag-to-zoom, an x-axis toggle between run order and time, and slice-by-facet.
  - **Click-through, in three steps.** Click a point to see its value, CI, n, status, commit, champion and event, plus the runs behind it (its `run_ids`). Click a run to see its items, with media thumbnails. Click an image to open the lightbox.
  - The formula is shown, along with a breakdown table of the selected KPI by facet.
  - Items deep-link into the producer's own viewer through `links`, such as grasp-bench serve's why-it-failed panel and 3-D inspector, so that viewer is not rebuilt here.
- **Keep-alive.** The 10 s poll must not rebuild a mounted chart, drill-down or viewer. Stateful parts are custom elements that take new data and redraw only what changed.
- **Media is first-class.** A viewer registry keyed by media kind:
  - `image` gets a grid and a lightbox with zoom;
  - `video` gets controls, loop and mute;
  - anything else becomes a link;
  - `3d` is reserved for later.

## Nested tracks

- A track note may say `vibe-parent: <track id>`, at any depth, and its parent may be in the same project.
- **No separate folder concept.** A parent with no KPIs of its own renders as a group with a folder glyph, the way Storybook's sidebar does it. One concept, not two.
- **Sidebar.** Tracks form a tree with disclosure. A track's dot is always its own derived state, nested or not. When a sub-track is in a more severe state, the parent also wears a small roll-up pip (about 6 px, lower right of the dot, in that state's colour, with a `title`/`aria-label` such as "Sub-track Charlie: Needs you"); a group's folder glyph has no state of its own, so it wears the subtree's worst state as its badge instead. Counts roll up. The Board places every track, sub-tracks included, in its own state's column. WHY: a dot is derived, never claimed, and the acceptance contract (`tests/browser/home_b2.py`) holds every dot and card to its own track's state.
- **Parent page.** It gets a "Sub-tracks" section listing each child's L0 KPI and state. The breadcrumb shows the ancestry.
- `vibe-children` deployments, such as rig's can12 and can16, are unchanged; a deployment is not a track.
- **Refused:** a cycle, or a parent id that doesn't exist. The page says which note is wrong, and the track falls back to top level.

## Component conventions (the Storybook)

- **Layers.** Foundations (tokens, type, color, spacing), then Components (primitives), then Patterns (composites such as KPI tile, progress chart, sidebar tree and media grid), then Pages.
- **Stories.**
  - Story titles follow the layers: `Foundations/…`, `Components/<Name>`, `Patterns/<Name>`, `Pages/<Name>`.
  - Files live in `storybook/stories/<layer>/<Name>.stories.js`, with `tags: ['autodocs']`.
  - Every prop gets `argTypes` and controls.
  - Every component has a states set: default, null / not measured, stale, long text, and 390 px.
- **Gates.** The play tests and axe at `test: 'error'` stay as the gate.
- **Data.** Only synthetic fixtures are committed; this repo is public.

## Rejected

- **A KPI number typed into a track note.** It is "entered, not computed", and it can't be traced to runs.
- **One chart per adapter.** Zach: "this can be standard across everything".
- **A folder type beside tracks.** It is a second concept for the same tree.

## Addendum (lane K, 2026-10-14)

Additive only; nothing above changes meaning. Built on `claude/vibetracks-stable-preview-merge-c152e8` by lane K
(`vibetracks/kpi/`, `kpi-chart.js`, `vt-peek.js`).

### Producer files

- **Relative paths.** A relative `items.path`, `media[].path` or facet-catalog `image` / `page` resolves against the
  producer directory, so a committed fixture needs no absolute path.
- **`catalog.marks`** (optional): how marks are drawn when the producer's own words differ from `status`.
  `{"shape_by": "<labels key>", "hollow_by": {"label": "<labels key>", "values": [...]}, "legend": {"filled", "hollow"}}`.
  `shape_by` defaults to `lane`. A point is hollow when its `status` is `estimate` or `stand-in` **or** `hollow_by`
  matches; the ruckig importer sets `hollow_by: {label: "tier", values: ["quick"]}` (its report's convention).
- **`kpi.display.clip`** (optional): `[lo, hi]`, the panel's y range; a value above `hi` is drawn as "↑ value" at the
  panel top, once per run of consecutive builds (the ruckig report's waypoint-length panel).
- **`kpi.format`** (optional): `"percent"` prints a 0–1 value as a percentage.
- **`catalog.item_metrics`** (optional): `{run metric: item field}` (`"1"` counts the item, a boolean counts 1 when
  true). With it, a slice by a facet only items carry (`object_class`) is computed from the items.
- **The `reference` role.** A series point with `labels.role: "reference"` (the oracle, e.g. model
  `M1.oracle_exact`) is a ceiling: drawn as a dotted, labelled line on its KPI's panel (stepping where it was
  re-measured), and as an "oracle" column in a breakdown when such points carry a `slice`. It is never a marker, never
  the champion, never "best", and never counted as a point. Zach, Oct 14: "For grasping the oracle is always very
  important... it kinda shows us the upper bound."
- **`catalog.facet_catalogs`** (optional): `{facet: "<file>"}`, each file beside the catalog as
  `{"schema": "vt-facet-catalog/1", "entries": [{"id", "family", "title", "summary", "image": "<path>", "page": "<.html path>"}]}`:
  the data the model and environment hover cards show.

### Read API

- `GET /kpi/doc` carries the series and the `summary` of L0 and L1 KPIs and of the gates on them; `&kpis=a,b` adds
  others (ruckig declares ~200 KPIs a run). `summary.<kpi>` also has `reference` (the latest whole-bench reference
  point) and its `latest` is compact (`n_runs`, `code_sha`, `bench_version` instead of the source object).
- `GET /kpi/slice` also takes `ids=a,b` (a point's `source.run_ids`) and answers `whole: {kpi_value, n_runs, parts}`
  beside `rows`; `basis` says whether the rows came from runs or from items.
- `GET /kpi/facets?track=` answers `{facets: {facet: {id: entry}}}` with `image` and `page` rewritten to `../media`
  URLs. `/media` also serves `text/html` (a facet page, shown in a sandboxed iframe by the hover-card lane).
- `/media` serves only media types (image, video, audio, PDF, plain text, HTML); a data file under a root is 403.
- A track's `vibe-kpi` may sit on a work-track note or on a home-only note (`vibe-track: activity`): a track with KPIs
  and no adapter (ruckig) is the latter, because a work track needs an adapter.
- The backend's built-in `/media/<id>?rev=` (the projection's files) keeps its route; the `/media` mount owns only the
  bare `/media?track=&path=`.

### The page: the side peek

Zach, Oct 14: "I like the notion idea of having pop side menu, preview, but then also the ability to kinda expand it to
full screen... The breadcrumb can always track the drill down and help us return." The drill-down is not a page of its
own: it opens in `<vt-peek>` (`vibetracks/home/static/vt-peek.js`), one generic container that model, environment and
item pages will reuse.

- **Side** by default: 52 % of the viewport (held between 45 and 60 %), the page visible and usable beside it.
  **Expand** makes it the full viewport; collapse returns it to the side. Under 761 px it is always full-screen.
- **The hash holds the open stack**: `#/track/<id>?peek=kpi:<kpi>/point:<kpi>@<t>/run:<run_id>/item:<item_id>` (each id
  URI-encoded) and `&peekfull=1` when expanded. Each drill level is a history entry, so Back pops exactly one level and
  Back from the first level closes the peek; refresh restores it; expanding is not a history entry; Esc closes.
- **The breadcrumb inside the peek** records every level: Track › KPI › point › run › item. The track crumb closes the
  peek; any other returns to its level.
- **Keep-alive**: the peek lives outside the page's re-rendered root, and its views keep their elements (the chart
  keeps its ECharts instance and zoom) and redraw only what changed.
- **Entities**: wherever the drill-down prints a model or env value it is `<span data-entity="model:<id>">`, so hover
  cards attach later by event delegation.

## Addendum (lane K2, 2026-10-14)

Additive only. What real grasping data showed once its producer was wired in: its oracle is slow (`compute_mean_s`
in tens of seconds against the models' sub-second times, so its SPPM sits far below theirs), it emits two reference models at every build, its
whole-bench KPIs move only when a model completes the bench (five SPPM points), and its doc is ~1.8 MB. Built by lane K2
(`vibetracks/kpi/api.py`, `kpi-chart.js`).

### Producer files

- **`kpi.reference`** (optional): what the KPI's `labels.role: "reference"` points mean.
  `{"primary": "<model>", "is_bound": true|false, "models": {"<model>": "<words>"}, "meaning": "<words>"}`.
  - `primary` picks the model the line follows (and `summary.<kpi>.reference`); without it, the latest point's model.
    Two oracles emitted at every build never zig-zag into one line.
  - `is_bound: true` labels it **"ceiling (oracle)"**; false or absent labels it **"oracle"**, never "ceiling". This
    narrows the lane K addendum's "a ceiling": a reference is a bound only where its producer says so (grasping's
    oracle bounds success, not computation time or SPPM).
- **`kpi.reference_lines`** (optional): `[{"value": 50.0, "label": "one robot at the declared cycle time"}]`,
  static lines the producer wants for scale. Drawn dash-dot (the gate and target family, distinct from both) with their
  label at the right end, on the KPI's panel and its tile chart.
- **A `{"bench_version": …}` slice** (grasping's sealed header reading) is a slice value like any other: selectable
  in "Slice by" and listed as the producer emitted it. A bench separator comes only from `source.bench_version`
  changing on whole-bench points.

### Drawing

- **The y-domain** is the panel's measured points, then its gates, target and `reference_lines` within 3× the points'
  span of them (log panels measure in log space). The oracle never widens it.
- **A reference or static line outside the domain** is an edge label, `↑ oracle 40 s` hanging from the top or
  `↓ oracle 1.4 picks/min` standing on the bottom (illustrative values), at whichever end has fewer marks under it; the clipped points'
  `↑ value` convention.
- **The oracle line** sits at its latest value and steps only where that model's value changed between builds; a
  change after the last build is no step (there is no build to sit at). The tooltip lists every reference model's
  values and since when.
- **The run strip.** Under each panel, a 14 px strip with one mark per run of `runs_table.jsonl` that has a `t`: shape
  by `facets.lane`, hollow when `facets.counted` is false. In run order a run sits by its time between the neighbouring
  builds. A click lists that run, a brush across the strip lists the runs under it (a time range), in the peek as
  Track › KPI › runs › run › item; a drag elsewhere still zooms. No strip when the runs are already the points (ruckig:
  one point per run).
- **Moving slices.** The peek lists the KPI's slice series (non-reference) with two or more points in the window whose
  value changed, largest relative change first (|Δ| ÷ |first value|; slices of one KPI sit orders of magnitude apart, so absolute change buried the bin-clearing env behind trivial MuJoCo stages — dispatcher ruling, Oct 14), five shown and the rest one click away, each as "env
  clutter6d/hard · M4.dense-ft 8.16 → 14.6 picks/min" (the synthetic fixture's values). A click sets "Slice by" to that facet and
  value: the value's row is marked and its emitted points are listed.

### Read API

- `GET /kpi/doc` answers a strong `ETag` (the sources' paths, mtimes and sizes, and the server's start) with
  `Cache-Control: no-cache`, and `304 Not Modified` with no body to a matching `If-None-Match`. The page re-reads the
  doc every 30 s with it, so an unchanged doc costs no body.
- `GET /kpi/doc` carries `activity`: `[{run_id, t, lane, counted}]`, every run with a `t`, oldest first (the run strip).
- The peek's `runs` level reads `GET /kpi/runs?ids=` (a click) or `?from=&to=` (a brush), both ends included.
