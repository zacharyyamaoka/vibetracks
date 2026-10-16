# Vibe Tracks storybook

The component catalogue for Vibe Tracks (Zach, Oct 10: "start a storyboard so we can ensure we are taking a
component based approach … get the map working once and then we can reuse it"). Storybook 10 with the **html**
renderer: the home is plain strings and DOM, so a story renders the home's real files from
`vibetracks/home/static/` unchanged (no React wrapper, no copy). Dev-only: the home itself stays a no-build page.

```bash
npm --prefix /home/bam/vibetracks/storybook run storybook
```

Then http://127.0.0.1:6126/ and start at **Foundations › Introduction**. Toolbar: **Theme** (system / light / dark:
`html[data-theme]`, the home's own setting; the Storybook chrome follows it), **Data** (real / synthetic) and the
viewport (Phone 390, Tablet 768, Desktop 1440).

| Command (`npm --prefix /home/bam/vibetracks/storybook run …`) | What it does |
|---|---|
| `storybook` | dev server on 127.0.0.1:6126 |
| `test` | every story in headless Chromium: renders, play functions, axe at `error` |
| `build-storybook` | static build in `storybook-static/` (gitignored; holds real data if captured) |
| `shots` | screenshots every story, dark and light, from the static build (see `scripts/shoot.mjs`) |
| `fixtures` | rebuilds the committed synthetic fixtures with the home's own code |
| `capture` | captures real fixtures from a running home, GET only (default Stable :4394), into gitignored `fixtures/real/` |
| `geo` | rebuilds the map's boundary files: countries and provinces from Natural Earth, BC's waste reporting districts from the BC Data Catalogue (no Statistics Canada boundaries) |

## Structure

Four layers (docs/peps/0005, "Component conventions"); the sidebar shows them in this order. The layout follows IBM
Carbon's Storybook (getting started, elements, components, patterns; an overview page and a playground per component).

```
.storybook/       main.js (addons, feature switches), preview.js (home files, toolbars, docs theme),
                  manager.js + theme.js (brand "Vibe Tracks", the home's dark and light colours), preview.css
stories/
  foundations/    MDX docs pages: Introduction, Color, Typography, Spacing and radius, Elevation and motion,
                  Status language, Data and fixtures, Writing a story. blocks.js reads every value live from the CSS.
  components/     Components/<Name>: status dot, sparkline, state word, health, age badge, icon, KPI tile, side
                  peek, hover card, media viewer
  patterns/       Patterns/<Name>: KPI cards, hard gates, rung ladder, milestones, timeline, agent hours, agents
                  table, audit rounds, track header, tabs bar, README, lagging and leading chart, review item,
                  sidebar, sidebar tree, KPI progress chart and drill-down, pivot, project KPI panel, map
  pages/          Pages/<Name>: Home, Track, Project, Review, Track tabs, Rename in place
  _shared/        parts.js (a part from its props in the page's frame; a live host for parts that ask to re-render),
                  page.js (mount a page over a fixture set; derive a set from args), layers.js (each layer's canvas,
                  the 390 px state, figure frames), map.js, data.js
lib/home.js       answers a page's GETs from the fixture set (README and tab files as blob: URLs), mounts pages
```

Every component and pattern story file has `tags: ['autodocs']`, an `argTypes` entry with a control for every prop,
and the states **Default**, **Not measured**, **Stale**, **Long text** and **Phone · 390**. How to write one:
**Foundations › Writing a story**.

## Two kinds of component

- **Part**: a pure function `VT.ui.<part>(props) → HTML string` (`VT.ui.statusDot`, `VT.ui.sparkline`,
  `VT.ui.hardGates`, `VT.ui.sidebar` …), each with a JSDoc props shape and safe defaults. No lifecycle and no reads
  of `VT.doc`, `VT.S`, `localStorage` or `fetch`, so it survives the home's whole-page `innerHTML` re-render and its
  story renders it straight from the args.
- **Island**: a custom element (`<vt-map>`) for anything stateful or WebGL. Data goes in as a `.spec` property;
  selections come out as bubbling events. It works unchanged in the vanilla home, in React 19 (Clank) and here.

A new part is born in `stories/components/` or `stories/patterns/` with its states and play assertions, then the home
wires the same file. A story may side-effect import a home file `preview.js` does not load yet (`import '@home/x.js'`).

## Data

- `fixtures/synthetic/`: committed. Built by `scripts/make_fixtures.py` from `tests/fixtures/home` with
  `compose.build_home` / `detail.build_*`, the same inputs as `tests/test_home_detail.py`, plus nesting (t-subagent
  under t-busy, t-waiting under t-subagent) and t-claim's README, custom tab and vibe-kpi; paths normalised. The KPI,
  pivot and facet fixtures beside them come from the other `scripts/make_*.py` (each leaves the others' files alone).
- `fixtures/real/`: gitignored (BAM loop data; the repo is public). A chip on every page story names the set.
  Stable runs the main build, so r3-only fields (revisions) are absent there: the rename story pins synthetic.
- `fixtures/public/`: committed open data for the map, each file with a `.source.json` (URL, licence,
  retrieved date, definition).
- A component or pattern story's controls are the part's props; "From the fixture" stories pass the fixture's
  own documents the way the page does. A page story's controls are written into the document the page reads
  (`stories/_shared/page.js#derive`).
- `VITE_VT_SB_DATA=synthetic npm --prefix … test` runs everything on the committed set, as a fresh clone would.

## Accessibility

Components and patterns fail the gate on any axe violation but color-contrast (`stories/_shared/parts.js#PART`): axe
flags Claude Desktop's own muted ink below 4.5:1, which tokens.css copies verbatim on purpose; retuning it is Zach's
call. A story that turns one more rule off says why beside it (an author's README rendered as written; the account
menu's role="menu" over plain buttons, a gap reported for a fix). Pages report but do not fail
(`stories/_shared/page.js#HOME`).
