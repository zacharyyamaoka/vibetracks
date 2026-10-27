#!/usr/bin/env python3
"""Build the PEP 0013 stage-1 report: Vibe Tracks' KPI head on data-ui.

    python3 docs/report/build_dataui_stage1_report.py

Reads the captures docs/report/capture_dataui_stage1.mjs wrote to the main checkout's
reports/media/vibetracks-on-data-ui-2026-10-26/ (real data: excluded from git), plus this checkout's PEP, .base and
VENDOR.json, and writes reports/media/vibetracks-on-data-ui-2026-10-26.html beside them: one self-contained page (the
screenshots and the hero video inline; the GIF fallback a sibling file). Stdlib only.
"""

from __future__ import annotations

import base64
import html
import json
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
MEDIA = Path("/home/bam/vibetracks/reports/media")
NAME = "vibetracks-on-data-ui-2026-10-26"
SRC = MEDIA / NAME
OUT = MEDIA / f"{NAME}.html"


def b64(path: Path, mime: str) -> str:
    return f"data:{mime};base64,{base64.b64encode(path.read_bytes()).decode()}"


def img(name: str, alt: str) -> str:
    return f'<img src="{b64(SRC / name, "image/jpeg")}" alt="{html.escape(alt)}" loading="lazy">'


def esc(s: str) -> str:
    return html.escape(s)


# the lane's commits since it left main, read from git (never typed in, so the list cannot go stale)
commits = subprocess.run(["git", "-C", str(REPO), "log", "--reverse", "--format=%h", "main..HEAD"], capture_output=True, text=True, check=True).stdout.split()
vendor = json.loads((REPO / "vibetracks/home/static/vendor/data-ui/VENDOR.json").read_text())
base_text = (REPO / "vibetracks/home/static/track-kpis.base").read_text()
sample = json.loads((SRC / "dataset-sample.json").read_text())
rows_json = json.dumps(sample["sample"][1], indent=1, ensure_ascii=False)

SEAM = """<svg viewBox="0 0 980 300" role="img" aria-label="The seam: Vibe Tracks builds the dataset and owns the .base; data-ui draws them" class="seam">
<defs><marker id="ar" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0,0L10,5L0,10z" class="ah"/></marker></defs>
<rect x="10" y="20" width="200" height="120" rx="10" class="vt"/>
<text x="110" y="48" class="h">the bundle</text><text x="110" y="70" class="t">track file: vt state's</text><text x="110" y="88" class="t">latest, change, runs</text><text x="110" y="106" class="t">producer catalog +</text><text x="110" y="124" class="t">kpi_series.jsonl</text>
<rect x="260" y="20" width="200" height="120" rx="10" class="vt"/>
<text x="360" y="48" class="h">static/dataui.js</text><text x="360" y="70" class="t">kpiDataset(doc, track)</text><text x="360" y="88" class="t">pure, reshapes only</text><text x="360" y="106" class="t">(P6: computes nothing</text><text x="360" y="124" class="t">vt state did not)</text>
<rect x="510" y="10" width="200" height="66" rx="10" class="seamb"/>
<text x="610" y="36" class="h">DATASET</text><text x="610" y="58" class="t">vt-dataui-kpis/1</text>
<rect x="510" y="86" width="200" height="66" rx="10" class="seamb"/>
<text x="610" y="112" class="h">.BASE</text><text x="610" y="134" class="t">static/track-kpis.base</text>
<rect x="760" y="20" width="210" height="120" rx="10" class="du"/>
<text x="865" y="48" class="h">vendored data-ui</text><text x="865" y="70" class="t">&lt;data-views&gt; kpi + chart</text><text x="865" y="88" class="t">a954c87, pinned, sha256</text><text x="865" y="106" class="t">replaced whole,</text><text x="865" y="124" class="t">never patched</text>
<path d="M210,80 L258,80" class="ln" marker-end="url(#ar)"/><path d="M460,60 L508,45" class="ln" marker-end="url(#ar)"/><path d="M710,45 L758,65" class="ln" marker-end="url(#ar)"/><path d="M710,118 L758,95" class="ln" marker-end="url(#ar)"/>
<rect x="10" y="190" width="700" height="96" rx="10" class="vt dim"/>
<text x="360" y="216" class="h">Vibe Tracks keeps</text>
<text x="360" y="240" class="t">the shell, sidebar, tabs, URL · tracks and sub-tracks · rename, answer, accept, re-run, stop</text>
<text x="360" y="260" class="t">sync and accounts · the side peek's drill-down (until stage 2) · gates' ladder, memory, Agents</text>
<text x="360" y="278" class="t">VT.keep: the &lt;data-views&gt; live in kept hosts, so the 10 s re-render never rebuilds them</text>
<rect x="760" y="190" width="210" height="96" rx="10" class="du dim"/>
<text x="865" y="216" class="h">re-vendor</text><text x="865" y="240" class="t">tools/vendor_data_ui.py</text><text x="865" y="260" class="t">then the contract test</text><text x="865" y="278" class="t">+ the browser check</text>
<text x="610" y="176" class="k">the contract (PEP 0013 §2): fixed</text>
</svg>"""

survive = [
    ("Notion-style spacing", "one calm grid of cards, 10 px gaps, Vibe Tracks' own tokens mapped onto data-ui's (dataui.css); status line and chart bar off by data-ui's own <code>status: false</code> / <code>controls: false</code> (CONTRACT §18), no CSS override", "screenshots below, light, dark, 390 px"),
    ("Computed roll-ups: the number is vt state's", "the newest row of each card IS vt state's latest; newer rows (candidates, lane runs) are left out", "oracle vs page: every card on 2 real + 2 synthetic tracks; unit test \"never a newer row\""),
    ("The delta is vt state's 7-day change", "<code>compare: {against: base_7d}</code>, <code>base_7d = latest − change</code>", "oracle vs page; mutation: <code>against: previous</code> turns the gate red"),
    ("Which-way-is-better colouring", "<code>better: better</code>, each card from its own row; good / bad inks are the page's --success-ink / --danger-ink", "computed colour of every delta, light and dark (\"+9.5 KB\" is red: bytes up is worse)"),
    ("Hollow marks for estimates", "the chart's own hollow-by-basis; sparklines too", "Vega scenegraph: 5 hollow of 26 on the synthetic t-claim"),
    ("Noisy / trust labels", "a <code>mark</code> column from the catalog's <code>marks.hollow_by</code> (data-ui: trust: noisy) + a fillOpacity layer; the foot says what filled and hollow mean, in the catalog's words", "unit test (noisy → hollow, basis stays measured); mutation: dropping the rule turns the gate red"),
    ("\"—\" with a reason, never 0", "a not-measured card is one row with <code>{value: null, why}</code>", "oracle + page on 6 live tracks with unmeasured KPIs (vibetracks, rig, detection, tycoon-crm, …)"),
    ("Sensible significant figures", "<code>format: {digits: 3}</code> (data-ui's, integer part never cut), the stored value on hover; float noise stripped in the dataset (0.1 + 0.2 → 0.3)", "\"41.70000000000002\" in the bundle reads \"+41.7\"; oracle rounds like Intl (it first disagreed on 1102.5 and was corrected)"),
    ("\"computed from N runs\" is runs, never n (V-01)", "the cell's <code>n</code> is <code>latest.runs</code>; n is on hover", "unit test; page \"computed from 20 runs\" on aruco-studio"),
]

lost = [
    ("The L0 tile's \"best 120\", formula line and L0 tag", "G-6 (card tag), a card sub-line from a property: new request G-16"),
    ("Target, gate and oracle lines on the history", "G-12: a data-driven rule stretched the domain (1 s target over 120-240 ms data flattened it), so it is left out"),
    ("Exact zero reads \"±0 ms vs 7 d ago\" (was \"no change · 7 d\")", "G-8"),
    ("Durations: ruckig's time to signal reads \"6,508 min\" (was \"4.5 d\")", "G-5"),
    ("A not-measured card's foot says \"the producer's number · Oct 25\"", "G-17 (new): data-ui's foot for a missing value"),
    ("A lines KPI (claudeparty) is one card per platform, not one tile with a legend", "G-15"),
    ("Storybook still draws the classic head", "Storybook does not load dataui.js; the classic head is the fallback until promotion"),
]

stock = [
    ("KPI tiles (L0 + L1)", "kpi-chart.js headOf: vtk-tile buttons, SVG sparklines", "<code>type: kpi</code> → <code>&lt;data-kpi&gt;</code>, <code>&lt;data-sparkline&gt;</code>", "vt state's number and change; tone by direction; runs not n; — with reason"),
    ("L0 mini chart (history)", "kpi-chart.js miniSvg (plain SVG, label placement)", "<code>type: chart</code> (Vega-Lite) with a layer", "every reading in run order; hollow estimates and noisy; click → drill-down"),
    ("Number formatting", "core.js VT.fmtKpi", "data-ui <code>fmtNum</code> with <code>format.digits</code>", "3 significant figures; never 0 for a non-zero; percent in points"),
    ("Keeping state across the 10 s re-render", "VT.keep (kept hosts)", "unchanged (stock seam): <code>&lt;data-views&gt;</code> mounted into kept hosts", "no flicker, no re-fetch on a poll"),
    ("A card's click", "data-act=kpiopen → VT.peek", "unchanged (stock seam): capture-phase listener → VT.peek", "Vibe Tracks' drill-down, not data-ui's peek (G-9)"),
    ("Gate chips, level-2 list, read-in headline tile", "kpi-chart.js, track.js", "unchanged (stock seam)", "as before"),
]

stages = [
    ("1", "KPI head + history (Overview)", "<b>built</b> on the lane", "type: kpi + type: chart over vt-dataui-kpis/1", "G-1…G-9, G-12, G-15"),
    ("2", "Runs explorer (Results tab)", "next", "vt-dataui-runs/1: table / pivot / chart tabs, a facets rail; the drill-down moves to data-ui", "pivot Ratio (G-11), drill stack (G-10)"),
    ("3", "Test results and history (Spec, Commits)", "after 2", "vt-dataui-tests/1: test × commit pivot, ledger table", "categorical cell colour; commit-order columns"),
    ("4", "Track overview dashboard", "after dashboards land on data-ui main", "<code>&lt;data-dashboard&gt;</code> over tracks + kpis + runs with links and roll-ups", "parents without runs in a roll-up (G-13)"),
]

gaps = [
    ("G-1", "Hollow by a label (catalog <code>marks.hollow_by</code>, e.g. trust: noisy), not only by basis", "mark column + fillOpacity layer"),
    ("G-2", "The kpi headline's built-in history draws no hollow marks", "no groupOrder; History is its own view"),
    ("G-3", "Percent display for a share column (<code>format: percent</code>)", "dataset writes ×100, unit %"),
    ("G-4", "A share inside (0, 1) never printed 0 % or 100 % under digits (99.99 → \"100\")", "none needed today; the oracle would catch it"),
    ("G-5", "Duration display (min → h / d)", "none"),
    ("G-6", "A card tag without groupOrder (\"headline\", \"L0\")", "the history's title names the headline"),
    ("G-7", "An embedded view with no chrome (status line, chart Encode bar)", "<b>done in data-ui</b>: CONTRACT §18 (<code>status</code>, <code>controls</code>; lane/embed-chrome, merged at 1e73a7a); Vibe Tracks' override CSS is deleted"),
    ("G-8", "Exact zero change as \"no change\"", "none"),
    ("G-9", "A host-routed open: a cancelable <code>data-views-open</code> or <code>open: host</code>", "capture-phase listener"),
    ("G-10", "The peek's drill stack (breadcrumbs, expand to page)", "stage 2"),
    ("G-11", "Pivot Ratio (<code>value.per</code>)", "stage 2"),
    ("G-12", "Data-driven guides that never stretch the domain; off-scale line as an edge label; bench_version separators", "no target line yet"),
    ("G-13", "Parent tracks without runs in a roll-up", "stage 4"),
    ("G-14", "Live update (a pushed or watched reload)", "the page feeds el.data on change (works)"),
    ("G-15", "One card with several lines (a legend in the tile)", "one card per line"),
    ("G-16", "A card sub-line from a property (best, formula)", "dropped from the card; in the drill-down"),
    ("G-17", "A missing value's foot says \"the producer's number\"", "none"),
]


def table(head: list[str], rows: list[tuple], cls: str = "") -> str:
    return (f'<div class="tw"><table class="{cls}"><thead><tr>{"".join(f"<th>{h}</th>" for h in head)}</tr></thead><tbody>'
            + "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows) + "</tbody></table></div>")


page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Vibe Tracks on data-ui</title>
<style>
:root{{--bg:#fcfcfb;--fg:#0b0b0b;--mu:#52514e;--li:rgba(11,11,11,.1);--su:#fff;--ac:#2a78d6;--ok:#2f7a4a;--bad:#8e2626;--vt:#eef4fc;--du:#f1f7f2;--seam:#fff6e5}}
@media (prefers-color-scheme:dark){{:root{{--bg:#0d0d0d;--fg:#f0efec;--mu:#c3c2b7;--li:#2a2a2a;--su:#1a1a1a;--ok:#6fbf8b;--bad:#ec7e7e;--vt:#14202e;--du:#14231a;--seam:#2b2312}}}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--fg);font:15px/1.55 system-ui,"Segoe UI",Roboto,sans-serif}}
main{{max-width:1120px;margin:0 auto;padding:28px 16px 80px}}h1{{font-size:26px;margin:0 0 6px}}h2{{font-size:19px;margin:40px 0 10px;padding-top:12px;border-top:1px solid var(--li)}}
h3{{font-size:15px;margin:20px 0 8px}}p,li{{max-width:860px}}.mu{{color:var(--mu)}}code{{font:13px ui-monospace,Menlo,monospace;background:var(--li);padding:1px 4px;border-radius:4px}}
.verdict{{background:var(--su);border:1px solid var(--li);border-left:4px solid var(--ok);border-radius:10px;padding:14px 18px;margin:14px 0}}
.verdict b{{font-size:17px}}nav{{display:flex;flex-wrap:wrap;gap:12px;font-size:13px;margin:10px 0}}nav a{{color:var(--ac);text-decoration:none}}
video,img{{max-width:100%;border:1px solid var(--li);border-radius:8px;display:block}}figure{{margin:12px 0}}figcaption{{font-size:13px;color:var(--mu);margin-top:6px}}
.pair{{display:grid;grid-template-columns:1fr 1fr;gap:14px}}@media(max-width:800px){{.pair{{grid-template-columns:1fr}}}}
.tw{{overflow-x:auto}}table{{border-collapse:collapse;width:100%;font-size:13.5px;margin:8px 0}}th,td{{text-align:left;vertical-align:top;padding:7px 9px;border-bottom:1px solid var(--li)}}th{{font-weight:600;color:var(--mu)}}td:first-child{{white-space:nowrap}}
pre{{background:var(--su);border:1px solid var(--li);border-radius:8px;padding:12px;overflow:auto;font:12.5px/1.45 ui-monospace,Menlo,monospace;max-height:520px}}
details{{margin:10px 0}}summary{{cursor:pointer;color:var(--ac)}}.kv{{display:grid;grid-template-columns:max-content 1fr;gap:4px 14px;font-size:14px}}
.seam{{width:100%;height:auto;background:var(--su);border:1px solid var(--li);border-radius:10px}}.seam .vt{{fill:var(--vt);stroke:var(--li)}}.seam .du{{fill:var(--du);stroke:var(--li)}}.seam .seamb{{fill:var(--seam);stroke:#c98a00;stroke-width:1.5}}
.seam .dim{{opacity:.85}}.seam text{{fill:var(--fg);text-anchor:middle;font:13px system-ui,sans-serif}}.seam .h{{font-weight:700;font-size:14px}}.seam .t{{fill:var(--mu);font-size:12px}}.seam .k{{fill:#c98a00;font-size:12px;font-weight:600}}
.seam .ln{{stroke:var(--mu);stroke-width:1.5;fill:none}}.seam .ah{{fill:var(--mu)}}
.ok{{color:var(--ok);font-weight:600}}.need li{{margin:6px 0}}
</style></head><body><main>
<h1>Vibe Tracks on data-ui · stage 1</h1>
<p class="mu">2026-10-26 · PEP 0013 · lane <code>claude/vibetracks-dataui</code> in <code>/home/bam/vibetracks-dataui</code></p>
<div class="verdict"><b>A track's KPI head and its history are now data-ui views over a Vibe Tracks dataset and .base file</b>, with vt state's numbers proved equal to the producers' on 2 real and 2 synthetic tracks.
<br><span class="mu">On <code>claude/vibetracks-dataui</code> at <code>{commits[-1]}</code>, <b>green and ready for the merge Zach approved</b> (the orchestrator merges); data-ui pinned at <code>{vendor['commit'][:7]}</code>, <b>{'on data-ui main' if vendor['on_main'] else 'NOT on data-ui main'}</b> (dashboards §17 + embedded chrome §18). All 16 live tracks with KPIs draw it on the lane's Preview with no page error.</span></div>
<nav><a href="#hero">Hero</a><a href="#ba">Before / after</a><a href="#survive">What survived</a><a href="#lost">What changed</a><a href="#seam">The seam</a><a href="#stages">Stage plan</a><a href="#gaps">data-ui gaps</a><a href="#checks">Checks</a><a href="#next">Needs you</a></nav>

<h2 id="hero">The real page, on the lane</h2>
<figure><video autoplay muted loop playsinline controls preload="auto" src="{b64(SRC / 'hero-small.webm', 'video/webm')}"></video>
<figcaption>Recorded headless from this lane's <code>vt serve</code> on the frozen real snapshot (18 s): data-ui's track, its nine cards and the history in run order; a card's click opens Vibe Tracks' own drill-down; then objectdb's percent and Tests heads. No video? <a href="{NAME}/hero.gif">GIF fallback</a>.</figcaption></figure>

<h2 id="ba">Before and after, same snapshot, same numbers</h2>
<p class="mu">Left: main's code (the classic head). Right: this lane. Both serve the same frozen bundle (taken 2026-10-27 05:15Z), so every number should agree, and does.</p>
<h3>data-ui (light)</h3><div class="pair"><figure>{img('before-data-ui-light.jpg','before: classic KPI head of the data-ui track')}<figcaption>Before: kpi-chart.js</figcaption></figure><figure>{img('after-data-ui-light.jpg','after: data-ui KPI head')}<figcaption>After: data-ui kpi cards + chart</figcaption></figure></div>
<h3>objectdb (dark): shares in percent, a Tests group</h3><div class="pair"><figure>{img('before-objectdb-dark.jpg','before: objectdb dark')}<figcaption>Before</figcaption></figure><figure>{img('after-objectdb-dark.jpg','after: objectdb dark')}<figcaption>After</figcaption></figure></div>
<details><summary>More: data-ui dark, objectdb light, 390 px</summary><div class="pair"><figure>{img('after-data-ui-dark.jpg','after: data-ui dark')}<figcaption>data-ui, dark</figcaption></figure><figure>{img('after-objectdb-light.jpg','after: objectdb light')}<figcaption>objectdb, light</figcaption></figure></div>
<figure style="max-width:400px">{img('after-data-ui-390.jpg','after: 390 px')}<figcaption>390 px: one column, no sideways scroll (measured)</figcaption></figure></details>

<h2 id="survive">What had to survive, and the evidence</h2>
{table(['Must survive', 'How', 'Proved by'], survive)}

<h2 id="lost">What changed or was lost (each filed)</h2>
{table(['Change', 'Gap / reason'], lost)}

<h2 id="seam">The seam: the dataset and the .base are the contract</h2>
<p>Zach: <i>"at least the back end of data-ui, the dataset and .base, should be fairly fixed. What we are adding is all just add-on on top!"</i> So Vibe Tracks owns two files per screen and vendors the kit whole.</p>
{SEAM}
<h3>Stock-part mapping</h3>
{table(['Element', 'Today (classic)', 'data-ui part', 'Behaviour that must survive'], stock)}
<details><summary>The .base file (static/track-kpis.base)</summary><pre>{esc(base_text)}</pre></details>
<details><summary>One real dataset row: the headline's newest reading (vt-dataui-kpis/1)</summary><pre>{esc(rows_json)}</pre>
<p class="mu">{sample['rows']} rows, {sample['cards']} cards for the data-ui track. <code>base_7d</code> is on the newest row only, so the delta is vt state's 7-day change; <code>n: 1</code> is runs, the sample n = 5 is in the note.</p></details>
<h3>Vendoring</h3>
<div class="kv"><span class="mu">pinned</span><span><code>{vendor['commit'][:12]}</code> · {esc(vendor['subject'][:110])}</span>
<span class="mu">ref</span><span><code>{esc(vendor['ref'])}</code> · on data-ui main: <b>{'yes' if vendor['on_main'] else 'no'}</b></span>
<span class="mu">files</span><span>{vendor['files']} (no source maps, no map view) · manifest sha256 <code>{vendor['manifest_sha256'][:16]}…</code></span>
<span class="mu">re-vendor</span><span><code>python3 tools/vendor_data_ui.py</code>, then <code>tests/test_dataui_contract.py</code> and <code>tests/browser/track_kpis_dataui.mjs</code></span></div>

<h2 id="stages">Stage plan (each ships to Preview first; Stable only on "Make Preview Stable")</h2>
{table(['#', 'Screen', 'State', 'data-ui part', 'Needs from data-ui'], stages)}

<h2 id="gaps">data-ui gaps, filed as requests (not patched)</h2>
{table(['id', 'Request', 'Stage-1 workaround'], gaps)}

<h2 id="checks">Checks</h2>
<ul>
<li><span class="ok">Browser, measured: 537 / 537</span> on the 1e73a7a pin · <code>tests/browser/track_kpis_dataui.mjs</code>: synthetic (t-claim, t-history) and real (data-ui, objectdb) × light, dark, 390 px. Each card's number, unit, runs, delta magnitude, sign, tone and ink colour against <code>tests/dataui_oracle.py</code> (Python, from the producers' own files); the history's readings and hollow marks from Vega's scenegraph; no sideways scroll; a card opens Vibe Tracks' drill-down; every view's status line and the history's Encode bar measure 0 px through <code>el.chrome()</code> (§18), with no CSS of Vibe Tracks' in play.</li>
<li><span class="ok">Mutation-tested red twice:</span> <code>against: previous</code> → 3 failures (the delta, tone and ink); dropping the hollow rule → "history draws 0 hollow, the oracle 5".</li>
<li><span class="ok">Contract test: 17 / 17</span> · vendored files = manifest = VENDOR.json; the .base read with data-ui's own reader (its §18 keys too: it went red on the old pin, as it should); every property it names is one the dataset writes; the kit still carries each key and hook; 9 dataset rules on hand-built docs (noisy, lines, percent, newer-than-latest, runs not n).</li>
<li><span class="ok">pytest: 1,390 passed, 1 skipped</span> (the full suite, short TMPDIR; 3 tests fail only under a long TMPDIR, before and after this lane: they compare a path the OS truncates). <span class="ok">Storybook: 425 / 425.</span></li>
<li><span class="ok">Live sweep, 19 / 19 tracks:</span> the lane's Preview over the live owner bundle serves the 1e73a7a pin; the 16 tracks with KPIs draw the data-ui head (claudeparty's 51 KPIs and 17 platform lines are 60 cards), the other 3 have none of their own (bam-robotics, tycoon reading a sub-track's headline, mag); 0 page errors, 0 classic fallbacks, status line and chart bar 0 px on every one.</li>
<li><span class="ok">data-ui side (lane/embed-chrome, merged as 1e73a7a):</span> tests/browser/chrome_checks.py 43 / 43, measured; a chrome() that always says on fails 22 of them; data-ui's whole <code>npm test</code> exit 0.</li>
</ul>

<h2 id="next">Done, left, and what needs you</h2>
<h3>Done and proved</h3>
<ul><li>PEP 0013 (seam, stages, vendoring, gaps). Stage 1 built: commits {', '.join(f'<code>{c}</code>' for c in commits)} on <code>claude/vibetracks-dataui</code>.</li></ul>
<h3>Left</h3>
<ul><li>The merge Zach approved: the orchestrator lands <code>claude/vibetracks-dataui</code> on Vibe Tracks main (= Preview); Stable only on "Make Preview Stable".</li><li>Stage 2 (runs explorer + the drill-down) is next; it needs G-10 and G-11 from data-ui.</li><li>At promotion: delete the classic head from kpi-chart.js and add a Storybook story for the data-ui head.</li></ul>
<h3>Needs you (each with my default)</h3>
<ul class="need">
<li><b>Real numbers in this public repo?</b> The real-data fixture (data-ui, objectdb) stays in <code>~/.cache</code>, made by <code>tools/snapshot_dataui_fixture.py</code>; only synthetic fixtures are committed. <i>Default: keep it local.</i></li>
<li><b>The losses above</b> (best / formula on the L0 tile, target lines, "6,508 min"): acceptable for stage 1 while filed with data-ui? <i>Default: yes, filed as G-5, G-12, G-16.</i></li>
</ul>
<h3>Deliberately not done</h3>
<ul><li>No data-ui patch (gaps filed instead); no vt state or bundle change (the dataset is built in the page, PEP 0013 §2.1); nothing promoted to Stable; no audit (not asked; worth a /llm-judge on the dataset rules, since stages 2-4 build on them).</li></ul>
</main></body></html>"""

OUT.write_text(page, encoding="utf-8")
print(f"{OUT} ({OUT.stat().st_size / 1e6:.2f} MB)")
