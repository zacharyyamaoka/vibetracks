# The views: one consolidated set (from every earlier proposal)

# The views, finalised: one page, these parts, and what each reads

**Oct 25: one concept, a track.** Zach, verbatim: "Right now we have this concept of Projects. Let the BAM robotics page
looks different from the other tracks. Please get rid of that. for me lets just have one concept. that of a track.
tracks can have children tracks. that is all that is needed to know." So a top-level track is a track like any other:
the same page, the same sidebar row, the same memory rule (PEP 0011 §14). The rows below say what changed.

**The short version:**

- **Yes, earlier proposals exist,** and you picked five times since Oct 14: tabs + README + peek + pivot (Oct 14), the Notion sidebar V1 (Oct 16), the Spec tab and the "tree is the spec" process (Oct 16), and the V2 side panel (Oct 20).
- **The Oct 9 area rounds were never picked,** so their defaults stand (Home, Review, Track; the Project area became the track page, Oct 25).
- **Under PEP 0011 every part reads one bundle** (`bundle.json` → `state.json` → `tracks/<id>.json`, evidence by ref), so the same page runs locally, in an export, online and on a phone. Only the data present and the capabilities differ; a control without its capability is absent, not greyed.
- **What changes:** four surfaces are retired, three proposed tabs fold into existing ones, and agent changes show as proposals you accept or reject (superseded Oct 26, PEP 0011 §16: an agent's change is applied as a person's is, and the page says who made it).
- **What's new:** one part, Sharing (view-only in v1).

**The proposals found** (Aug 25 → Oct 20), all under `/home/bam/vibetracks/reports/media/`, plus `docs/peps/0001`–`0010`:

- `vibetracks-area-{home,sidebar,track,project}-2026-10-09/`, `vibetracks-review-proposals-2026-10-09/`
- `vibetracks-sidebar-notion-2026-10-16/`, `vibetracks-runs-in-kpis-out-2026-10-14/`
- `vibetracks-feature-tree-2026-10-16/`, `vibetracks-bottom-panel-2026-10-20/`
- `vibetracks-linear-proposals-2026-10-06/`, `vibetracks-analysis-dashboards-2026-10-10/`
- `vibetracks-storyboard-maps-kpis-2026-10-10/`, `evo-dashboard-study-2026-10-06/`

## The final set

| Part | Pick or default | Under 0011 | Reads |
|---|---|---|---|
| **Sidebar** | **Picked Oct 16:** Notion V1. A row is a track; dot → chevron on hover; ··· holds the row actions. **Oct 25:** one tree of tracks, a top-level track a row like any other | **Keep.** Cut the V2/V3 switcher. "Other sessions" is a local count only. "New track" prints `vt new … [--parent]`; a row's ··· has "New sub-track…"; a leaf is simply a row (no "No sub-tracks" line). Drag-to-reassign comes later as a `bind` (local `edit` capability) | `state.json` tracks, rollup, children |
| **Home** | **Decided Oct 6/9:** the Linear ledger, Rows / Table / Board / Cards behind Display, Active / Done / All. **Default, never built:** the Oct 9 V1 decisions strip plus V2's 7-day spin strip | **Keep and build the default.** Each row answers the PEP 0010 question: state dot · title · moving (7-day strip) · improving (headline value and 7-day change, or "no measurement in 7 d") · waiting (count). The decisions strip on top opens Review. If P8 wants fewer views, cut Cards first | `state.json` (`answer`, `headline`, `rollup`) |
| **Review (needs you)** | **Decided Oct 6:** Zen, media first, "(Recommended)" first. **Default, never built (Oct 9):** V1 Inbox → Zen, grouped by top-level track (Oct 25), collapsed to one line each | **Build the default.** The one-line ask leads; the full question opens below it. Answers are `answer` records (local `answer` capability); online it is a read-only list. Per-track review is the same view with `?track=`. Cut the old plugin dashboard's N1–N6 (removed Oct 25) | `tracks/<id>.json` needs (group, age, question, media, default) |
| **A track with sub-tracks** (the Project page until Oct 25) | **Decided Oct 25 (Zach):** "lets just have one concept. that of a track. tracks can have children tracks". Before: the north star over the tracks' leading KPIs, then the Lead/Lag Ledger | **The track page every track has** (PEP 0011 §14), in the same order, plus **Sub-tracks** at the end: the subtree's roll-up in one line (vt state's word, counts, what waits, the newest activity), then each direct sub-track with the Home's moving, improving and waiting. A headline read ` in <child>` is a tile of the KPIs section naming that sub-track; a click opens its drill-down on that sub-track's page. Its own KPI tiles, features and tests open the side peek exactly as a leaf's do. One route, `#/track/<id>`: an old `#/project/<id>` link is rewritten to it in place. Memory filed on a parent shows on every track under it, "from" that track. The map and the KPI panel stay components, wired only when a producer writes the numbers (0 of 11 measured). "New track" runs `vt new` | the track's and its children's track files |
| **Track · Overview** | **Picked Oct 14:** README, then KPIs and gates, then roadmap; click a chart to drill down. **Default:** V3's Define for a track with no KPI. **Oct 27 (Zach: "The overview page should really almost feel like a landing page"; PEP 0014):** a landing page, the KPIs above the README, arranged by the note's `vibe-kpi-layout`; three variants behind the Prototype drop-down, V1 the default. **Oct 26 (PEP 0011 §16):** no proposals, an agent's edit applies as a person's does | **A landing page (PEP 0014):** "added by agent" first when an agent added the track (Reject where `edit` is on) → the **hero** (the README's lead, vt state's word and its three answers) → the **KPIs**, one data-ui dashboard: the first KPI or two large, then the groups and sub-groups as rows (name · now · change over 7 d · sparkline · target) that fold, a KPI no producer writes "not measured yet", the rest in a folded Other, a **claimed** column styled apart; rows drag to rearrange where `edit` is on, and an agent's layout applies as a person's does → the **README** (sections folded after their first paragraph, media inline) → Define → **destination** (goal; each done-when met, unmet or unknown; due; no proposals since Oct 26, PEP 0011 §16) → **gates as a rung ladder by `order`**, next leg marked → **rules of the road and dead ends** (memory, the tracks above first) → sub-tracks (a parent's: §14). Define is the empty state: which contract files are missing | `tracks/<id>.json` (`kpi_layout`) |
| **Track · Results** | **Picked Oct 14:** a Perspective pivot over runs, rung order, roll-ups, full screen | **Keep.** Pivot numbers are labelled "from rows"; headlines always come from state | `refs.kpi[].runs` |
| **Track · Spec** | **Picked Oct 16:** the feature tree, re-run from any node, four views, debug runs | **Keep.** Results live in the space (`producers/spec-<slug>/`). Release runs (clean, declared branch) count; lane runs show apart, never counted. Re-run is local only | spec tree ref, `vt-process/1` |
| **Track · Activity** | **Kept by Zach Oct 9.** **Default splice:** V5's derived KPI-move events and filter chips | **Keep.** The source becomes `vt-event/1`, so Codex and any agent show up. Claims (styled "claimed") and audit rounds are timeline events. A session's churn is one entry per day (its subagents' folded in), and producer and test runs are entries with their own chip (round 3, Oct 25). In an export, entries made from sessions appear only when the share includes session rows | `timeline`, `worked_daily` |
| **Track · Agents** | **Decided Oct 9:** provider, model, account, branch, join, state, worked, Open | **Keep.** Every field comes from events; live reads yes, no or unknown (from the live file), and unknown has its own dot. "Open" is the adapter's `open[]` (local only). Accounts show here and nowhere else, and never in an export: the column stays at every desktop width (beside the side panel too) and rides in the row on a phone. A subagent folds under its parent, an untitled one reading "subagent of <parent>", and a fork or moved copy (`copy_of`) under its original (round 3, Oct 25) | `sessions` |
| **Track · Auditor** | **Decided Oct 6**, kept Oct 9 | **Keep.** The tab is the claims of kind `audit` (verdict, model, effort, file), recorded by the session that ran the audit. Existing audit files are backfilled once (N7) | `claims` |
| **Track · Reports** | **Asked Oct 9:** "another tab for Reports" | **Keep**, when the note declares `vibe-reports`: newest first. Off in exports unless the share includes reports | `refs.reports` |
| **Track · custom tabs** | **Picked Oct 14:** `vibe-tabs`, a sandboxed iframe (`allow-scripts`, no same-origin) | **Keep.** Rich producer views (a bench's matrix, proof trees) live here. Off in exports unless the share includes tabs | `refs.tabs` |
| **Side peek** | **Picked Oct 14:** Notion's peek, expandable, breadcrumb KPI › point › run › item. **Oct 27 (Zach: "the drill in should really focus on just that one"; PEP 0014 §1.6):** the KPI level draws that KPI alone, "Compare with…" adds one more on demand, then its distribution, the KPIs under it, agent hours per day against it, the runs behind its latest reading | **Keep** as the one drill-down container. With the side panel docked, the peek opens beside it, at the panel's left edge, so both stay usable (decided in round 3, Oct 25: the panel had opened hidden under the peek); on a phone both are full width and the peek is on top. **Merge:** the Oct 10 Evidence Card's blocks (headline, slices, distribution, failure Pareto, worst cases, trend, raw) become its run and item levels. Items marked "on <machine> only" when they are local | evidence refs |
| **Side panel (run panel)** | **Picked Oct 20:** V2, Claude's side panel | **Keep.** Cut V1, V3 and the Prototype drop-down at merge. Processes and live logs are local only; an export shows Test results and Output only if the bundle holds them | `vt-process/1`, spec results |
| **Display popover** | **Picked Oct 6** | **Keep.** View state only | — |
| **Account menu / Settings** | **Decided Oct 6:** bottom-left, as in Claude | **Keep.** Agent providers come from the installed adapters; machines from the live files ("as of"). **New: Sharing:** the share list, each audience and include levels, and "View as…" | `state.json` inputs, the share files |
| **Sharing (new)** | **Asked Oct 20:** shared tracks with permissions; easy public company dashboards | **Build, view-only in v1.** The track's ··· → "Share…" shows which shares cover it and offers "View as public / a person" (= `vt serve --as`). A public or company dashboard is the same page at `/s/<space>/<share>/`, listing its tracks one by one. Edit for other people waits for folder-sync's per-person keys (PEP 0011 §12) | share files, the export bundle |
| **Stable/Preview chip** | PEP 0004 | **Keep**, local only | — |
| **`vt status`, `vt brief`, `vt export`, Obsidian Base** | **Accepted in PEP 0010** | **Build.** They are thin readers of the bundle. The Base reads the notes' front matter; the space stays outside the vault by default | the bundle, the notes |
| **Storybook** | **Rebuilt Oct 14** | **Keep** as the views' dev gate, on fixture bundles | `fixtures/spaces` |

## Cut or folded

- **The old plugin dashboard** ("Agent work", Proposal A), Needs N1–N6 and the roadmap widget. **Removed (Zach, Oct 25):** Vibe Tracks is a standalone application; the plugin is tagged, not in the tree (N3).
- **Aug 25 Graph / Kanban / Focus panel.** Tag, then remove (N3). Its feature notes survive as the Spec tab's features.
- **Remote hub app** (`remote/static`): goes with the git share (P4). PEP 0003's meaning stays: another machine is "as of".
- **Experiments tab:** folded into Results, plus a best-so-far line in the KPI drill-down, plus dead ends in memory.
- **Define tab:** folded into the Overview's empty state.
- **Per-track Review tab:** folded into Review with `?track=`.
- **Evidence Card as its own contract (`vt-analysis/0`):** folded into `vt-kpi/1` evidence, shown in the peek.
- **Sidebar V2/V3 and run panel V1/V3:** removed once their picks merge.

## Rules every part follows

- It reads the bundle only and never computes a state word, headline or needs count.
- A control with no capability is absent, not greyed out.
- Freshness is always shown ("computed on <machine> as of T" locally, "as of T" in an export).
- Null reads "not measured", never 0; an unknown live state reads "unknown", never idle.
- What was claimed is styled apart from what was computed, and "added by agent" is styled apart from the note.
