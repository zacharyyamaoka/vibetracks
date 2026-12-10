---
type: decision
id: "0006"
title: "Side peek and breadcrumb, standard and custom tabs, the README, the oracle ceiling, a stock pivot, hover cards"
package: vibetracks
status: accepted
date: 2026-10-14
tags: [decision]
---

# 0006 — Side peek and breadcrumb, standard and custom tabs, the README, the oracle ceiling, a stock pivot, hover cards

- **Status:** accepted for the Oct 14 build, on branch `claude/vibetracks-stable-preview-merge-c152e8`, not merged.
- **Date:** 2026-10-14, evening.
- **Builds on:** [0005](0005-runs-in-kpis-out.md).
- **Source:** Zach's Daily Note, Oct 14 2026, section "Important of top level KPIs", from about line 840. The grasping orchestrator routed it and agreed the data side.

## Zach's words

- "We use this principle of progressive disclosure that allows me to slowly drill in more and more... I like the Notion idea of having a pop-out side menu, preview, but then also the ability to kinda expand it to full screen... we should copy that... The breadcrumb can always track the drill down and help us return."
- "Maybe a couple of the tabs are standard, but then each track can maybe add its own HTML or something custom."
- "Important on the overview, we need a 'README' as well. The numbers are good for quantitative, but how to communicate the qualitative?"
- "For grasping the oracle is always very important... it kinda shows us the upper bound."
- "I don't like how the pivot table takes so long to load... show rollups... collapse all the dimensions to one, and then it rolls up, and then I can selectively expand certain groups... sort in descending/ascending order of values... I feel like I am kind of having to reinvent the wheel here."
- "This tooltip is very helpful, but I would like it to be even more media rich, and when I click it... a 'Model page' that has an interactive explanation of how that model works, 'Bret Victor style'." His reference is Fusion 360's hover card.

## Decisions

1. **One drill-down container: the side peek.** This is Notion's side peek.
   - Any drill-down opens on the right while the page stays visible.
   - An expand control turns it into the full page.
   - A breadcrumb inside it records every level, for example Track › KPI › point › run › item. Clicking a crumb returns to that level.
   - The URL hash holds the open stack. Back pops one level, refresh restores the stack, and Esc closes the peek.
   - The KPI drill-down, item detail, and model or environment pages all use the same container. It is called `VT.peek` and is built in lane K.
2. **Tabs.**
   - The standard tabs come first and stay the same on every track.
   - A track may add its own tabs with `vibe-tabs: [{title, path: <abs .html>}]`.
   - A custom tab is self-contained HTML rendered in a sandboxed iframe (`allow-scripts`, no same-origin), served by `GET /trackfile?track=<id>&kind=tab&i=<n>` (vibetracks/home/trackfile.py): only files the note declares, addressed by index and never by path, with a size cap and a `CSP: sandbox allow-scripts` header so it stays sandboxed even when opened directly. The README uses the same route with `kind=readme`.
   - A track with `vibe-kpi` gets a standard **Results** tab: the pivot over its run table.
3. **README.**
   - `vibe-readme: <abs path .md>` is rendered at the top of the Overview. It carries the qualitative story; the KPIs below it carry the numbers.
   - The track's own loop maintains the file. For grasping that is `~/.local/share/grasp_bench/out/kpi/README.md`, kept by the runner-monitor loop.
   - It is rendered with a stock Markdown parser and sanitiser, never a hand-written one.
4. **The oracle ceiling.**
   - Series points with `labels.role: "reference"` are drawn as a labelled upper-bound line on each KPI panel, and on slices when the point carries a `slice`.
   - They are never drawn as a marker, and never as the champion.
5. **The pivot is a stock engine: FINOS Perspective** (Apache-2.0, WebAssembly).
   - It provides collapsible group-by trees, sorting by any value, and is fast on large tables.
   - Cell values are ratio-of-sums. Each cell is a weighted mean of the per-run ratio, weighted by the ratio's denominator, which equals Σnum / Σden exactly.
   - The default sort is rung order, taken from the facet catalogs' `order`. Roll-up groups come from their `group` field: environment → tier, model → family.
   - Rejected alternatives:
     - AG Grid: grouping and pivot are Enterprise, so paid.
     - TanStack Table: headless, so we would build the pivot UI ourselves, which is the wheel he doesn't want to reinvent.
6. **Hover cards, Fusion 360 style.**
   - Any element marked `data-entity="<facet>:<id>"` gets a card: title, group chip, a 2–4 sentence summary and one image.
   - A click opens the entity's page in the side peek.
   - The data is the facet catalogs (`vt-facet-catalog/1`, with entries `{id, family, title, summary, image, page, order, group}`), declared in `kpi_catalog.json` as `facet_catalogs` and served at `GET /kpi/facets?track=`.

## Rejected

- **A modal dialog for drill-down.** It hides the page you came from, and Zach asked for the peek.
- **A hand-written pivot.** His own words above.
- **Rendering a track's custom HTML in the page's own origin.** A track's page could then read the home's API. The iframe sandbox stops that.
