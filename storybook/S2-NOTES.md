# Notes for lane S2: props-driven components (done, Oct 14)

Lane S1 left one row per part: today's signature and the `VT.ui.<part>(props)` it should become. Lane S2 made each
change in `vibetracks/home/static/`, behaviour-preserving (the live page's HTML is identical before and after on ten
views, with the backend's answers replayed from one recording), and rewired every Components and Patterns story to
render the part from its args. This file stays as the record of what moved where.

| Layer | Was | Now | Where |
|---|---|---|---|
| Component | `VT.sd(kind, title)` | `VT.ui.statusDot({ kind, title })`; an unknown kind is a labelled "?" | core.js |
| Component | `VT.sparkline(points, { w, h, … })` | `VT.ui.sparkline({ values, target, width, height, label, better, stale })` | core.js |
| Component | `VT.stateWord(track, { plain })` | `VT.ui.stateWord({ word, why, dot, needCount, waitingSeconds, waitTitle, href, plain })`; the page derives the props with `VT.stateProps(track, doc)` | core.js |
| Component | `VT.health(color)` | `VT.ui.health({ color })` | core.js |
| Component | `VT.ageBadge(seconds, title)` | `VT.ui.ageBadge({ seconds, title })` | core.js |
| Component | `VT.ic(name, cls)` | `VT.ui.icon({ name, size, cls })`; an unknown name is a dashed placeholder | core.js |
| Component | private `tile(k)` | `VT.ui.kpiTile(kpi)` | kpi-panel.js |
| Pattern | `kpiCards(soft)`, `kpiRows(soft)` | `VT.ui.kpiCards({ kpis, view, sparkWidth })` | track.js |
| Pattern | `gates(list)` | `VT.ui.hardGates({ gates })`, one root (`vt-gates`) in every state | track.js |
| Pattern | `roadmap(t, d)` (fetched inside) | `VT.ui.rungLadder({ roadmap, error, status, rung })`; the page reads the roadmap | track.js |
| Pattern | `milestoneLadder(ms)` | `VT.ui.milestones({ milestones })` | track.js |
| Pattern | inside `activity(t, d)` | `VT.ui.timeline({ events })`, `VT.ui.agentHours({ days })` | track.js |
| Pattern | `agentsTab(t, d)` | `VT.ui.agentsTable({ sessions, agents })` | track.js |
| Pattern | `auditorTab(t, d)` (module state, loadText inside) | `VT.ui.auditRounds({ audits, open, bodies })` | track.js |
| Pattern | `header(t, d, tab)` | `VT.ui.trackHeader(props)`, `VT.ui.needsBanner(props)`, `VT.ui.tabsBar({ tabs, selected, label })` | track.js |
| Pattern | `chart(doc)` (fetched inside, read Date.now) | `VT.ui.laggingLeadingChart({ northStar, leading, days, descriptor, roadmap, today, width })` | project.js |
| Pattern | `itemCard(item, doc, project)` | `VT.ui.reviewItem({ item, track, trackTitle, channel, project })` | review.js |
| Pattern | `VT.pages.sidebar.render(route)` (read VT.doc, VT.S) | `VT.ui.sidebar({ doc, route, width, collapsed, folded, seenAt })` | sidebar.js |

What is left inside a part, on purpose: `VT.ago` and the age helpers read the clock (a story fixes it with
`parameters.clock`); the sidebar's rename state is `VT.editing` (rename.js); `VT.readme.block` reads its own file once
per mtime (a kept cache, so the page's 10 s re-render never refetches it).

The harness notes are resolved: the page-and-isolate harness (`lib/home.js#isolate`, the old `_shared/parts.js`) and
the re-export shims (`stories/home/_page.js`, `stories/viz/_map.js`, `stories/viz/data.js`) are gone; the per-mount fetch
cache stays for Pages stories; the gallery stories take their lists as args; the home's comments name the stories'
current paths.
